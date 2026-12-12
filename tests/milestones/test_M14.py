"""M14 held-out generation, scoring, evaluation CLI, and the M13 read-spy promise."""

import json
import os
import random
import runpy
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

from tiltaz import runio
from tiltaz.config import save_config, validate_config
from tiltaz.game import TiltState
from tiltaz.mcts import NetEvaluator, UniformEvaluator
from tiltaz.model import make_net, save_checkpoint
from tiltaz.solver import best_actions, move_values

REPO = Path(__file__).resolve().parents[2]


def _read(path):
    return json.loads(path.read_text())


def _write(path, document):
    path.write_text(json.dumps(document))
    return path


def _document(select, gate, *, rows=4, cols=4, tilt=0, source="test"):
    return {
        "rows": rows, "cols": cols, "tilt_every": tilt, "source": source,
        "select": select, "gate": gate,
    }


def _reference_document(interval, count, seed):
    """Replay the specified random stream using only the earlier rules and solver."""
    rng = random.Random(seed)
    seen = set()
    kept = []
    while len(kept) < count:
        state = TiltState(4, 4, interval)
        target = rng.randint(4, 12)
        moves = []
        for _ in range(target):
            if state.is_terminal():
                break
            action = rng.choice(state.legal_actions())
            moves.append(action)
            state = state.play(action)
        if state.is_terminal() or state.key() in seen:
            continue
        seen.add(state.key())
        scores = move_values(state)
        if len({score for score in scores if score is not None}) > 1:
            kept.append({"moves": moves, "scores": scores})
    return _document(kept[::2], kept[1::2], tilt=interval, source="tiltaz.solver")


def _generate(tmp_path, interval, count, seed):
    path = tmp_path / f"heldout_{interval}_{count}.json"
    result = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "make_heldout.py"),
         "--rows", "4", "--cols", "4", "--tilt", str(interval),
         "--count", str(count), "--seed", str(seed), "--out", str(path)],
        cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(REPO)},
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return path


@pytest.mark.parametrize("interval", [0, 3])
def test_frozen_sets_match_seeded_solver_stream_and_smaller_counts_are_prefixes(tmp_path, interval):
    from tiltaz.arena import load_heldout

    frozen = REPO / "tests" / "fixtures" / f"heldout_4x4_t{interval}.json"
    expected = _reference_document(interval, 200, seed=7)
    assert _read(frozen) == expected
    assert load_heldout(frozen) == expected
    assert _read(_generate(tmp_path, interval, 200, seed=7)) == expected

    small = _read(_generate(tmp_path, interval, 10, seed=19))
    large = _read(_generate(tmp_path, interval, 20, seed=19))
    assert large == _reference_document(interval, 20, seed=19)
    assert small == {**large, "select": large["select"][:5], "gate": large["gate"][:5]}

    # Keep each mutation isolated so ignoring any one format rule fails.
    invalid_rules = {**expected, "tilt_every": 1}
    extra_key = {**expected, "extra": 1}
    position = next(
        p for split in ("select", "gate") for p in expected[split] if None in p["scores"]
    )
    scores = position["scores"]
    full = scores.index(None)
    legal = next(i for i, value in enumerate(scores) if value is not None)
    for invalid_scores in (
        scores[:-1],
        [0 if i == full else value for i, value in enumerate(scores)],
        [None if i == legal else value for i, value in enumerate(scores)],
    ):
        invalid_position = {**position, "scores": invalid_scores}
        path = _write(tmp_path / "invalid.json", {**expected, "select": [invalid_position]})
        with pytest.raises(ValueError):
            load_heldout(path)
    for invalid in (invalid_rules, extra_key):
        with pytest.raises(ValueError):
            load_heldout(_write(tmp_path / "invalid.json", invalid))


@pytest.mark.parametrize(("scores", "action", "expected"), [
    ([3, 3, -1, None], 0, (True, True)),
    ([3, 3, -1, None], 1, (True, True)),
    ([3, 3, -1, None], 2, (False, False)),
    ([-3, -5, -2, None], 2, (True, True)),
    ([-3, -5, -2, None], 0, (False, True)),
    ([5, 2, 0, -1], 1, (False, True)),
    ([5, 2, 0, -1], 2, (False, False)),
    ([0, -2, 0], 2, (True, True)),
    ([0, -2, 0], 1, (False, False)),
    ([3, 3, -1, None], 3, None),
])
def test_score_choice_distinguishes_optimal_columns_from_matching_outcome_sign(scores, action, expected):
    from tiltaz.arena import score_choice

    if expected is None:
        with pytest.raises(ValueError):
            score_choice(scores, action)
    else:
        assert score_choice(scores, action) == expected


class _OneHotEvaluator:
    def __init__(self, choose):
        self.choose = choose

    def evaluate(self, states):
        priors = []
        for state in states:
            action = self.choose(state)
            priors.append([float(col == action) for col in range(state.cols)])
        return np.array(priors), np.array([0.0] * len(states))


def _literal_heldout():
    return _document(
        select=[
            {"moves": [2, 0, 2, 0, 2, 1], "scores": [0, 5, 2, -1]},
            {"moves": [0, 0, 0, 0], "scores": [None, -2, -3, -5]},
        ],
        gate=[{"moves": [3, 1, 3, 1, 3, 0], "scores": [-2, -1, 0, 3]}],
    )


def test_heldout_accuracy_with_perfect_same_sign_and_uniform_evaluators(tmp_path):
    from tiltaz.arena import GATE_SIMS, heldout_accuracy, load_heldout

    assert GATE_SIMS == 200
    perfect_set = _reference_document(3, 10, seed=7)
    perfect = _OneHotEvaluator(lambda state: best_actions(state)[0])
    assert heldout_accuracy(perfect, perfect_set, "gate", 1) == {
        "best": 1.0, "sign": 1.0, "count": 5, "sims": 1, "split": "gate",
    }

    literal = _literal_heldout()
    literal["gate"] = []
    literal = load_heldout(_write(tmp_path / "literal.json", literal))
    # Column 2 on the first board is a smaller win. Column 3 on the second
    # board is a worse loss. Uniform search picks the lowest legal (0 and 1).
    choices = {(2, 0, 2, 0, 2, 1): 2, (0, 0, 0, 0): 3}
    same_sign = _OneHotEvaluator(lambda state: choices.get(tuple(state.moves), state.legal_actions()[0]))
    common = {"count": 2, "sims": 1, "split": "select"}
    assert heldout_accuracy(same_sign, literal, "select", 1) == {**common, "best": 0.0, "sign": 1.0}
    for _ in range(2):
        assert heldout_accuracy(UniformEvaluator(), literal, "select", 1) == {
            **common, "best": 0.5, "sign": 0.5,
        }


@pytest.fixture
def tiny_torch():
    previous = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        with torch.random.fork_rng(devices=[]):
            yield
    finally:
        torch.set_num_threads(previous)


def _run_config(tmp_path):
    run = tmp_path / "runs" / "m14"
    (run / "ckpt").mkdir(parents=True)
    (run / "games").mkdir()
    cfg = validate_config({
        "run": "m14", "rows": 4, "cols": 4, "tilt_intervals": [0],
        "blocks": 1, "channels": 4, "seed": 2,
    })
    save_config(cfg, run / "config.toml")
    return run, cfg


def _policy_only_scores(net, positions):
    """With one simulation, the highest legal root prior gets the only visit."""
    evaluator = NetEvaluator(net)
    best_hits = sign_hits = 0
    for position in positions:
        state = TiltState.from_moves(4, 4, 0, position["moves"])
        priors, _ = evaluator.evaluate([state])
        action = max(state.legal_actions(), key=lambda col: priors[0][col])
        scores = position["scores"]
        best = max(score for score in scores if score is not None)
        chosen = scores[action]
        best_hits += chosen == best
        sign_hits += (chosen > 0) == (best > 0) and (chosen < 0) == (best < 0)
    return {"best": best_hits / len(positions), "sign": sign_hits / len(positions)}


def test_eval_cli_checks_run_rules_and_atomically_appends_only_the_requested_split(
    tmp_path, monkeypatch, capsys, tiny_torch,
):
    run, cfg = _run_config(tmp_path)
    step = 7
    checkpoint = run / "ckpt" / runio.ckpt_name(step)
    torch.manual_seed(81)
    trained = make_net(cfg)
    save_checkpoint(checkpoint, trained, torch.optim.Adam(trained.parameters()), step, cfg)
    runio.atomic_write_json(run / "latest.json", {
        "step": step, "file": checkpoint.name, "sha256": runio.sha256_file(checkpoint),
        "rows": 4, "cols": 4,
    })
    torch.manual_seed(cfg["seed"])
    untrained = make_net(cfg)
    document = _literal_heldout()
    heldout = _write(tmp_path / "heldout.json", document)
    history = run / "arena" / "heldout.json"
    writes = []
    write_bytes = runio.atomic_write_bytes

    def record_write(path, data):
        if Path(path) == history:
            writes.append(json.loads(data))
        return write_bytes(path, data)

    monkeypatch.setattr(runio, "atomic_write_bytes", record_write)
    script = REPO / "scripts" / "eval_heldout.py"

    def evaluate(path, *flags):
        monkeypatch.setattr(sys, "argv", [
            str(script), "--run", str(run), "--heldout", str(path), "--sims", "1", *flags,
        ])
        try:
            runpy.run_path(str(script), run_name="__main__")
        except SystemExit as exc:
            if exc.code not in (None, 0):
                raise
        return json.loads(capsys.readouterr().out)

    expected_history = []
    for flags, net, split in (
        (("--step", str(step)), trained, "select"),
        (("--untrained",), untrained, "select"),
        (("--latest", "--split", "gate"), trained, "gate"),
    ):
        result = evaluate(heldout, *flags, "--append")
        expected = {
            **_policy_only_scores(net, document[split]),
            "count": len(document[split]), "sims": 1, "split": split, "heldout": str(heldout),
        }
        assert {key: result[key] for key in expected} == expected
        assert "step" in result
        if net is trained:
            assert result["step"] == step
        expected_history.append(result)
        assert _read(history) == expected_history
        assert writes == [expected_history[:i] for i in range(1, len(expected_history) + 1)]

    assert evaluate(heldout, "--step", str(step)) == expected_history[0]
    classic_position = {"moves": [0, 1, 0, 1], "scores": [0, -1, 1, 0, 0, 0, 0]}
    for invalid in (
        _document([classic_position], [], rows=6, cols=7),
        _document([{"moves": [], "scores": [0, 0, 1, 0]}], [], tilt=3),
    ):
        path = _write(tmp_path / "incompatible.json", invalid)
        with pytest.raises(SystemExit) as error:
            evaluate(path, "--untrained", "--append")
        assert error.value.code == 2
    assert _read(history) == expected_history
    assert len(writes) == 3


def test_unreadable_npz_is_rejected_and_never_retried(tmp_path, monkeypatch, tiny_torch):
    from tiltaz import selfplay, train

    run, _ = _run_config(tmp_path)
    trainer = train.Trainer(run)
    shard_id = "w1_" + "ab" * 16
    junk = run / "games" / f"{shard_id}.npz"
    junk.write_bytes(b"this is not an npz archive")
    real_read = selfplay.read_shard
    reads = []

    def record_read(path):
        reads.append(Path(path))
        return real_read(path)

    monkeypatch.setattr(selfplay, "read_shard", record_read)
    if hasattr(train, "read_shard"):
        monkeypatch.setattr(train, "read_shard", record_read)
    assert trainer.ingest() == 0
    assert trainer.ledger == {"shards": [], "rejected": [shard_id], "games_ingested": 0}
    assert reads == [junk]
    assert trainer.ingest() == 0
    assert reads == [junk]
