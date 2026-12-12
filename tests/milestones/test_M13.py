"""M13 acceptance checks: the trainer with exactly-once ingest and resume
(BRIEF M13, adapted from Hex M9: tiltaz/train.py), plus the test promises due
by M13 (_dev/PROMISES.md: R61 / M11, R65 / M12) and the R63 / M12 promise that
a present-but-invalid latest.json (JSON null) is a ValueError.

The M13 names (tiltaz.train: Trainer, ReplayBuffer, policy_value_loss) are
imported INSIDE the tests: the milestone is not built yet, and the file must
stay collectible so the promise tests (earlier milestones' code) can run.

Trainer attributes used, as in Hex M9's test: `committed_step`, `ledger`
(the in-memory {"shards", "rejected", "games_ingested"} dict), `ingest()`,
`train_steps(k)`, `save()`. ReplayBuffer: `ReplayBuffer(window_games)`,
`add_shard(shard_id, arrays, n_games)` (arrays = the six raw §2.5 shard
arrays), `n_games`, `n_positions`, `sample(batch_size, rng) -> (planes, pi,
mask, z)`. What enters the trainer's buffer is observed by wrapping
`ReplayBuffer.add_shard` on the class.

Expected values are independent of the implementation: games are played here
with the M1 rules (TiltState) and a seeded rng, shards are built from them,
sampled rows are identified against `encode_arrays` of the stored arrays (and
their left-right mirrors computed here), and the loss is worked out by hand.
Crashes are injected by patching tiltaz.runio.atomic_write_json to raise on
the k-th call, then building a fresh Trainer as the restart.
"""

import copy
import csv
import hashlib
import importlib.util
import io
import json
import math
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
import torch

from tiltaz import runio
from tiltaz.config import load_config, save_config, validate_config
from tiltaz.game import TiltState, encode_arrays
from tiltaz.model import TiltNet
from tiltaz.selfplay import write_shard

REPO = Path(__file__).resolve().parents[2]
TINY = REPO / "configs" / "tilt_4x4.toml"
ARRAY_KEYS = ("rel", "until", "interval", "pi", "mask", "z")
DTYPES = {
    "rel": np.int8, "until": np.int8, "interval": np.int8,
    "pi": np.float32, "mask": np.uint8, "z": np.float32,
}
LATEST_KEYS = {"step", "file", "sha256", "rows", "cols"}
CKPT_KEYS = {"model", "optimizer", "step", "config", "rows", "cols", "tilt_intervals", "ledger"}
UNRELATED_ERRORS = (AttributeError, TypeError, NameError, ImportError)


# --- helpers ----------------------------------------------------------------


@pytest.fixture
def single_cpu_thread():
    previous = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        yield
    finally:
        torch.set_num_threads(previous)


def _cfg(run="trainer", **overrides):
    base = {
        "run": run, "rows": 4, "cols": 4, "tilt_intervals": [2, 3],
        "blocks": 1, "channels": 4, "batch_size": 8,
        "min_buffer_games": 1, "window_games": 8,
    }
    base.update(overrides)
    return validate_config(base)


def _run_dir(tmp_path, **overrides):
    cfg = _cfg(**overrides)
    run = tmp_path / cfg["run"]
    (run / "games").mkdir(parents=True)
    (run / "ckpt").mkdir()
    save_config(cfg, run / "config.toml")
    return run


_GAME_CACHE = {}


def _game(tilt_every, seed=0, rows=4, cols=4):
    """A full random game under the M1 rules; the six §2.5 arrays for its
    pre-move positions (pi = one-hot on the move played, z from the outcome)."""
    key = (tilt_every, seed, rows, cols)
    if key not in _GAME_CACHE:
        rng = np.random.default_rng(seed)
        state = TiltState(rows, cols, tilt_every)
        states, moves = [], []
        while not state.is_terminal():
            a = int(rng.choice(state.legal_actions()))
            states.append(state)
            moves.append(a)
            state = state.play(a)
        outcome = state.outcome
        out = {k: [] for k in ARRAY_KEYS}
        for j, (s, a) in enumerate(zip(states, moves)):
            out["rel"].append(s.board * s.to_move)
            out["until"].append(tilt_every - (j % tilt_every) if tilt_every else 0)
            out["interval"].append(tilt_every)
            p = np.zeros(cols)
            p[a] = 1.0
            out["pi"].append(p)
            out["mask"].append((s.board[0] == 0).astype(np.uint8))
            out["z"].append(0.0 if outcome == 0 else (1.0 if outcome == s.to_move else -1.0))
        _GAME_CACHE[key] = {k: np.array(v).astype(DTYPES[k]) for k, v in out.items()}
    return {k: v.copy() for k, v in _GAME_CACHE[key].items()}


def _shard(run, worker, games, *, mtime=100, interval=3, rows=4, run_name=None, seed=0):
    game = _game(interval, seed, rows, rows)
    shard_id, path = write_shard(run / "games", worker, [game] * games, {
        "run": run_name or run.name, "ckpt_steps": [0] * games,
    })
    os.utime(path, (mtime, mtime))
    return shard_id


def _raw_shard(path, arrays, meta, mtime=100):
    buf = io.BytesIO()
    np.savez_compressed(buf, **arrays, meta=np.array(json.dumps(meta)))
    Path(path).write_bytes(buf.getvalue())
    os.utime(path, (mtime, mtime))


def _meta_for(shard_id, run_name, games, rows=4, cols=4):
    return {
        "shard_id": shard_id, "run": run_name, "worker": shard_id.rsplit("_", 1)[0],
        "rows": rows, "cols": cols,
        "intervals": [int(g["interval"][0]) for g in games],
        "game_lengths": [len(g["z"]) for g in games],
        "ckpt_steps": [0] * len(games), "n_games": len(games),
        "n_positions": sum(len(g["z"]) for g in games),
        "created": "2026-12-12T00:00:00+00:00",
    }


def _cat(games):
    return {k: np.concatenate([g[k] for g in games]) for k in ARRAY_KEYS}


def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _json(path):
    return json.loads(Path(path).read_text())


def _checkpoint(run, step):
    return run / "ckpt" / f"ckpt_{step:07d}.pt"


def _payload(path):
    return torch.load(path, map_location="cpu", weights_only=True)


def _ledger(shards=(), games=0, rejected=()):
    return {"shards": list(shards), "rejected": list(rejected), "games_ingested": games}


def _assert_latest(run, step, ledger, rows=4, cols=4):
    path = _checkpoint(run, step)
    assert _json(run / "latest.json") == {
        "step": step, "file": path.name, "sha256": _digest(path), "rows": rows, "cols": cols,
    }
    payload = _payload(path)
    assert set(payload) == CKPT_KEYS, set(payload)
    assert payload["step"] == step
    assert payload["ledger"] == ledger
    return payload


def _rows(run):
    with (run / "train_log.csv").open(newline="") as stream:
        rows = csv.DictReader(stream)
        assert rows.fieldnames == ["step", "policy_loss", "value_loss", "games_ingested", "unix_time"]
        return list(rows)


def _steps(run):
    return [int(row["step"]) for row in _rows(run)]


class SimulatedCrash(Exception):
    pass


def _fail_json_write(monkeypatch, ordinal, filename):
    original = runio.atomic_write_json
    calls = []

    def write(path, obj):
        calls.append(Path(path).name)
        if len(calls) == ordinal:
            assert calls[-1] == filename
            raise SimulatedCrash(filename)
        return original(path, obj)

    monkeypatch.setattr(runio, "atomic_write_json", write)


def _record_additions(monkeypatch):
    """Wrap ReplayBuffer.add_shard; returns a list of (buffer, shard_id, arrays)."""
    from tiltaz.train import ReplayBuffer

    added = []
    original = ReplayBuffer.add_shard

    def record(buffer, *args, **kwargs):
        shard_id = args[0] if args else kwargs["shard_id"]
        arrays = args[1] if len(args) > 1 else kwargs.get("arrays")
        added.append((buffer, shard_id, arrays))
        return original(buffer, *args, **kwargs)

    monkeypatch.setattr(ReplayBuffer, "add_shard", record)
    return added


def _record_reads(monkeypatch):
    """Wrap read_shard wherever the trainer can reach it; returns the stems read."""
    import tiltaz.selfplay as selfplay_mod

    real = selfplay_mod.read_shard
    reads = []

    def record(path, *args, **kwargs):
        reads.append(Path(path).stem)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(selfplay_mod, "read_shard", record)
    import tiltaz.train as train_mod

    if hasattr(train_mod, "read_shard"):
        monkeypatch.setattr(train_mod, "read_shard", record)
    return reads


def _subprocess(args, cwd, timeout=90):
    env = dict(os.environ, OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(REPO), env.get("PYTHONPATH"))))
    return subprocess.run(
        [sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout,
    )


def _snapshot(run):
    return {path.relative_to(run): _digest(path) for path in run.rglob("*") if path.is_file()}


def _assert_fatal(excinfo):
    exc = excinfo.value
    assert not isinstance(exc, UNRELATED_ERRORS), f"unrelated failure, not a resume check: {exc!r}"
    if isinstance(exc, SystemExit):
        assert exc.code not in (0, None), exc.code


# --- Hex M9 ports: step-0 publication, ingest, crashes, replay restore -------


@pytest.mark.parametrize("interrupted", [False, True], ids=["fresh", "orphan-restart"])
def test_step_zero_publication_and_recovery(tmp_path, monkeypatch, interrupted):
    from tiltaz.train import Trainer

    run = _run_dir(tmp_path)
    if interrupted:
        with monkeypatch.context() as patch:
            _fail_json_write(patch, 1, "latest.json")
            with pytest.raises(SimulatedCrash, match="latest.json"):
                Trainer(run)
        assert _payload(_checkpoint(run, 0))["ledger"] == _ledger()
        assert not (run / "latest.json").exists()
        _checkpoint(run, 0).write_bytes(b"orphan")
        _checkpoint(run, 7).write_bytes(b"another orphan")
        atomic_bytes = runio.atomic_write_bytes

        def check_orphan_removed(path, data):
            if Path(path) == _checkpoint(run, 0):
                assert not _checkpoint(run, 0).exists()
            return atomic_bytes(path, data)

        monkeypatch.setattr(runio, "atomic_write_bytes", check_orphan_removed)

    assert Trainer(run).committed_step == 0
    _assert_latest(run, 0, _ledger())
    assert _json(run / "ingested.json") == _ledger()
    assert sorted(p.name for p in (run / "ckpt").iterdir()) == ["ckpt_0000000.pt"]


def test_ingest_counts_games_orders_shards_and_skips_rejected(tmp_path, monkeypatch):
    from tiltaz.train import Trainer

    run = _run_dir(tmp_path)
    trainer = Trainer(run)
    late = _shard(run, "a", 3, mtime=200)
    tie_second = _shard(run, "m", 2)
    tie_first = _shard(run, "b", 1, interval=2)
    wrong_board = _shard(run, "n", 1, rows=5)  # a real 5x5 game: meta rows 5
    wrong_run = _shard(run, "o", 1, run_name="another")
    tmp_id = _shard(run, "p", 4)
    (run / "games" / f"{tmp_id}.npz").rename(run / "games" / f".tmp_{tmp_id}.npz")

    expected = _ledger([tie_first, tie_second, late], 6, [wrong_board, wrong_run])
    assert trainer.ingest() == 6
    assert trainer.ledger == expected
    assert trainer.ingest() == 0
    assert trainer.ledger == expected

    # Correct the contents under the rejected ids: a scanner that retries
    # rejected ids would now count them as new games.
    for shard_id, worker in ((wrong_board, "n"), (wrong_run, "o")):
        with monkeypatch.context() as patch:
            patch.setattr("tiltaz.selfplay.new_shard_id", lambda worker: shard_id)
            assert _shard(run, worker, 1) == shard_id
    assert trainer.ingest() == 0
    assert trainer.ledger == expected
    assert _json(run / "ingested.json") == _ledger()


def _before_interrupted_save(tmp_path):
    from tiltaz.train import Trainer

    run = _run_dir(tmp_path)
    trainer = Trainer(run)
    a = _shard(run, "a", 1)
    b = _shard(run, "b", 2)
    assert trainer.ingest() == 3
    assert trainer.train_steps(2) == 2
    trainer.save()
    old_ledger = _ledger([a, b], 3)
    _assert_latest(run, 2, old_ledger)
    d = _shard(run, "d", 1, mtime=200)
    c = _shard(run, "c", 2, mtime=200)
    assert trainer.ingest() == 3
    assert trainer.train_steps(3) == 3
    assert _steps(run) == [1, 2, 3, 4, 5]
    return run, trainer, old_ledger, _ledger([a, b, c, d], 6)


def test_crash_before_commit_rolls_back_weights_log_and_ingestion(tmp_path, monkeypatch, single_cpu_thread):
    from tiltaz.train import Trainer

    run, trainer, old_ledger, new_ledger = _before_interrupted_save(tmp_path)
    with monkeypatch.context() as patch:
        _fail_json_write(patch, 1, "latest.json")
        with pytest.raises(SimulatedCrash, match="latest.json"):
            trainer.save()

    expected = _assert_latest(run, 2, old_ledger)["model"]
    orphan = _checkpoint(run, 5)
    assert orphan.is_file()
    newer = _payload(orphan)["model"]
    assert any(not torch.equal(newer[name], weights) for name, weights in expected.items())

    loaded = []
    original = TiltNet.load_state_dict

    def record_load(net, *args, **kwargs):
        result = original(net, *args, **kwargs)
        loaded.append(net)
        return result

    monkeypatch.setattr(TiltNet, "load_state_dict", record_load)
    restarted = Trainer(run)
    assert restarted.committed_step == 2
    assert restarted.ledger == old_ledger
    assert _steps(run) == [1, 2]
    assert not orphan.exists()
    assert loaded
    actual = loaded[-1].state_dict()
    assert actual.keys() == expected.keys()
    for name, weights in expected.items():
        assert torch.equal(actual[name].cpu(), weights), name

    assert restarted.ingest() == 3
    assert restarted.ledger == new_ledger
    assert restarted.ingest() == 0


def test_crash_after_commit_recovers_ledger_and_repairs_stale_mirror(tmp_path, monkeypatch, single_cpu_thread):
    from tiltaz.train import Trainer

    run, trainer, old_ledger, new_ledger = _before_interrupted_save(tmp_path)
    with monkeypatch.context() as patch:
        _fail_json_write(patch, 2, "ingested.json")
        with pytest.raises(SimulatedCrash, match="ingested.json"):
            trainer.save()

    committed = _assert_latest(run, 5, new_ledger)
    assert _json(run / "ingested.json") == old_ledger
    restarted = Trainer(run)
    assert restarted.committed_step == 5
    assert restarted.ledger == new_ledger
    assert _json(run / "ingested.json") == new_ledger
    assert _steps(run) == [1, 2, 3, 4, 5]
    assert restarted.ingest() == 0
    assert restarted.ledger == new_ledger

    assert restarted.train_steps(1) == 1
    restarted.save()
    continued = _assert_latest(run, 6, new_ledger)
    previous_state = committed["optimizer"]["state"]
    next_state = continued["optimizer"]["state"]
    assert previous_state
    for name, state in previous_state.items():
        assert state["step"].item() == 5
        assert next_state[name]["step"].item() == 6


def test_replay_restore_readds_only_the_window_in_ingest_order(tmp_path, monkeypatch, single_cpu_thread):
    from tiltaz.train import Trainer

    run = _run_dir(tmp_path, window_games=3, min_buffer_games=3)
    trainer = Trainer(run)
    a = _shard(run, "a", 2)
    b = _shard(run, "b", 2)
    c = _shard(run, "c", 1)
    d = _shard(run, "d", 2)
    assert trainer.ingest() == 7
    assert trainer.train_steps(1) == 1
    trainer.save()

    length = len(_game(3)["z"])  # every shard repeats this one game
    additions = []
    added = _record_additions(monkeypatch)
    restarted = Trainer(run)
    for buffer, shard_id, _arrays in added:
        additions.append(shard_id)
    assert additions == [c, d]
    buffer = added[-1][0]
    assert (buffer.n_games, buffer.n_positions) == (3, 3 * length)
    assert restarted.ledger == _ledger([a, b, c, d], 7)
    assert restarted.ingest() == 0
    assert restarted.train_steps(1) == 1


@pytest.mark.parametrize("step", [0, 1], ids=["fresh-publication", "later-save"])
def test_stop_at_committed_step_does_not_publish_again(tmp_path, step):
    run = _run_dir(tmp_path, ckpt_every=1)
    shard = _shard(run, "a", 1)
    script = """
import runpy
import sys
from pathlib import Path
from tiltaz import runio

run, target = Path(sys.argv[1]), int(sys.argv[2])
write_json = runio.atomic_write_json
write_bytes = runio.atomic_write_bytes
mirrors = 0
stopped = False

def observe_json(path, obj):
    global mirrors, stopped
    assert not stopped, f"unexpected JSON write after STOP: {path}"
    write_json(path, obj)
    if Path(path).name == "ingested.json":
        mirrors += 1
        if mirrors == target + 1:
            (run / "STOP").touch()
            stopped = True

def observe_bytes(path, data):
    assert not stopped or Path(path).suffix != ".pt", path
    return write_bytes(path, data)

runio.atomic_write_json = observe_json
runio.atomic_write_bytes = observe_bytes
sys.argv = ["tiltaz.train", str(run), "--poll", "0.1"]
runpy.run_module("tiltaz.train", run_name="__main__")
"""
    result = _subprocess(["-c", script, str(run), str(step)], tmp_path)
    assert result.returncode == 0, result.stderr
    assert (run / "STOP").is_file()
    _assert_latest(run, step, _ledger([shard], 1) if step else _ledger())
    assert sorted(p.name for p in (run / "ckpt").iterdir()) == [
        f"ckpt_{number:07d}.pt" for number in range(step + 1)
    ]
    if step:
        assert _steps(run) == [1]
    else:
        assert not (run / "train_log.csv").exists() or not _rows(run)


def test_cli_absolute_max_steps_and_config_identity_with_tilt_4x4(tmp_path):
    source = tmp_path / "capt.toml"
    shutil.copyfile(TINY, source)
    run = tmp_path / "runs" / "capt"
    (run / "games").mkdir(parents=True)
    shard = _shard(run, "cli", 20)  # tilt_4x4: min_buffer_games 20, interval 3
    args = ["-m", "tiltaz.train", str(run), "--poll", "0.1", "--device", "cpu"]

    result = _subprocess([*args, "--init", str(source), "--max-steps", "3"], tmp_path)
    assert result.returncode == 0, result.stderr
    assert load_config(run / "config.toml") == load_config(source)
    _assert_latest(run, 3, _ledger([shard], 20))
    assert sorted(p.name for p in (run / "ckpt").iterdir()) == ["ckpt_0000000.pt", "ckpt_0000003.pt"]
    assert _steps(run) == [1, 2, 3]

    before = _snapshot(run)
    result = _subprocess([*args, "--max-steps", "3"], tmp_path)
    assert result.returncode == 0, result.stderr
    assert _snapshot(run) == before

    result = _subprocess([*args, "--max-steps", "5"], tmp_path)
    assert result.returncode == 0, result.stderr
    _assert_latest(run, 5, _ledger([shard], 20))
    assert _steps(run) == [1, 2, 3, 4, 5]
    assert sorted(p.name for p in (run / "ckpt").iterdir()) == [
        "ckpt_0000000.pt", "ckpt_0000003.pt", "ckpt_0000005.pt",
    ]

    wrong = run.with_name("wrong")
    result = _subprocess([
        "-m", "tiltaz.train", str(wrong), "--init", str(source), "--max-steps", "0", "--poll", "0.1",
    ], tmp_path)
    assert result.returncode == 1, result.stderr
    assert not (wrong / "latest.json").exists()


def test_training_waits_for_minimum_and_caps_steps_across_resume(tmp_path, single_cpu_thread):
    from tiltaz.train import Trainer

    run = _run_dir(tmp_path, min_buffer_games=3, window_games=3, steps_per_game=2)
    trainer = Trainer(run)
    _shard(run, "a", 2)
    assert trainer.ingest() == 2
    assert trainer.train_steps(9) == 0
    _shard(run, "b", 1)
    assert trainer.ingest() == 1
    assert trainer.train_steps(2) == 2
    assert trainer.train_steps(9) == 4
    assert trainer.train_steps(1) == 0
    assert _steps(run) == list(range(1, 7))
    trainer.save()

    restarted = Trainer(run)
    assert restarted.train_steps(9) == 0
    _shard(run, "c", 2)
    assert restarted.ingest() == 2
    # Three games in replay, five ingested over the run's lifetime.
    assert restarted.train_steps(9) == 4
    assert restarted.train_steps(1) == 0
    rows = _rows(run)
    assert [int(row["step"]) for row in rows] == list(range(1, 11))
    assert [int(row["games_ingested"]) for row in rows] == [3] * 6 + [5] * 4


def test_save_publishes_checkpoint_then_pointer_then_mirror_and_preserves_history(
    tmp_path, monkeypatch, single_cpu_thread,
):
    from tiltaz.train import Trainer

    run = _run_dir(tmp_path)
    trainer = Trainer(run)
    shard = _shard(run, "a", 2)
    assert trainer.ingest() == 2
    assert trainer.train_steps(1) == 1
    trainer.save()
    previous = {step: _digest(_checkpoint(run, step)) for step in (0, 1)}
    assert trainer.train_steps(2) == 2

    events = []
    atomic_bytes = runio.atomic_write_bytes
    atomic_json = runio.atomic_write_json

    def record_bytes(path, data):
        path = Path(path)
        if path.suffix == ".pt":
            assert _json(run / "latest.json")["step"] == 1
            events.append(path.name)
        return atomic_bytes(path, data)

    def record_json(path, obj):
        name = Path(path).name
        events.append(name)
        if name == "latest.json":
            assert obj["sha256"] == _digest(_checkpoint(run, 3))
        elif name == "ingested.json":
            assert _json(run / "latest.json")["step"] == 3
        return atomic_json(path, obj)

    monkeypatch.setattr(runio, "atomic_write_bytes", record_bytes)
    monkeypatch.setattr(runio, "atomic_write_json", record_json)
    trainer.save()
    trainer.save()
    assert events == ["ckpt_0000003.pt", "latest.json", "ingested.json"]
    assert trainer.committed_step == 3
    assert previous == {step: _digest(_checkpoint(run, step)) for step in (0, 1)}
    _assert_latest(run, 3, _ledger([shard], 2))


def test_masked_loss_matches_hand_calculation_and_training_overfits_tilt_4x4(tmp_path, single_cpu_thread):
    from tiltaz.train import Trainer, policy_value_loss

    # Legal weights are (1, 3) and (4, 1); the illegal 100-logits would
    # dominate both rows without masking. Value errors are 1.5 and -0.75.
    total, policy, value = policy_value_loss(
        torch.tensor([[0.0, 100.0, math.log(3)], [math.log(4), 0.0, 100.0]]),
        torch.tensor([[0.5], [-0.25]]),
        torch.tensor([[0.25, 0.0, 0.75], [0.0, 1.0, 0.0]]),
        torch.tensor([[True, False, True], [True, True, False]]),
        torch.tensor([-1.0, 0.5]),
    )
    expected_policy = (-0.25 * math.log(0.25) - 0.75 * math.log(0.75) + math.log(5)) / 2
    expected_value = (1.5**2 + 0.75**2) / 2
    assert policy.item() == pytest.approx(expected_policy)
    assert value.item() == pytest.approx(expected_value)
    assert total.item() == pytest.approx(expected_policy + expected_value)

    # tilt_4x4 leaves steps_per_game at 2, which would cap 50 games at 100 steps.
    cfg = dict(load_config(TINY), run="overfit", steps_per_game=4)
    run = tmp_path / "overfit"
    (run / "games").mkdir(parents=True)
    save_config(validate_config(cfg), run / "config.toml")
    _shard(run, "fixed", 50)
    trainer = Trainer(run)
    assert trainer.ingest() == 50
    assert trainer.train_steps(200) == 200
    rows = _rows(run)
    assert [int(row["step"]) for row in rows] == list(range(1, 201))

    def mean_loss(batch):
        return sum(float(r["policy_loss"]) + float(r["value_loss"]) for r in batch) / len(batch)

    initial = mean_loss(rows[:10])
    final = mean_loss(rows[-10:])
    assert math.isfinite(initial) and math.isfinite(final)
    assert 0 <= final < 0.9 * initial, (initial, final)


def _z_arrays(values, interval=0):
    t = len(values)
    rel = np.zeros((t, 4, 4), dtype=np.int8)
    rel[:, 3, 0] = 1  # one P1 piece, bottom left (asymmetric)
    return {
        "rel": rel,
        "until": np.full(t, interval, dtype=np.int8),
        "interval": np.full(t, interval, dtype=np.int8),
        "pi": np.tile(np.array([0.0, 0.75, 0.0, 0.25], dtype=np.float32), (t, 1)),
        "mask": np.tile(np.array([0, 1, 1, 1], dtype=np.uint8), (t, 1)),
        "z": np.array(values, dtype=np.float32),
    }


def test_window_evicts_whole_oldest_shards_and_retains_oversize_newest():
    from tiltaz.train import ReplayBuffer

    buffer = ReplayBuffer(4)
    buffer.add_shard("a", _z_arrays([-1, -1, -1]), 2)
    buffer.add_shard("b", _z_arrays([0.25, 0.5]), 2)
    assert (buffer.n_games, buffer.n_positions) == (4, 5)
    buffer.add_shard("c", _z_arrays([0.75, 1, 1, 1, 1, 1]), 1)
    assert (buffer.n_games, buffer.n_positions) == (3, 8)
    planes, pi, mask, z = buffer.sample(1200, np.random.default_rng(91))
    assert planes.shape == (1200, 4, 4, 4)
    assert pi.shape == mask.shape == (1200, 4)
    assert z.shape == (1200,)
    counts = Counter(z.tolist())
    assert set(counts) == {0.25, 0.5, 0.75, 1}
    for value, expected in [(0.25, 150), (0.5, 150), (0.75, 150), (1, 750)]:
        assert abs(counts[value] - expected) <= 75

    buffer.add_shard("large", _z_arrays([-0.5] * 5), 5)
    assert (buffer.n_games, buffer.n_positions) == (5, 5)
    assert buffer.sample(16, np.random.default_rng(11))[3].tolist() == [-0.5] * 16
    buffer.add_shard("d", _z_arrays([0]), 1)
    assert (buffer.n_games, buffer.n_positions) == (1, 1)
    assert buffer.sample(16, np.random.default_rng(12))[3].tolist() == [0] * 16


# --- M13 extra 1: rows-5 and bad interval-row shards, rejected for good -------


def test_rows5_and_bad_interval_row_shards_rejected_before_buffer_and_after_resume(
    tmp_path, monkeypatch, single_cpu_thread,
):
    from tiltaz.train import Trainer

    run = _run_dir(tmp_path, run="m13_rej", tilt_intervals=[2, 3])
    trainer = Trainer(run)
    added = _record_additions(monkeypatch)

    good = _shard(run, "g", 1, mtime=100, interval=3)
    rows5 = _shard(run, "r", 1, mtime=110, rows=5)  # meta rows 5, cols 5
    # meta.intervals [2] (allowed) but every interval row says 4, with until
    # consistent for 4: only the per-position interval rule catches it.
    bad = _game(2, seed=4)
    t = len(bad["z"])
    bad["interval"][:] = 4
    bad["until"][:] = [4 - (j % 4) for j in range(t)]
    bad_id = "i_" + "3c" * 16
    meta = _meta_for(bad_id, run.name, [_game(2, seed=4)])
    assert meta["intervals"] == [2]
    _raw_shard(run / "games" / f"{bad_id}.npz", bad, meta, mtime=120)

    assert trainer.ingest() == 1
    expected = _ledger([good], 1, [rows5, bad_id])
    assert trainer.ledger == expected
    assert [sid for _b, sid, _a in added] == [good], "a rejected shard reached the buffer"
    assert trainer.train_steps(1) == 1
    trainer.save()
    assert _payload(_checkpoint(run, 1))["ledger"] == expected

    # Replace both rejected files with VALID shards under the same ids: if
    # either id were read again it would now be ingested.
    for sid, seed in ((rows5, 5), (bad_id, 6)):
        g = _game(3, seed=seed)
        _raw_shard(run / "games" / f"{sid}.npz", g, _meta_for(sid, run.name, [g]), mtime=130)

    added.clear()
    reads = _record_reads(monkeypatch)
    restarted = Trainer(run)
    assert restarted.committed_step == 1
    assert restarted.ledger == expected
    assert [sid for _b, sid, _a in added] == [good]
    assert restarted.ingest() == 0
    assert restarted.ledger == expected
    assert [sid for _b, sid, _a in added] == [good]
    assert rows5 not in reads and bad_id not in reads, reads


# --- M13 extra 2: M12's shared mutation list, and a valid write_shard shard ---


def _load_m12():
    spec = importlib.util.spec_from_file_location("_m12_shared_for_m13", Path(__file__).with_name("test_M12.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_m12_mutation_in_games_is_rejected_and_nothing_reaches_the_buffer(tmp_path, monkeypatch):
    from tiltaz.train import Trainer

    m12 = _load_m12()
    assert len(m12.MUTATIONS) == 13
    # M12's hand shard belongs to run "m12_v", 4x4, tilt_intervals [2, 3].
    run = _run_dir(tmp_path, run="m12_v", tilt_intervals=[2, 3])
    trainer = Trainer(run)
    added = _record_additions(monkeypatch)

    arrays, meta = m12._hand_shard()
    control_id = "w1_" + "f" * 32
    _raw_shard(run / "games" / f"{control_id}.npz", arrays, dict(meta, shard_id=control_id))
    rejected = []
    for i, name in enumerate(sorted(m12.MUTATIONS)):
        a, m = copy.deepcopy(arrays), copy.deepcopy(meta)
        m["shard_id"] = f"w1_{i:032x}"
        m12.MUTATIONS[name](a, m)
        path = run / "games" / f"{m['shard_id']}.npz"
        assert not path.exists(), name
        _raw_shard(path, a, m)
        rejected.append(m["shard_id"])

    assert trainer.ingest() == 2
    assert trainer.ledger == _ledger([control_id], 2, sorted(rejected))
    assert [sid for _b, sid, _a in added] == [control_id]
    assert trainer.ingest() == 0


def test_valid_write_shard_shard_is_validated_raw_then_ingested_and_sampled(tmp_path, monkeypatch):
    import tiltaz.selfplay as selfplay_mod
    from tiltaz.selfplay import read_shard
    from tiltaz.train import Trainer

    run = _run_dir(tmp_path, run="m13_ok", tilt_intervals=[2, 3])
    trainer = Trainer(run)
    added = _record_additions(monkeypatch)
    real_validate = selfplay_mod.validate_shard
    validated = []

    def spy_validate(arrays, meta, cfg):
        validated.append((meta["shard_id"], arrays["rel"].dtype, arrays["mask"].dtype))
        return real_validate(arrays, meta, cfg)

    monkeypatch.setattr(selfplay_mod, "validate_shard", spy_validate)
    import tiltaz.train as train_mod

    if hasattr(train_mod, "validate_shard"):
        monkeypatch.setattr(train_mod, "validate_shard", spy_validate)

    games = [_game(2, seed=1), _game(3, seed=2)]
    shard_id, path = write_shard(run / "games", "w1", games, {"run": run.name, "ckpt_steps": [0, 0]})
    assert trainer.ingest() == 2
    assert trainer.ledger == _ledger([shard_id], 2)
    assert validated, "ingest never called validate_shard"
    assert all(v[1:] == (np.dtype(np.int8), np.dtype(np.uint8)) for v in validated), (
        "validate_shard must run on the raw read_shard arrays", validated,
    )
    assert shard_id in [v[0] for v in validated]
    assert [sid for _b, sid, _a in added] == [shard_id]

    stored, _meta = read_shard(path)
    expected_planes = encode_arrays(stored["rel"], stored["until"], stored["interval"])
    buffer = added[0][0]
    planes, pi, mask, z = (np.asarray(x) for x in buffer.sample(400, np.random.default_rng(3)))
    assert planes.shape == (400, 4, 4, 4)
    assert mask.dtype == np.bool_, "the buffer casts mask to bool when sampling"
    hits = set()
    for k in range(400):
        rows = [i for i in range(len(expected_planes)) if np.array_equal(planes[k], expected_planes[i])]
        assert rows, f"sample {k} is not encode_arrays of a stored row"
        i = rows[0]
        np.testing.assert_array_equal(pi[k], stored["pi"][i])
        np.testing.assert_array_equal(mask[k], stored["mask"][i].astype(bool))
        assert float(z[k]) == float(stored["z"][i])
        hits.add(i)
    assert len(hits) >= len(expected_planes) // 2, "sampling is not spread over the stored positions"


# --- M13 extra 3: save keys, fetch_checkpoint, and resume failures -----------


def _committed_run(tmp_path):
    from tiltaz.train import Trainer

    run = _run_dir(tmp_path, run="m13_res", tilt_intervals=[3])
    trainer = Trainer(run)
    shard = _shard(run, "a", 1)
    assert trainer.ingest() == 1
    assert trainer.train_steps(1) == 1
    trainer.save()
    return run, shard


def test_save_writes_exact_keys_and_local_transport_fetches_it(tmp_path):
    from tiltaz.farm import LocalTransport
    from tiltaz.train import Trainer

    run, shard = _committed_run(tmp_path)
    latest = _json(run / "latest.json")
    assert set(latest) == LATEST_KEYS
    payload = _assert_latest(run, 1, _ledger([shard], 1))
    cfg = load_config(run / "config.toml")
    assert (payload["rows"], payload["cols"], payload["tilt_intervals"]) == (4, 4, [3])
    assert payload["config"] == cfg
    transport = LocalTransport(run)
    assert transport.latest() == latest
    assert Path(transport.fetch_checkpoint(latest)) == _checkpoint(run, 1)
    # Control for the failure cases below: an untouched run resumes.
    assert Trainer(run).committed_step == 1


def _rewrite_checkpoint(run, edit):
    path = _checkpoint(run, 1)
    payload = _payload(path)
    edit(payload)
    buf = io.BytesIO()
    torch.save(payload, buf)
    path.write_bytes(buf.getvalue())
    latest = _json(run / "latest.json")
    latest["sha256"] = _digest(path)
    (run / "latest.json").write_text(json.dumps(latest))


def _break_resume(run, kind):
    latest = _json(run / "latest.json")
    if kind == "latest_extra_tilt_intervals":
        (run / "latest.json").write_text(json.dumps(dict(latest, tilt_intervals=[3])))
    elif kind == "latest_is_list":
        (run / "latest.json").write_text(json.dumps([latest]))
    elif kind == "latest_is_null":
        (run / "latest.json").write_text("null")
    elif kind == "ckpt_tilt_intervals_differ":
        _rewrite_checkpoint(run, lambda p: p.__setitem__("tilt_intervals", [4]))
    elif kind == "config_tilt_intervals_differ":
        cfg = load_config(run / "config.toml")
        save_config(dict(cfg, tilt_intervals=[3, 4]), run / "config.toml")
    elif kind == "ckpt_rows_differ":
        _rewrite_checkpoint(run, lambda p: p.update(rows=5, cols=5))
    elif kind == "ckpt_extra_key":
        _rewrite_checkpoint(run, lambda p: p.__setitem__("extra", 1))
    elif kind == "ckpt_missing_tilt_intervals":
        _rewrite_checkpoint(run, lambda p: p.pop("tilt_intervals"))
    elif kind == "ckpt_stale_sha":
        # A valid, loadable checkpoint with one weight changed; latest.json
        # (and so its sha256) is left as it was.
        path = _checkpoint(run, 1)
        payload = _payload(path)
        name = next(k for k, v in payload["model"].items() if v.is_floating_point())
        payload["model"][name] = payload["model"][name] + 1.0
        buf = io.BytesIO()
        torch.save(payload, buf)
        path.write_bytes(buf.getvalue())
        assert _digest(path) != latest["sha256"]
        assert _json(run / "latest.json") == latest
    else:
        raise AssertionError(kind)


POINTER_BREAKS = ["latest_extra_tilt_intervals", "latest_is_list", "latest_is_null"]
CKPT_BREAKS = [
    "ckpt_tilt_intervals_differ", "config_tilt_intervals_differ", "ckpt_rows_differ",
    "ckpt_extra_key", "ckpt_missing_tilt_intervals", "ckpt_stale_sha",
]


@pytest.mark.parametrize("kind", POINTER_BREAKS + CKPT_BREAKS)
def test_resume_fails_instead_of_starting_fresh(tmp_path, kind):
    from tiltaz.train import Trainer

    run, _shard_id = _committed_run(tmp_path)
    _break_resume(run, kind)
    before = _snapshot(run)
    if kind in POINTER_BREAKS:
        with pytest.raises(ValueError):
            Trainer(run)
    else:
        with pytest.raises((Exception, SystemExit)) as info:
            Trainer(run)
        _assert_fatal(info)
    _assert_untouched(run, before)


def _assert_untouched(run, before):
    """No silent fresh start: every existing file keeps its bytes (so
    latest.json still points at step 1) and no checkpoint appears or goes."""
    after = _snapshot(run)
    changed = [p for p, h in before.items() if after.get(p) != h]
    assert not changed, f"a failed resume rewrote or deleted {changed}"
    ckpts = lambda snap: sorted(str(p) for p in snap if p.parts[0] == "ckpt")
    assert ckpts(after) == ckpts(before)


@pytest.mark.parametrize("kind", ["latest_is_list", "ckpt_tilt_intervals_differ", "ckpt_stale_sha"])
def test_cli_resume_failure_exits_non_zero(tmp_path, kind):
    run, _shard_id = _committed_run(tmp_path)
    _break_resume(run, kind)
    before = _snapshot(run)
    result = _subprocess(["-m", "tiltaz.train", str(run), "--max-steps", "1", "--poll", "0.1"], tmp_path)
    assert result.returncode != 0, result.stdout
    _assert_untouched(run, before)


def test_resume_checks_the_parsed_pointer_with_validate_latest_before_loading(tmp_path, monkeypatch):
    import inspect

    import tiltaz.train as train_mod
    from tiltaz.train import Trainer

    run, _shard_id = _committed_run(tmp_path)
    expected = _json(run / "latest.json")
    real_validate = runio.validate_latest
    real_load = torch.load
    loads = []
    seen = []

    def record_load(*args, **kwargs):
        loads.append(args[0] if args else kwargs.get("f"))
        return real_load(*args, **kwargs)

    def spy(*args, **kwargs):
        bound = inspect.signature(real_validate).bind(*args, **kwargs)
        seen.append((copy.deepcopy(dict(bound.arguments)), len(loads)))
        raise ValueError("spy")

    monkeypatch.setattr(torch, "load", record_load)
    monkeypatch.setattr(runio, "validate_latest", spy)
    if hasattr(train_mod, "validate_latest"):
        monkeypatch.setattr(train_mod, "validate_latest", spy)

    with pytest.raises(ValueError, match="spy"):
        Trainer(run)
    assert seen, "resume never called validate_latest"
    arguments, loads_before = seen[0]
    assert arguments["obj"] == expected
    assert (arguments["rows"], arguments["cols"]) == (4, 4)
    assert loads_before == 0, f"a checkpoint was loaded before the pointer was validated: {loads}"


def test_unreadable_npz_is_rejected_and_never_retried(tmp_path, monkeypatch):
    from tiltaz.train import Trainer

    run = _run_dir(tmp_path, run="m13_junk")
    trainer = Trainer(run)
    added = _record_additions(monkeypatch)
    good = _shard(run, "w1", 2, mtime=100)
    junk = "w1_" + "ab" * 16
    junk_path = run / "games" / f"{junk}.npz"
    junk_path.write_bytes(b"this is not an npz archive at all")
    os.utime(junk_path, (90, 90))

    assert trainer.ingest() == 2
    assert trainer.ledger == _ledger([good], 2, [junk])
    assert [sid for _b, sid, _a in added] == [good]
    assert trainer.ingest() == 0
    assert trainer.ledger == _ledger([good], 2, [junk])


def test_committed_shard_missing_at_replay_is_runtime_error(tmp_path):
    from tiltaz.train import Trainer

    run = _run_dir(tmp_path, run="m13_gone")
    trainer = Trainer(run)
    a = _shard(run, "a", 1, mtime=100)
    b = _shard(run, "b", 1, mtime=110)
    assert trainer.ingest() == 2
    assert trainer.train_steps(1) == 1
    trainer.save()
    _assert_latest(run, 1, _ledger([a, b], 2))
    (run / "games" / f"{a}.npz").unlink()
    with pytest.raises(RuntimeError):
        Trainer(run)


def test_promise_r63_null_latest_is_value_error_in_local_transport(tmp_path):
    from tiltaz.farm import LocalTransport

    run = _run_dir(tmp_path, run="m13_null")
    transport = LocalTransport(run)
    assert transport.latest() is None, "only a missing latest.json means no checkpoint yet"
    (run / "latest.json").write_text("null")
    with pytest.raises(ValueError):
        transport.latest()


# --- M13 extra 4: mirror augmentation only for tilt-off samples ---------------


def _identify(planes, pi, mask, stored):
    """Map each sampled row to (stored index, mirrored?) using encode_arrays of
    the stored arrays and their left-right flips computed here."""
    enc = encode_arrays(stored["rel"], stored["until"], stored["interval"])
    table = {}
    for i in range(len(enc)):
        for mirrored in (False, True):
            p = enc[i][..., ::-1] if mirrored else enc[i]
            q = stored["pi"][i][::-1] if mirrored else stored["pi"][i]
            m = stored["mask"][i][::-1] if mirrored else stored["mask"][i]
            key = (p.tobytes(), q.astype(np.float32).tobytes(), m.astype(bool).tobytes())
            assert table.get(key, (i, mirrored)) == (i, mirrored), "ambiguous fixture rows"
            table[key] = (i, mirrored)
    planes = np.asarray(planes, dtype=np.float32)
    pi = np.asarray(pi, dtype=np.float32)
    mask = np.asarray(mask).astype(bool)
    out = []
    for k in range(len(planes)):
        key = (np.ascontiguousarray(planes[k]).tobytes(), np.ascontiguousarray(pi[k]).tobytes(),
               np.ascontiguousarray(mask[k]).tobytes())
        assert key in table, f"sample {k} is neither a stored row nor its mirror (planes, pi, mask together)"
        out.append(table[key])
    return out


def _distinct(arrays, seen):
    """Keep only rows whose (planes, pi, mask) and mirrored triple are new and
    differ from each other, so each sample identifies one row and one flip
    (games share e.g. the empty-board first position)."""
    enc = encode_arrays(arrays["rel"], arrays["until"], arrays["interval"])
    keep = []
    for i in range(len(enc)):
        orig = (enc[i].tobytes(), arrays["pi"][i].tobytes(), arrays["mask"][i].tobytes())
        mirr = (enc[i][..., ::-1].tobytes(), arrays["pi"][i][::-1].tobytes(), arrays["mask"][i][::-1].tobytes())
        if orig == mirr or orig in seen or mirr in seen:
            continue
        seen.update((orig, mirr))
        keep.append(i)
    return {k: v[keep].copy() for k, v in arrays.items()}


def _off_and_on():
    seen = set()
    off = _distinct(_cat([_game(0, seed=s) for s in (10, 11, 12)]), seen)
    on = _distinct(_cat([_game(3, seed=s) for s in (13, 14)]), seen)
    assert len(off["z"]) >= 20 and len(on["z"]) >= 10
    return off, on


def test_tilt_on_buffer_never_mirrors():
    from tiltaz.train import ReplayBuffer

    _off, on = _off_and_on()
    buffer = ReplayBuffer(100)
    buffer.add_shard("on", on, 2)
    planes, pi, mask, z = buffer.sample(2000, np.random.default_rng(5))
    ids = _identify(planes, pi, mask, on)
    assert not any(m for _i, m in ids), "a tilt-on sample was mirrored"
    expected = encode_arrays(on["rel"], on["until"], on["interval"])
    planes = np.asarray(planes)
    for k, (i, _m) in enumerate(ids):
        np.testing.assert_array_equal(planes[k], expected[i])
        assert float(z[k]) == float(on["z"][i])


def test_tilt_off_samples_mirror_about_half_with_pi_and_mask_reversed():
    from tiltaz.train import ReplayBuffer

    off, on = _off_and_on()
    buffer = ReplayBuffer(100)
    buffer.add_shard("off", off, 3)
    planes, pi, mask, z = buffer.sample(2000, np.random.default_rng(7))
    ids = _identify(planes, pi, mask, off)  # also checks pi/mask flip with planes
    mirrored = sum(m for _i, m in ids)
    assert 800 <= mirrored <= 1200, mirrored
    for k, (i, _m) in enumerate(ids):
        assert float(z[k]) == float(off["z"][i])

    # Mixed buffer: the decision is per sample and by that sample's interval.
    # One shard holding both intervals (real shards mix them game by game), so
    # a buffer that decides mirroring once per shard fails.
    both = {k: np.concatenate([off[k], on[k]]) for k in ARRAY_KEYS}
    mixed = ReplayBuffer(100)
    mixed.add_shard("mixed", both, 5)
    planes, pi, mask, z = mixed.sample(2000, np.random.default_rng(8))
    ids = _identify(planes, pi, mask, both)
    n_off = len(off["z"])
    off_ids = [m for i, m in ids if i < n_off]
    on_ids = [m for i, m in ids if i >= n_off]
    assert on_ids and not any(on_ids), "a tilt-on sample was mirrored"
    assert len(off_ids) >= 500
    assert 0.4 <= sum(off_ids) / len(off_ids) <= 0.6, sum(off_ids) / len(off_ids)


# --- test promises due by M13 --------------------------------------------------


def test_promise_r61_save_checkpoint_keeps_adam_per_parameter_state(tmp_path):
    from tiltaz.model import load_net, make_net, save_checkpoint

    cfg = _cfg(run="m13_opt")
    torch.manual_seed(0)
    net = make_net(cfg)
    optimizer = torch.optim.Adam(net.parameters(), lr=cfg["lr"], weight_decay=cfg["weight_decay"])
    net.train()
    logits, value = net(torch.randn(3, 4, 4, 4))
    (logits.pow(2).sum() + value.sum()).backward()
    optimizer.step()
    saved = optimizer.state_dict()
    assert saved["state"], "the Adam step must populate per-parameter state"
    assert all({"step", "exp_avg", "exp_avg_sq"} <= set(s) for s in saved["state"].values())

    path = tmp_path / "ckpt_0000001.pt"
    save_checkpoint(path, net, optimizer, 1, cfg)
    loaded_net, ckpt = load_net(path)
    fresh = torch.optim.Adam(loaded_net.parameters(), lr=cfg["lr"], weight_decay=cfg["weight_decay"])
    fresh.load_state_dict(ckpt["optimizer"])
    restored = fresh.state_dict()

    assert restored["param_groups"] == saved["param_groups"]
    assert restored["state"].keys() == saved["state"].keys()
    for pid, state in saved["state"].items():
        assert restored["state"][pid].keys() == state.keys()
        for key, val in state.items():
            got = restored["state"][pid][key]
            if torch.is_tensor(val):
                assert torch.equal(got.cpu(), val.cpu()), (pid, key)
            else:
                assert got == val, (pid, key)


def test_promise_r65_write_shard_goes_through_atomic_write_bytes_with_final_path_and_bytes(tmp_path, monkeypatch):
    real = runio.atomic_write_bytes
    calls = []

    def spy(path, data):
        calls.append((Path(path), bytes(data)))
        return real(path, data)

    monkeypatch.setattr(runio, "atomic_write_bytes", spy)
    games = [_game(2, seed=1), _game(3, seed=2)]
    out_dir = tmp_path / "out"
    shard_id, path = write_shard(out_dir, "w1", games, {"run": "m13_spy", "ckpt_steps": [0, 0]})
    assert len(calls) == 1
    got_path, data = calls[0]
    assert got_path == out_dir / f"{shard_id}.npz" == Path(path)
    assert Path(path).read_bytes() == data
    with np.load(io.BytesIO(data), allow_pickle=False) as archive:
        assert set(archive.files) == set(ARRAY_KEYS) | {"meta"}
        for key in ARRAY_KEYS:
            np.testing.assert_array_equal(archive[key], np.concatenate([g[key] for g in games]))
        assert json.loads(str(archive["meta"]))["shard_id"] == shard_id
