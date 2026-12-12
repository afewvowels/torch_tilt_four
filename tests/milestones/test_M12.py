"""M12 acceptance checks: self-play and shards on a single box (BRIEF M12:
tiltaz/selfplay.py, runio.validate_latest and the local part of tiltaz/farm.py,
port of Hex M8), plus the test promises due by M12 (_dev/PROMISES.md, from R4 /
M0 and R60 / M11).

The M12 names are imported INSIDE the test functions: the milestone is not
built yet, and the file must stay collectible so the promise tests (which cover
earlier milestones' code and must pass on correct code) can run.

Expected values are worked out by hand or by an independent method in this
file, never read back from the implementation:
- three scripted 4x4 games, each checked move by move with the M1 rules:
  SCRIPT_TILT_NONMOVER (tilt every 2; the final tilt gives P1, NOT the mover
  P2, a four), SCRIPT_TILT_DRAW (tilt every 2; the final tilt gives both
  players a four) and SCRIPT_FULL_DRAW (tilt off; the board fills with no four,
  the R6 board). Their z, until and interval rows are written out by hand.
- play_game is driven through those scripts with a fake MCTS (patched into
  tiltaz.mcts and tiltaz.selfplay) whose visit counts are known, so pi, the
  move choice and the temperature schedule are checked exactly.
- the validate_shard mutations start from a 2-game shard built by hand here
  (rules replayed with TiltState, the arrays written with np.savez_compressed),
  which validate_shard must first ACCEPT, so a validator that rejects
  everything fails.

Every worker_main call runs in a daemon thread with a bounded join and the
thread's exception is re-raised, so broken STOP / max_shards / error handling
fails one test instead of hanging the referee.
"""

import copy
import io
import json
import os
import re
import stat
import subprocess
import sys
import threading
import tomllib
from pathlib import Path

import numpy as np
import pytest
import torch

from tiltaz import runio
from tiltaz.config import save_config, validate_config
from tiltaz.game import P1, P2, TiltState

REPO = Path(__file__).resolve().parents[2]
SHARD_NAME_RE = r"^[A-Za-z0-9-]+_[0-9a-f]{32}\.npz$"
SHARD_ID_RE = r"^[A-Za-z0-9-]+_[0-9a-f]{32}$"
ARRAY_KEYS = {"rel", "until", "interval", "pi", "mask", "z"}
SHARD_DTYPES = {
    "rel": np.int8, "until": np.int8, "interval": np.int8,
    "pi": np.float32, "mask": np.uint8, "z": np.float32,
}
META_KEYS = {
    "shard_id", "run", "worker", "rows", "cols", "intervals", "game_lengths",
    "ckpt_steps", "n_games", "n_positions", "created",
}
LATEST_KEYS = {"step", "file", "sha256", "rows", "cols"}

# Hand-checked scripted games on 4x4 (each move legal, no earlier end):
# tilt every 2: tilts after plies 2, 4, 6, 8; ply 8 (P2 moves) tilts into
# X X X X on the bottom row -> outcome P1, the NON-mover.
SCRIPT_TILT_NONMOVER = (2, [0, 1, 1, 0, 0, 3, 2, 1], P1)
# tilt every 2; ply 10 (P2 moves) tilts into X X X X and O O O O -> draw.
SCRIPT_TILT_DRAW = (2, [0, 0, 0, 0, 0, 1, 0, 2, 1, 0], 0)
# tilt off; the board fills (R6 final board) with no four -> draw.
SCRIPT_FULL_DRAW = (0, [1, 0, 1, 0, 0, 1, 0, 1, 3, 2, 3, 2, 2, 3, 2, 3], 0)

# By hand: z from each position's side to move (P1 at even plies).
EXPECTED_Z = {
    "tilt_nonmover": [1.0, -1.0, 1.0, -1.0, 1.0, -1.0, 1.0, -1.0],
    "tilt_draw": [0.0] * 10,
    "full_draw": [0.0] * 16,
}
EXPECTED_UNTIL = {
    "tilt_nonmover": [2, 1, 2, 1, 2, 1, 2, 1],
    "tilt_draw": [2, 1] * 5,
    "full_draw": [0] * 16,
}
SCRIPTS = {
    "tilt_nonmover": SCRIPT_TILT_NONMOVER,
    "tilt_draw": SCRIPT_TILT_DRAW,
    "full_draw": SCRIPT_FULL_DRAW,
}


# --- helpers ----------------------------------------------------------------


def _cfg(run="m12_t", tilt_intervals=(3,), **overrides):
    base = {
        "run": run,
        "rows": 4,
        "cols": 4,
        "tilt_intervals": list(tilt_intervals),
        "blocks": 1,
        "channels": 8,
        "sims_selfplay": 8,
        "temp_moves": 2,
        "games_per_shard": 1,
        "leaf_batch": 1,
    }
    base.update(overrides)
    return validate_config(base)


def _replay(rows, cols, tilt_every, moves):
    """Independent per-position expectations from the M1 rules: the states
    before each move, plus the final state."""
    state = TiltState(rows, cols, tilt_every)
    states = []
    for a in moves:
        assert not state.is_terminal()
        states.append(state)
        state = state.play(int(a))
    return states, state


def _expected_z(states, outcome):
    out = []
    for s in states:
        if outcome == 0:
            out.append(0.0)
        else:
            out.append(1.0 if outcome == s.to_move else -1.0)
    return out


def _expected_until(tilt_every, n):
    return [tilt_every - (j % tilt_every) if tilt_every > 0 else 0 for j in range(n)]


def _expected_mask(board):
    return np.array([1 if board[0, c] == 0 else 0 for c in range(board.shape[1])], dtype=np.uint8)


def _check_sample_dtypes(samples, T, rows, cols):
    assert set(samples) == ARRAY_KEYS, set(samples)
    assert samples["rel"].shape == (T, rows, cols) and samples["rel"].dtype == np.int8
    assert samples["until"].shape == (T,) and samples["until"].dtype == np.int8
    assert samples["interval"].shape == (T,) and samples["interval"].dtype == np.int8
    assert samples["pi"].shape == (T, cols) and samples["pi"].dtype == np.float32
    assert samples["mask"].shape == (T, cols) and samples["mask"].dtype == np.uint8
    assert samples["z"].shape == (T,) and samples["z"].dtype == np.float32


def _make_run(tmp_path, run="m12_wm", cfg=None):
    """A run dir (basename == cfg run) with config.toml, ckpt/, games/ and
    workers/w1/outbox/."""
    cfg = cfg if cfg is not None else _cfg(run=run)
    assert cfg["run"] == run
    run_dir = tmp_path / run
    (run_dir / "ckpt").mkdir(parents=True)
    (run_dir / "games").mkdir(parents=True)
    (run_dir / "workers" / "w1" / "outbox").mkdir(parents=True)
    save_config(cfg, run_dir / "config.toml")
    return run_dir


def _write_real_checkpoint(run_dir, cfg, step=1):
    from tiltaz.model import make_net, save_checkpoint

    torch.manual_seed(0)
    net = make_net(cfg)
    optimizer = torch.optim.Adam(net.parameters(), lr=cfg["lr"], weight_decay=cfg["weight_decay"])
    name = runio.ckpt_name(step)
    ckpt_path = run_dir / "ckpt" / name
    save_checkpoint(ckpt_path, net, optimizer, step, cfg)
    latest = {
        "step": step,
        "file": name,
        "sha256": runio.sha256_file(ckpt_path),
        "rows": cfg["rows"],
        "cols": cfg["cols"],
    }
    runio.atomic_write_json(run_dir / "latest.json", latest)
    return ckpt_path, latest


def _run_worker_in_thread(fn, *args, timeout=90, **kwargs):
    result = {}

    def target():
        try:
            result["value"] = fn(*args, **kwargs)
        except BaseException as exc:  # re-raised below, on the main thread
            result["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout=timeout)
    assert not thread.is_alive(), (
        f"worker_main did not return within {timeout} s: broken STOP / max_shards / error handling"
    )
    if "error" in result:
        raise result["error"]
    return result.get("value")


class FakeTransport:
    """Stands in for LocalTransport in the worker_main error-routing tests."""

    def __init__(self, latest_info=None, push_error=None, ckpt_path=None, on_push=None):
        self._latest_info = latest_info
        self._push_error = push_error
        self._ckpt_path = ckpt_path
        self._on_push = on_push
        self.pushes = []

    def latest(self):
        return self._latest_info

    def fetch_checkpoint(self, info):
        return self._ckpt_path

    def push_shard(self, local_path, shard_id):
        self.pushes.append((str(local_path), shard_id))
        if self._on_push is not None:
            self._on_push(local_path, shard_id)
        if self._push_error is not None:
            raise self._push_error
        return "accepted"


def _subprocess_env():
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(REPO) + (os.pathsep + existing if existing else "")
    return env


# --- the fake MCTS used to script play_game ----------------------------------


def _install_fake_mcts(monkeypatch, script_moves, rows, cols, tilt_every, temp_moves):
    """Patch MCTS and select_action wherever selfplay can reach them.

    The fake search checks it is given the scripted position. While
    ply < temp_moves it returns 3 visits on the scripted move and 5 on another
    legal column, so the scripted move is legal but NOT the argmax; the fake
    select_action returns the scripted move for temperature 1 (standing in
    for a sample), so record["moves"] == script proves the returned move was
    played (an implementation that plays the argmax anyway diverges). From
    temp_moves on, it returns 5 on the scripted move, 2 and 1 on two other
    legal columns (sum 8), and select_action is the real one. Every
    select_action call is recorded with its temperature."""
    import tiltaz.mcts as mcts_mod
    import tiltaz.selfplay as selfplay_mod
    from tiltaz.mcts import SearchResult

    real_select = mcts_mod.select_action
    log = {"init": [], "search": [], "temps": [], "visits": [], "pending": None}

    class FakeMCTS:
        def __init__(self, evaluator, c_puct=1.5, dirichlet_alpha=1.0, dirichlet_frac=0.25, leaf_batch=1):
            log["init"].append(
                {"evaluator": evaluator, "c_puct": c_puct, "dirichlet_alpha": dirichlet_alpha,
                 "dirichlet_frac": dirichlet_frac, "leaf_batch": leaf_batch}
            )

        def search(self, state, sims, add_noise=False, rng=None):
            ply = state.ply
            assert (state.rows, state.cols, state.tilt_every) == (rows, cols, tilt_every)
            assert list(state.moves) == list(script_moves[:ply]), (
                "play_game searched a position that is not the scripted one"
            )
            log["search"].append({"sims": sims, "add_noise": add_noise})
            a = script_moves[ply]
            legal = state.legal_actions()
            visits = np.zeros(cols, dtype=np.float64)
            if ply < temp_moves:
                others = [c for c in legal if c != a]
                assert others, "a temperature-1 ply needs a second legal column"
                visits[a] = 3.0
                visits[others[0]] = 5.0
            else:
                visits[a] = 5.0
                others = [c for c in legal if c != a]
                if others:
                    visits[others[0]] += 2.0
                    visits[others[-1]] += 1.0
                else:
                    visits[a] = 8.0
            log["visits"].append(visits.copy())
            log["pending"] = a
            return SearchResult(visits=visits.copy(), q=0.0, priors=visits / visits.sum())

    def fake_select(visits, temperature, rng):
        log["temps"].append(temperature)
        if temperature == 1:
            return int(log["pending"])
        return real_select(visits, temperature, rng)

    monkeypatch.setattr(mcts_mod, "MCTS", FakeMCTS)
    monkeypatch.setattr(mcts_mod, "select_action", fake_select)
    monkeypatch.setattr(selfplay_mod, "MCTS", FakeMCTS, raising=False)
    monkeypatch.setattr(selfplay_mod, "select_action", fake_select, raising=False)
    return log


# --- acceptance 1: shapes, dtypes, pi, mask, z, until, interval ---------------


@pytest.mark.parametrize("name", sorted(SCRIPTS))
def test_play_game_scripted_pi_z_until_interval_and_temperature_exact(monkeypatch, name):
    from tiltaz.selfplay import play_game

    tilt_every, moves, outcome = SCRIPTS[name]
    temp_moves = 3
    cfg = _cfg(
        run="m12_pg", tilt_intervals=[tilt_every] if tilt_every == 0 else [2, 3],
        sims_selfplay=8, temp_moves=temp_moves, c_puct=2.5, dirichlet_alpha=0.7,
        dirichlet_frac=0.1, leaf_batch=3,
    )
    log = _install_fake_mcts(monkeypatch, moves, 4, 4, tilt_every, temp_moves)
    evaluator = object()
    samples, record = play_game(evaluator, (4, 4, tilt_every), cfg, np.random.default_rng(0))

    # The record is the scripted game.
    assert set(record) == {"moves", "outcome", "tilt_every"}, set(record)
    assert [int(a) for a in record["moves"]] == moves
    assert record["outcome"] == outcome
    assert record["tilt_every"] == tilt_every

    T = len(moves)
    _check_sample_dtypes(samples, T, 4, 4)

    # MCTS built from cfg, searched with sims_selfplay and root noise.
    assert log["init"], "play_game must build an MCTS"
    for init in log["init"]:
        assert init["evaluator"] is evaluator
        assert init["c_puct"] == 2.5
        assert init["dirichlet_alpha"] == 0.7
        assert init["dirichlet_frac"] == 0.1
        assert init["leaf_batch"] == 3
    assert len(log["search"]) == T
    for call in log["search"]:
        assert call["sims"] == 8
        assert call["add_noise"] is True

    # Temperature 1 for plies < temp_moves, then 0.
    assert len(log["temps"]) == T
    assert log["temps"] == [1] * temp_moves + [0] * (T - temp_moves), log["temps"]

    # pi = visits / sum(visits), exactly the fake's visit counts.
    expected_pi = np.stack([v / v.sum() for v in log["visits"]]).astype(np.float32)
    np.testing.assert_allclose(samples["pi"], expected_pi, rtol=0, atol=1e-6)

    # z, until, interval by hand; rel and mask from the replayed states.
    assert samples["z"].tolist() == EXPECTED_Z[name]
    assert samples["until"].tolist() == EXPECTED_UNTIL[name]
    assert samples["interval"].tolist() == [tilt_every] * T
    states, final = _replay(4, 4, tilt_every, moves)
    assert final.outcome == outcome
    for t, s in enumerate(states):
        np.testing.assert_array_equal(samples["rel"][t], (s.board * s.to_move).astype(np.int8), err_msg=str(t))
        np.testing.assert_array_equal(samples["mask"][t], _expected_mask(s.board), err_msg=str(t))
        assert np.all(samples["pi"][t][samples["mask"][t] == 0] == 0.0), t


@pytest.mark.parametrize(
    "tilt_every,seed,leaf_batch",
    [(0, 0, 1), (0, 1, 4), (2, 2, 1), (2, 3, 4), (3, 4, 1), (3, 5, 4)],
)
def test_play_game_real_search_shapes_pi_mask_and_z_across_tilts(tilt_every, seed, leaf_batch):
    from tiltaz.mcts import StubEvaluator
    from tiltaz.selfplay import play_game

    sims = 8
    temp_moves = 2
    cfg = _cfg(
        run="m12_pg", tilt_intervals=[0] if tilt_every == 0 else [2, 3],
        sims_selfplay=sims, temp_moves=temp_moves, leaf_batch=leaf_batch,
    )
    samples, record = play_game(StubEvaluator(), (4, 4, tilt_every), cfg, np.random.default_rng(seed))
    moves = [int(a) for a in record["moves"]]
    T = len(moves)
    assert T >= 7, "no four is possible before ply 7"
    _check_sample_dtypes(samples, T, 4, 4)
    assert record["tilt_every"] == tilt_every

    states, final = _replay(4, 4, tilt_every, moves)
    assert final.is_terminal()
    assert record["outcome"] == final.outcome

    pi, mask, z = samples["pi"], samples["mask"], samples["z"]
    for t, s in enumerate(states):
        np.testing.assert_array_equal(samples["rel"][t], (s.board * s.to_move).astype(np.int8), err_msg=str(t))
        np.testing.assert_array_equal(mask[t], _expected_mask(s.board), err_msg=str(t))
        assert float(pi[t].sum()) == pytest.approx(1.0, abs=1e-5), t
        assert np.all(pi[t] >= 0), t
        assert np.all(pi[t][mask[t] == 0] == 0.0), t
        # visits / sum(visits) with sum == sims: every entry is k / sims.
        scaled = pi[t].astype(np.float64) * sims
        np.testing.assert_allclose(scaled, np.round(scaled), atol=1e-4, err_msg=str(t))
        # Temperature 0 after temp_moves: the move is the (first) argmax.
        if t >= temp_moves:
            assert moves[t] == int(np.argmax(pi[t])), t
        else:
            assert pi[t][moves[t]] > 0, t
    assert samples["until"].tolist() == _expected_until(tilt_every, T)
    assert samples["interval"].tolist() == [tilt_every] * T

    # z from the replayed outcome; consecutive values negate, or all 0.
    assert z.tolist() == _expected_z(states, final.outcome)
    if final.outcome == 0:
        assert np.all(z == 0)
    else:
        for t in range(T - 1):
            assert z[t + 1] == -z[t], t
    if tilt_every > 0:
        # At least one tilt happened between two recorded positions, so the
        # z pair across it is covered by the check above.
        tilted = [t for t in range(1, T) if states[t].ply % tilt_every == 0]
        assert tilted, "expected a tilt ply inside the game"


# --- acceptance 3: a recorded game replays legally; outcome vs first z --------


@pytest.mark.parametrize("tilt_every,seed", [(0, 11), (2, 12), (3, 13), (3, 14)])
def test_recorded_game_replays_legally_and_outcome_matches_first_z(tilt_every, seed):
    from tiltaz.mcts import StubEvaluator
    from tiltaz.selfplay import play_game

    cfg = _cfg(run="m12_pg", tilt_intervals=[0] if tilt_every == 0 else [2, 3], sims_selfplay=8)
    samples, record = play_game(StubEvaluator(), (4, 4, tilt_every), cfg, np.random.default_rng(seed))
    final = TiltState.from_moves(4, 4, tilt_every, [int(a) for a in record["moves"]])
    assert final.is_terminal(), "a recorded game must be a full game"
    assert record["outcome"] == final.outcome
    z0 = float(samples["z"][0])
    expected = 0.0 if final.outcome == 0 else (1.0 if final.outcome == P1 else -1.0)
    assert z0 == expected, (final.outcome, z0)


def test_recorded_game_where_a_tilt_wins_for_the_non_mover_scores_p1(monkeypatch):
    """The last mover is P2, but the tilt gives P1 the four: z[0] (P1 to
    move) must be +1. A z rule of 'the last mover won' gives -1."""
    from tiltaz.selfplay import play_game

    tilt_every, moves, outcome = SCRIPT_TILT_NONMOVER
    cfg = _cfg(run="m12_pg", tilt_intervals=[2, 3], temp_moves=0)
    _install_fake_mcts(monkeypatch, moves, 4, 4, tilt_every, 0)
    samples, record = play_game(object(), (4, 4, tilt_every), cfg, np.random.default_rng(0))
    assert record["outcome"] == P1 == outcome
    assert TiltState.from_moves(4, 4, tilt_every, record["moves"]).outcome == P1
    assert float(samples["z"][0]) == 1.0
    assert float(samples["z"][-1]) == -1.0  # P2 to move at the last position


# --- acceptance 2: tilt_intervals [2, 3] over 20 games (worker_main) ---------


def test_worker_main_20_games_use_both_intervals_and_meta_lists_them(tmp_path):
    from tiltaz.farm import LocalTransport
    from tiltaz.selfplay import read_shard, validate_shard, worker_main

    run = "m12_iv"
    cfg = _cfg(run=run, tilt_intervals=[2, 3], games_per_shard=20, sims_selfplay=4, temp_moves=2)
    run_dir = _make_run(tmp_path, run=run, cfg=cfg)
    outbox = run_dir / "workers" / "w1" / "outbox"
    _write_real_checkpoint(run_dir, cfg, step=1)

    threads = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        _run_worker_in_thread(
            worker_main, LocalTransport(run_dir), run_dir, "w1", cfg,
            outbox=outbox, seed=0, max_shards=1, retry_wait=0.01,
        )
    finally:
        torch.set_num_threads(threads)

    shards = sorted(p for p in (run_dir / "games").iterdir())
    assert len(shards) == 1, [p.name for p in shards]
    assert re.fullmatch(SHARD_NAME_RE, shards[0].name), shards[0].name
    assert not list(outbox.glob("*.npz")), "the outbox must be empty after an accepted push"

    arrays, meta = read_shard(shards[0])
    validate_shard(arrays, meta, cfg)
    assert meta["n_games"] == 20
    assert meta["ckpt_steps"] == [1] * 20
    assert meta["worker"] == "w1" and meta["run"] == run
    intervals = meta["intervals"]
    assert len(intervals) == 20
    assert set(intervals) == {2, 3}, intervals
    lengths = meta["game_lengths"]
    assert len(lengths) == 20 and sum(lengths) == len(arrays["z"]) == meta["n_positions"]

    # Each game's rows carry the interval meta lists for it, from the empty board.
    start = 0
    for g, (iv, n) in enumerate(zip(intervals, lengths)):
        seg = slice(start, start + n)
        assert arrays["interval"][seg].tolist() == [iv] * n, g
        assert arrays["until"][seg].tolist() == _expected_until(iv, n), g
        counts = [int(np.count_nonzero(r)) for r in arrays["rel"][seg]]
        assert counts == list(range(n)), g
        start += n


# --- acceptance 4: write_shard / read_shard round trip ------------------------


def _two_real_games():
    from tiltaz.mcts import StubEvaluator
    from tiltaz.selfplay import play_game

    cfg = _cfg(run="m12_shard", tilt_intervals=[2, 3], sims_selfplay=8)
    games = []
    for tilt_every, seed in ((2, 21), (3, 22)):
        samples, _ = play_game(StubEvaluator(), (4, 4, tilt_every), cfg, np.random.default_rng(seed))
        games.append(samples)
    return cfg, games


def test_write_shard_read_shard_round_trip_dtypes_meta_and_name(tmp_path):
    from tiltaz.selfplay import read_shard, validate_shard, write_shard

    cfg, games = _two_real_games()
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    meta_in = {"run": "m12_shard", "rows": 4, "cols": 4, "ckpt_steps": [7, 9]}
    shard_id, path = write_shard(out_dir, "w-2", games, meta_in)
    path = Path(path)

    assert re.fullmatch(SHARD_ID_RE, shard_id) and shard_id.startswith("w-2_")
    assert re.fullmatch(SHARD_NAME_RE, path.name), path.name
    assert path == out_dir / f"{shard_id}.npz"
    assert [p.name for p in out_dir.iterdir()] == [path.name], "no .tmp_ leftovers"

    # On disk: exactly the six arrays plus meta, with the §2.5 dtypes.
    with np.load(path, allow_pickle=False) as raw:
        assert set(raw.files) == ARRAY_KEYS | {"meta"}, raw.files
        assert raw["meta"].shape == () and raw["meta"].dtype.kind == "U"
        for key, dtype in SHARD_DTYPES.items():
            assert raw[key].dtype == dtype, (key, raw[key].dtype)

    arrays, meta = read_shard(path)
    assert "planes" not in arrays
    assert ARRAY_KEYS <= set(arrays) <= ARRAY_KEYS | {"meta"}, set(arrays)
    for key in ARRAY_KEYS:
        expected = np.concatenate([g[key] for g in games])
        assert arrays[key].dtype == SHARD_DTYPES[key], (key, arrays[key].dtype)
        np.testing.assert_array_equal(arrays[key], expected, err_msg=key)
    assert arrays["mask"].dtype == np.uint8

    assert set(meta) == META_KEYS, set(meta)
    lengths = [len(g["z"]) for g in games]
    assert meta["shard_id"] == shard_id
    assert meta["run"] == "m12_shard"
    assert meta["worker"] == "w-2"
    assert meta["rows"] == 4 and meta["cols"] == 4
    assert meta["intervals"] == [2, 3]
    assert meta["game_lengths"] == lengths
    assert meta["ckpt_steps"] == [7, 9]
    assert meta["n_games"] == 2
    assert meta["n_positions"] == sum(lengths)

    # A real self-play shard passes the shard check.
    validate_shard(arrays, meta, cfg)


@pytest.mark.parametrize("worker", ["w_1", "-w1", "", "a" * 33, "w 1"])
def test_write_shard_rejects_worker_names_failing_worker_re(tmp_path, worker):
    from tiltaz.selfplay import write_shard

    _cfg_, games = _two_real_games()
    with pytest.raises(ValueError):
        write_shard(tmp_path, worker, games, {"run": "m12_shard", "rows": 4, "cols": 4, "ckpt_steps": [1, 1]})
    assert not list(tmp_path.glob("*.npz"))


def test_new_shard_id_format_and_uniqueness():
    from tiltaz.selfplay import new_shard_id

    a, b = new_shard_id("w1"), new_shard_id("w1")
    assert re.fullmatch(r"w1_[0-9a-f]{32}", a), a
    assert a != b
    assert re.fullmatch(r"worker-2_[0-9a-f]{32}", new_shard_id("worker-2"))


def test_read_shard_raises_value_error_for_unreadable_or_incomplete_files(tmp_path):
    from tiltaz.selfplay import read_shard

    junk = tmp_path / ("w1_" + "ab" * 16 + ".npz")
    junk.write_bytes(b"not an npz file")
    with pytest.raises(ValueError):
        read_shard(junk)

    arrays, meta = _hand_shard()
    del arrays["pi"]
    missing = tmp_path / ("w1_" + "cd" * 16 + ".npz")
    _save_npz(missing, arrays, meta)
    with pytest.raises(ValueError):
        read_shard(missing)


def test_selfplay_cli_rejects_bad_worker_name_with_exit_2(tmp_path):
    run = "m12_cli"
    cfg = _cfg(run=run)
    run_dir = _make_run(tmp_path, run=run, cfg=cfg)
    (run_dir / "STOP").write_text("stop", encoding="utf-8")
    base = [sys.executable, "-m", "tiltaz.selfplay", str(run_dir), "--shards", "1"]

    bad = subprocess.run(base + ["--worker", "w_1"], cwd=str(tmp_path), env=_subprocess_env(),
                         capture_output=True, text=True, timeout=120)
    assert bad.returncode == 2, (bad.returncode, bad.stderr)
    assert not (run_dir / "workers" / "w_1").exists()

    # Control: the same call with a valid name gets past the check (STOP makes
    # it return at once).
    good = subprocess.run(base + ["--worker", "w1"], cwd=str(tmp_path), env=_subprocess_env(),
                          capture_output=True, text=True, timeout=120)
    assert good.returncode == 0, (good.returncode, good.stderr)


def test_selfplay_cli_refuses_a_run_dir_whose_name_differs_from_config_run(tmp_path):
    def run_cli(run_dir):
        return subprocess.run(
            [sys.executable, "-m", "tiltaz.selfplay", str(run_dir), "--worker", "w1", "--shards", "1"],
            cwd=str(tmp_path), env=_subprocess_env(), capture_output=True, text=True, timeout=120,
        )

    # Control: a dir named like its config's run (STOP present) exits 0.
    ok_dir = tmp_path / "other_run"
    ok_dir.mkdir()
    save_config(_cfg(run="other_run"), ok_dir / "config.toml")
    (ok_dir / "STOP").write_text("stop", encoding="utf-8")
    ok = run_cli(ok_dir)
    assert ok.returncode == 0, (ok.returncode, ok.stderr)

    # The same config in a dir with another name is refused.
    run_dir = tmp_path / "m12_dir"
    run_dir.mkdir()
    save_config(_cfg(run="other_run"), run_dir / "config.toml")
    (run_dir / "STOP").write_text("stop", encoding="utf-8")
    proc = run_cli(run_dir)
    assert proc.returncode != 0, proc.stdout
    assert not list((run_dir / "games").glob("*.npz")) if (run_dir / "games").exists() else True


def test_selfplay_cli_local_run_writes_one_valid_shard(tmp_path):
    from tiltaz.selfplay import read_shard, validate_shard

    run = "m12_cli"
    cfg = _cfg(run=run, tilt_intervals=[2, 3], games_per_shard=2, sims_selfplay=4)
    run_dir = _make_run(tmp_path, run=run, cfg=cfg)
    _write_real_checkpoint(run_dir, cfg, step=1)
    proc = subprocess.run(
        [sys.executable, "-m", "tiltaz.selfplay", str(run_dir), "--worker", "w1", "--shards", "1",
         "--device", "cpu", "--seed", "3"],
        cwd=str(tmp_path), env=_subprocess_env(), capture_output=True, text=True, timeout=180,
    )
    assert proc.returncode == 0, proc.stderr
    shards = list((run_dir / "games").glob("*.npz"))
    assert len(shards) == 1 and re.fullmatch(SHARD_NAME_RE, shards[0].name)
    assert shards[0].name.startswith("w1_")
    arrays, meta = read_shard(shards[0])
    validate_shard(arrays, meta, cfg)
    assert meta["n_games"] == 2 and meta["ckpt_steps"] == [1, 1]
    assert not list((run_dir / "workers" / "w1" / "outbox").glob("*.npz"))


# --- acceptance 5: validate_shard mutation list -------------------------------

V_CFG = dict(run="m12_v", tilt_intervals=[2, 3])
# Game 0: SCRIPT_TILT_NONMOVER (interval 2, 8 positions); game 1 (interval 3,
# 13 positions, ends with a P1 four) -- both checked in _hand_shard.
GAME1_MOVES = [0, 3, 2, 1, 0, 1, 2, 1, 0, 1, 2, 3, 1]


def _hand_game(tilt_every, moves):
    states, final = _replay(4, 4, tilt_every, moves)
    assert final.is_terminal()
    rel, until, interval, pi, mask, z = [], [], [], [], [], []
    for j, s in enumerate(states):
        rel.append((s.board * s.to_move).astype(np.int8))
        until.append(tilt_every - (j % tilt_every) if tilt_every else 0)
        interval.append(tilt_every)
        m = _expected_mask(s.board)
        mask.append(m)
        w = np.zeros(4, dtype=np.float64)
        legal = [c for c in range(4) if m[c]]
        for k, c in enumerate(legal):
            w[c] = k + 1  # non-uniform weights over legal columns
        pi.append(w / w.sum())
        z.append(0.0 if final.outcome == 0 else (1.0 if final.outcome == s.to_move else -1.0))
    return {
        "rel": np.stack(rel).astype(np.int8),
        "until": np.array(until, dtype=np.int8),
        "interval": np.array(interval, dtype=np.int8),
        "pi": np.stack(pi).astype(np.float32),
        "mask": np.stack(mask).astype(np.uint8),
        "z": np.array(z, dtype=np.float32),
    }


def _hand_shard():
    g0 = _hand_game(2, SCRIPT_TILT_NONMOVER[1])
    g1 = _hand_game(3, GAME1_MOVES)
    arrays = {k: np.concatenate([g0[k], g1[k]]) for k in ARRAY_KEYS}
    meta = {
        "shard_id": "w1_" + "ab" * 16,
        "run": "m12_v",
        "worker": "w1",
        "rows": 4,
        "cols": 4,
        "intervals": [2, 3],
        "game_lengths": [8, 13],
        "ckpt_steps": [1, 1],
        "n_games": 2,
        "n_positions": 21,
        "created": "2026-12-12T00:00:00+00:00",
    }
    assert len(arrays["z"]) == 21
    return arrays, meta


def _save_npz(path, arrays, meta):
    buf = io.BytesIO()
    np.savez_compressed(buf, **arrays, meta=np.array(json.dumps(meta)))
    Path(path).write_bytes(buf.getvalue())


def _first_index(arrays, pred):
    for t in range(len(arrays["z"])):
        if pred(t):
            return t
    raise AssertionError("the hand-made shard lacks the needed position")


def _mut_interval_not_in_cfg(a, m):
    # game 0 rows say 4 (consistent until), meta.intervals still says [2, 3]
    a["interval"][0:8] = 4
    a["until"][0:8] = _expected_until(4, 8)


def _mut_interval_not_meta(a, m):
    # game 1 rows say 2 (allowed by cfg, consistent until), meta says 3
    a["interval"][8:21] = 2
    a["until"][8:21] = _expected_until(2, 13)


def _mut_meta_interval_not_in_cfg(a, m):
    a["interval"][0:8] = 4
    a["until"][0:8] = _expected_until(4, 8)
    m["intervals"] = [4, 3]


def _mut_game_lengths(a, m):
    m["game_lengths"] = [9, 13]


def _mut_until_off_by_one(a, m):
    assert a["until"][1] == 1
    a["until"][1] = 2  # still a plausible value for interval 2


def _mut_rel_piece_count(a, m):
    t = 13  # game 1, ply 5: five pieces; drop one from the bottom row
    c = int(np.flatnonzero(a["rel"][t][3])[0])
    a["rel"][t][3][c] = 0


def _mut_rel_cell_two(a, m):
    t = 13
    r, c = np.argwhere(a["rel"][t] == 1)[0]
    a["rel"][t][r][c] = 2


def _mut_mask_two(a, m):
    t = 3
    c = int(np.flatnonzero(a["mask"][t])[0])
    a["mask"][t][c] = 2


def _mut_mask_zero_on_open_column(a, m):
    t = 4
    legal = np.flatnonzero(a["mask"][t])
    assert len(legal) >= 2
    c = int(legal[0])
    a["mask"][t][c] = 0
    a["pi"][t][c] = 0.0
    a["pi"][t] = a["pi"][t] / a["pi"][t].sum()


def _mut_pi_on_masked_column(a, m):
    t = _first_index(a, lambda t: (a["mask"][t] == 0).any())
    full = int(np.flatnonzero(a["mask"][t] == 0)[0])
    legal = int(np.flatnonzero(a["mask"][t])[0])
    a["pi"][t][:] = 0.0
    a["pi"][t][legal] = 0.75
    a["pi"][t][full] = 0.25


def _mut_negative_weights(a, m):
    t = 2
    legal = np.flatnonzero(a["mask"][t])
    a["pi"][t][:] = 0.0
    a["pi"][t][legal[0]] = -0.25
    a["pi"][t][legal[1]] = 1.25


def _mut_worker_underscore(a, m):
    m["worker"] = "w_1"
    m["shard_id"] = "w_1_" + "ab" * 16


def _mut_meta_rows(a, m):
    m["rows"] = 5


MUTATIONS = {
    "interval_rows_not_in_tilt_intervals": _mut_interval_not_in_cfg,
    "interval_rows_not_matching_meta": _mut_interval_not_meta,
    "meta_interval_not_in_tilt_intervals": _mut_meta_interval_not_in_cfg,
    "game_lengths_not_summing_to_T": _mut_game_lengths,
    "until_off_by_one": _mut_until_off_by_one,
    "rel_wrong_piece_count": _mut_rel_piece_count,
    "rel_cell_equal_to_2": _mut_rel_cell_two,
    "mask_value_2": _mut_mask_two,
    "mask_0_on_open_column": _mut_mask_zero_on_open_column,
    "pi_nonzero_on_masked_column": _mut_pi_on_masked_column,
    "legal_weights_minus_quarter_and_one_and_a_quarter": _mut_negative_weights,
    "worker_name_with_underscore": _mut_worker_underscore,
    "meta_rows_5": _mut_meta_rows,
}


def test_validate_shard_accepts_the_hand_made_two_game_shard(tmp_path):
    from tiltaz.selfplay import read_shard, validate_shard

    arrays, meta = _hand_shard()
    path = tmp_path / f"{meta['shard_id']}.npz"
    _save_npz(path, arrays, meta)
    got_arrays, got_meta = read_shard(path)
    for key in ARRAY_KEYS:
        assert got_arrays[key].dtype == arrays[key].dtype, key
        np.testing.assert_array_equal(got_arrays[key], arrays[key])
    assert got_meta == meta
    validate_shard(got_arrays, got_meta, _cfg(**V_CFG))


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_validate_shard_rejects_each_shared_mutation(tmp_path, name):
    from tiltaz.selfplay import read_shard, validate_shard

    cfg = _cfg(**V_CFG)
    arrays, meta = _hand_shard()
    # The unmutated shard passes, so the rejection below is caused by the edit.
    ok = tmp_path / "ok.npz"
    _save_npz(ok, arrays, meta)
    validate_shard(*read_shard(ok), cfg)

    arrays, meta = copy.deepcopy(arrays), copy.deepcopy(meta)
    MUTATIONS[name](arrays, meta)
    path = tmp_path / f"{meta['shard_id']}.npz"
    _save_npz(path, arrays, meta)
    got_arrays, got_meta = read_shard(path)
    with pytest.raises(ValueError):
        validate_shard(got_arrays, got_meta, cfg)


# §2.5 rules the shared mutation list never breaks (dtype, shape, pi sum, z
# values). Kept apart from MUTATIONS: M13 / M19a reuse that list, but only
# this file can test these rules. Each edit breaks exactly one rule.


def _rule_z_float64(a, m):
    a["z"] = a["z"].astype(np.float64)  # same values, dtype only


def _rule_rel_int16(a, m):
    a["rel"] = a["rel"].astype(np.int16)  # same values, dtype only


def _rule_pi_extra_column(a, m):
    T = a["pi"].shape[0]
    a["pi"] = np.concatenate([a["pi"], np.zeros((T, 1), dtype=np.float32)], axis=1)


def _rule_pi_sums_to_point_nine(a, m):
    t = 5
    row = a["pi"][t].astype(np.float64)
    assert row.sum() == pytest.approx(1.0, abs=1e-6)
    a["pi"][t] = (row * 0.9).astype(np.float32)
    assert float(a["pi"][t].astype(np.float64).sum()) == pytest.approx(0.9, abs=1e-5)
    assert np.all(np.isfinite(a["pi"][t])) and np.all(a["pi"][t] >= 0)
    assert np.all(a["pi"][t][a["mask"][t] == 0] == 0)


def _rule_z_two(a, m):
    assert a["z"][3] == -1.0
    a["z"][3] = 2.0


def _rule_z_half(a, m):
    assert a["z"][10] != 0.0
    a["z"][10] = 0.5


RULE_BREAKS = {
    "z_stored_as_float64": _rule_z_float64,
    "rel_stored_as_int16": _rule_rel_int16,
    "pi_shape_T_by_cols_plus_1": _rule_pi_extra_column,
    "pi_row_legal_weights_sum_0_9": _rule_pi_sums_to_point_nine,
    "z_value_2": _rule_z_two,
    "z_value_0_5": _rule_z_half,
}


@pytest.mark.parametrize("name", sorted(RULE_BREAKS))
def test_validate_shard_rejects_dtype_shape_pi_sum_and_z_value_breaks(tmp_path, name):
    from tiltaz.selfplay import read_shard, validate_shard

    cfg = _cfg(**V_CFG)
    arrays, meta = _hand_shard()
    ok = tmp_path / "ok.npz"
    _save_npz(ok, arrays, meta)
    validate_shard(*read_shard(ok), cfg)

    arrays, meta = copy.deepcopy(arrays), copy.deepcopy(meta)
    RULE_BREAKS[name](arrays, meta)
    path = tmp_path / f"{meta['shard_id']}.npz"
    _save_npz(path, arrays, meta)
    got_arrays, got_meta = read_shard(path)
    # read_shard returns arrays exactly as on disk, so the edit reaches validate_shard.
    for key in ARRAY_KEYS:
        assert got_arrays[key].dtype == arrays[key].dtype, key
        assert got_arrays[key].shape == arrays[key].shape, key
    with pytest.raises(ValueError):
        validate_shard(got_arrays, got_meta, cfg)


# --- acceptance 6: validate_latest and LocalTransport -------------------------

GOOD_LATEST = {"step": 1500, "file": "ckpt_0001500.pt", "sha256": "0123456789abcdef" * 4, "rows": 4, "cols": 4}


def test_validate_latest_accepts_correct_pointers():
    from tiltaz.runio import validate_latest

    obj = dict(GOOD_LATEST)
    assert validate_latest(obj, 4, 4) == GOOD_LATEST
    zero = {"step": 0, "file": "ckpt_0000000.pt", "sha256": "f" * 64, "rows": 6, "cols": 7}
    assert validate_latest(dict(zero), 6, 7) == zero


def _latest_bad_cases():
    cases = {
        "extra_key": dict(GOOD_LATEST, tilt_intervals=[4]),
        "step_str": dict(GOOD_LATEST, step="1500"),
        "step_bool": dict(GOOD_LATEST, step=True, file="ckpt_0000001.pt"),
        "step_float": dict(GOOD_LATEST, step=1500.0),
        "step_negative": dict(GOOD_LATEST, step=-1, file="ckpt_-000001.pt"),
        "file_other_step": dict(GOOD_LATEST, file="ckpt_0001501.pt"),
        "file_unpadded": dict(GOOD_LATEST, file="ckpt_1500.pt"),
        "file_with_dir": dict(GOOD_LATEST, file="ckpt/ckpt_0001500.pt"),
        "sha_63": dict(GOOD_LATEST, sha256="a" * 63),
        "sha_65": dict(GOOD_LATEST, sha256="a" * 65),
        "sha_upper": dict(GOOD_LATEST, sha256="ABCDEF0123456789" * 4),
        "sha_not_hex": dict(GOOD_LATEST, sha256="g" * 64),
        "rows_wrong": dict(GOOD_LATEST, rows=5),
        "cols_wrong": dict(GOOD_LATEST, cols=5),
        "rows_str": dict(GOOD_LATEST, rows="4"),
        "list": [dict(GOOD_LATEST)],
        "none": None,
    }
    for key in sorted(LATEST_KEYS):
        cases[f"missing_{key}"] = {k: v for k, v in GOOD_LATEST.items() if k != key}
    return cases


@pytest.mark.parametrize("name", sorted(_latest_bad_cases()))
def test_validate_latest_rejects_bad_pointers(name):
    from tiltaz.runio import validate_latest

    with pytest.raises(ValueError):
        validate_latest(_latest_bad_cases()[name], 4, 4)


def _transport_run(tmp_path, run="m12_lt"):
    run_dir = _make_run(tmp_path, run=run, cfg=_cfg(run=run))
    ckpt = run_dir / "ckpt" / "ckpt_0000001.pt"
    ckpt.write_bytes(b"checkpoint-bytes")
    good = {"step": 1, "file": "ckpt_0000001.pt", "sha256": runio.sha256_file(ckpt), "rows": 4, "cols": 4}
    return run_dir, ckpt, good


def test_local_transport_latest_and_fetch_checkpoint_with_valid_pointers(tmp_path):
    from tiltaz.farm import ChecksumError, LocalTransport

    run_dir, ckpt, good = _transport_run(tmp_path)
    transport = LocalTransport(run_dir)
    assert transport.latest() is None, "a missing latest.json means no checkpoint yet"
    runio.atomic_write_json(run_dir / "latest.json", good)
    assert transport.latest() == good
    assert Path(transport.fetch_checkpoint(good)) == ckpt

    # A valid pointer whose file has a different sha256: ChecksumError.
    wrong = dict(good, sha256="0" * 64)
    runio.atomic_write_json(run_dir / "latest.json", wrong)
    assert transport.latest() == wrong
    with pytest.raises(ChecksumError):
        transport.fetch_checkpoint(wrong)


@pytest.mark.parametrize("kind", ["extra_key", "list", "rows_differ_from_config"])
def test_local_transport_rejects_invalid_pointer_in_latest_and_fetch(tmp_path, kind):
    from tiltaz.farm import LocalTransport

    run_dir, ckpt, good = _transport_run(tmp_path)
    if kind == "extra_key":
        bad = dict(good, tilt_intervals=[3])  # right sha256, one key too many
    elif kind == "list":
        bad = [good]
    else:
        bad = dict(good, rows=5, cols=5)  # config says 4x4
    runio.atomic_write_json(run_dir / "latest.json", bad)
    transport = LocalTransport(run_dir)
    with pytest.raises(ValueError):
        transport.latest()
    with pytest.raises(ValueError):
        transport.fetch_checkpoint(bad)
    # The pointer is checked before any file is read: with the checkpoint
    # gone it is still a ValueError, not a missing-file error.
    ckpt.unlink()
    with pytest.raises(ValueError):
        transport.fetch_checkpoint(bad)


@pytest.mark.parametrize("kind", ["extra_key", "list"])
def test_worker_main_exits_with_an_error_on_an_invalid_pointer(tmp_path, kind):
    from tiltaz.farm import LocalTransport
    from tiltaz.selfplay import worker_main

    run_dir, _ckpt, good = _transport_run(tmp_path)
    bad = dict(good, tilt_intervals=[3]) if kind == "extra_key" else [good]
    runio.atomic_write_json(run_dir / "latest.json", bad)
    stop_path = run_dir / "STOP"

    class Counting:
        """LocalTransport that creates STOP after many latest() calls, so a
        worker that retries an invalid pointer returns (and fails the test)
        instead of hanging."""

        def __init__(self):
            self.inner = LocalTransport(run_dir)
            self.calls = 0

        def latest(self):
            self.calls += 1
            if self.calls > 20:
                stop_path.write_text("stop", encoding="utf-8")
            return self.inner.latest()

        def fetch_checkpoint(self, info):
            return self.inner.fetch_checkpoint(info)

        def push_shard(self, local_path, shard_id):
            return self.inner.push_shard(local_path, shard_id)

    transport = Counting()
    cfg = _cfg(run="m12_lt")
    with pytest.raises((ValueError, SystemExit)) as info:
        _run_worker_in_thread(
            worker_main, transport, run_dir, "w1", cfg,
            outbox=run_dir / "workers" / "w1" / "outbox", seed=0,
            stop_path=stop_path, retry_wait=0.01, timeout=60,
        )
    if isinstance(info.value, SystemExit):
        assert info.value.code not in (0, None)
    assert transport.calls <= 20, "an invalid pointer must be fatal, not retried"


# --- acceptance 7: the Hex M8 push / fetch / worker_main checks ---------------


def test_farm_exception_classes_hierarchy():
    from tiltaz.farm import ChecksumError, HubError, HubForbidden, HubRejected, ShardConflict

    for cls in (ChecksumError, HubError, HubRejected, ShardConflict, HubForbidden):
        assert issubclass(cls, Exception)
    assert issubclass(ShardConflict, HubRejected)
    assert issubclass(HubForbidden, HubRejected)
    assert not issubclass(HubError, HubRejected)
    assert not issubclass(ChecksumError, HubRejected)


def test_push_shard_accepted_then_duplicate_then_conflict(tmp_path, monkeypatch):
    from tiltaz.farm import LocalTransport, ShardConflict

    run_dir, _ckpt, _good = _transport_run(tmp_path)
    # push_shard must publish via runio.publish_no_replace (SPEC; callers use
    # runio through the module), not check-then-write.
    real_publish = runio.publish_no_replace
    published = []

    def recording_publish(path, data, *args, **kwargs):
        result = real_publish(path, data, *args, **kwargs)
        published.append((Path(path), bytes(data), result))
        return result

    monkeypatch.setattr(runio, "publish_no_replace", recording_publish)

    transport = LocalTransport(run_dir)
    local = tmp_path / "local_shard.npz"
    local.write_bytes(b"AAA-shard-bytes")
    shard_id = "w1_" + "cd" * 16
    stored = run_dir / "games" / f"{shard_id}.npz"

    assert transport.push_shard(local, shard_id) == "accepted"
    assert stored.read_bytes() == b"AAA-shard-bytes"
    assert transport.push_shard(local, shard_id) == "duplicate"
    assert [p.name for p in (run_dir / "games").iterdir()] == [stored.name]

    local.write_bytes(b"BBB-different-bytes")
    with pytest.raises(ShardConflict):
        transport.push_shard(local, shard_id)
    assert stored.read_bytes() == b"AAA-shard-bytes"
    assert [p.name for p in (run_dir / "games").iterdir()] == [stored.name]

    assert [(p.resolve(), d, r) for p, d, r in published] == [
        (stored.resolve(), b"AAA-shard-bytes", "created"),
        (stored.resolve(), b"AAA-shard-bytes", "same"),
        (stored.resolve(), b"BBB-different-bytes", "conflict"),
    ], "push_shard must call runio.publish_no_replace(games/<id>.npz, bytes) once per push"


def test_worker_main_switches_to_a_new_checkpoint_before_the_next_game(tmp_path):
    """latest() moves from step 1 to step 2 while the first shard is being
    pushed, i.e. between game 1 and game 2. Before each game the worker must
    compare the latest step with the loaded one, fetch step 2 and record it."""
    from tiltaz.selfplay import read_shard, validate_shard, worker_main

    cfg = _cfg(run="m12_wm", games_per_shard=1)
    run_dir = _make_run(tmp_path, run="m12_wm", cfg=cfg)
    outbox = run_dir / "workers" / "w1" / "outbox"
    ckpt1, info1 = _write_real_checkpoint(run_dir, cfg, step=1)
    ckpt2, info2 = _write_real_checkpoint(run_dir, cfg, step=2)
    assert ckpt1 != ckpt2 and info1["step"] == 1 and info2["step"] == 2

    class SwitchingTransport:
        def __init__(self):
            self.info = dict(info1)
            self.fetched = []
            self.metas = []

        def latest(self):
            return dict(self.info)

        def fetch_checkpoint(self, info):
            self.fetched.append(dict(info))
            return {1: ckpt1, 2: ckpt2}[info["step"]]

        def push_shard(self, local_path, shard_id):
            arrays, meta = read_shard(local_path)
            validate_shard(arrays, meta, cfg)
            self.metas.append(meta)
            if len(self.metas) == 1:
                self.info = dict(info2)
            return "accepted"

    transport = SwitchingTransport()
    _run_worker_in_thread(
        worker_main, transport, run_dir, "w1", cfg,
        outbox=outbox, seed=0, max_shards=2, retry_wait=0.01,
    )
    assert len(transport.metas) == 2, transport.metas
    assert transport.metas[0]["ckpt_steps"] == [1]
    assert transport.metas[1]["ckpt_steps"] == [2], "the second game must use the step-2 checkpoint"
    assert transport.fetched[0] == info1
    assert info2 in transport.fetched, "fetch_checkpoint must be called with the step-2 pointer"
    assert transport.fetched[-1] == info2
    assert not list(outbox.glob("*.npz"))


def test_worker_main_hubforbidden_raises_and_shard_stays_in_outbox(tmp_path):
    from tiltaz.farm import HubForbidden
    from tiltaz.selfplay import worker_main

    run_dir = _make_run(tmp_path)
    outbox = run_dir / "workers" / "w1" / "outbox"
    shard_id = "w1_" + "ab" * 16
    (outbox / f"{shard_id}.npz").write_bytes(b"stale shard")
    transport = FakeTransport(push_error=HubForbidden("bad token"))
    with pytest.raises(HubForbidden):
        _run_worker_in_thread(
            worker_main, transport, run_dir, "w1", _cfg(run="m12_wm"),
            outbox=outbox, seed=0, retry_wait=0.01,
        )
    assert (outbox / f"{shard_id}.npz").is_file()
    rejected = outbox / "rejected"
    assert not rejected.exists() or not list(rejected.iterdir())


def test_worker_main_hubrejected_moves_shard_to_rejected(tmp_path):
    from tiltaz.farm import HubRejected
    from tiltaz.selfplay import worker_main

    run_dir = _make_run(tmp_path)
    outbox = run_dir / "workers" / "w1" / "outbox"
    shard_id = "w1_" + "cd" * 16
    (outbox / f"{shard_id}.npz").write_bytes(b"stale shard")
    stop_path = run_dir / "STOP"
    stop_path.write_text("stop", encoding="utf-8")
    transport = FakeTransport(push_error=HubRejected("permanent"))
    _run_worker_in_thread(
        worker_main, transport, run_dir, "w1", _cfg(run="m12_wm"),
        outbox=outbox, seed=0, stop_path=stop_path, retry_wait=0.01,
    )
    assert (outbox / "rejected" / f"{shard_id}.npz").read_bytes() == b"stale shard"
    assert not (outbox / f"{shard_id}.npz").exists()


def test_worker_main_max_shards_one_produces_one_shard_and_empty_outbox(tmp_path):
    from tiltaz.farm import LocalTransport
    from tiltaz.selfplay import read_shard, validate_shard, worker_main

    cfg = _cfg(run="m12_wm", tilt_intervals=[3], games_per_shard=1)
    run_dir = _make_run(tmp_path, run="m12_wm", cfg=cfg)
    outbox = run_dir / "workers" / "w1" / "outbox"
    _write_real_checkpoint(run_dir, cfg, step=1)
    _run_worker_in_thread(
        worker_main, LocalTransport(run_dir), run_dir, "w1", cfg,
        outbox=outbox, seed=0, max_shards=1, retry_wait=0.01,
    )
    shards = sorted((run_dir / "games").iterdir())
    assert len(shards) == 1 and re.fullmatch(SHARD_NAME_RE, shards[0].name)
    assert not list(outbox.glob("*.npz"))
    arrays, meta = read_shard(shards[0])
    validate_shard(arrays, meta, cfg)
    assert meta["n_games"] == 1 and meta["ckpt_steps"] == [1] and meta["intervals"] == [3]
    assert meta["n_positions"] == len(arrays["z"]) >= 7


def test_worker_main_returns_when_stop_appears_during_the_run(tmp_path):
    from tiltaz.selfplay import worker_main

    cfg = _cfg(run="m12_wm", games_per_shard=1)
    run_dir = _make_run(tmp_path, run="m12_wm", cfg=cfg)
    outbox = run_dir / "workers" / "w1" / "outbox"
    ckpt_path, latest = _write_real_checkpoint(run_dir, cfg, step=1)
    stop_path = run_dir / "STOP"
    assert not stop_path.exists()

    def create_stop(_local_path, _shard_id):
        stop_path.write_text("stop", encoding="utf-8")

    transport = FakeTransport(latest_info=latest, ckpt_path=ckpt_path, on_push=create_stop)
    _run_worker_in_thread(
        worker_main, transport, run_dir, "w1", cfg,
        outbox=outbox, seed=0, max_shards=None, stop_path=stop_path, retry_wait=0.01,
    )
    assert len(transport.pushes) == 1, transport.pushes


def test_worker_main_pushes_a_shard_left_in_the_outbox_on_start(tmp_path):
    from tiltaz.selfplay import worker_main

    run_dir = _make_run(tmp_path)
    outbox = run_dir / "workers" / "w1" / "outbox"
    shard_id = "w1_" + "ef" * 16
    (outbox / f"{shard_id}.npz").write_bytes(b"pre-existing shard")
    stop_path = run_dir / "STOP"
    stop_path.write_text("stop", encoding="utf-8")
    transport = FakeTransport(latest_info=None)
    _run_worker_in_thread(
        worker_main, transport, run_dir, "w1", _cfg(run="m12_wm"),
        outbox=outbox, seed=0, stop_path=stop_path, retry_wait=0.01,
    )
    assert any(sid == shard_id for _, sid in transport.pushes), transport.pushes
    assert not list(outbox.glob("*.npz"))


def test_worker_main_conflicting_outbox_shard_ends_up_in_rejected(tmp_path):
    from tiltaz.farm import LocalTransport
    from tiltaz.selfplay import worker_main

    run_dir = _make_run(tmp_path)
    outbox = run_dir / "workers" / "w1" / "outbox"
    games_dir = run_dir / "games"
    shard_id = "w1_" + "12" * 16
    (games_dir / f"{shard_id}.npz").write_bytes(b"bytes-already-in-games")
    (outbox / f"{shard_id}.npz").write_bytes(b"bytes-in-outbox")
    stop_path = run_dir / "STOP"
    stop_path.write_text("stop", encoding="utf-8")
    _run_worker_in_thread(
        worker_main, LocalTransport(run_dir), run_dir, "w1", _cfg(run="m12_wm"),
        outbox=outbox, seed=0, stop_path=stop_path, retry_wait=0.01,
    )
    assert (outbox / "rejected" / f"{shard_id}.npz").read_bytes() == b"bytes-in-outbox"
    assert (games_dir / f"{shard_id}.npz").read_bytes() == b"bytes-already-in-games"
    assert not (outbox / f"{shard_id}.npz").exists()


# --- promise R4 / M0: runio fsyncs the complete temp file; save_config -------


def _watch_fsync(monkeypatch):
    """Record (dev, ino, size) of every regular file fsync'd, and every
    os.replace / os.link source as (dev, ino, size) at the moment of the call."""
    synced, published = [], []
    real_fsync, real_replace, real_link = os.fsync, os.replace, os.link

    def fsync(fd):
        st = os.fstat(fd)
        if stat.S_ISREG(st.st_mode):
            synced.append((st.st_dev, st.st_ino, st.st_size))
        return real_fsync(fd)

    def _record(op, src):
        st = os.stat(src)
        published.append((op, (st.st_dev, st.st_ino, st.st_size), list(synced)))

    def replace(src, dst, *args, **kwargs):
        _record("replace", src)
        return real_replace(src, dst, *args, **kwargs)

    def link(src, dst, *args, **kwargs):
        _record("link", src)
        return real_link(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(os, "link", link)
    return published


@pytest.mark.parametrize("how", ["atomic_write_bytes", "atomic_write_json", "publish_no_replace"])
def test_promise_r4_runio_fsyncs_complete_tmp_file_before_replace_or_link(tmp_path, monkeypatch, how):
    data = bytes(range(256)) * 1200  # 300 KB: bigger than any write buffer
    target = tmp_path / "out.bin"
    published = _watch_fsync(monkeypatch)
    if how == "atomic_write_bytes":
        runio.atomic_write_bytes(target, data)
        op = "replace"
    elif how == "atomic_write_json":
        runio.atomic_write_json(target, {"blob": "x" * 200_000})
        op = "replace"
    else:
        assert runio.publish_no_replace(target, data) == "created"
        op = "link"
    monkeypatch.undo()

    expected_size = target.stat().st_size
    if how == "atomic_write_bytes" or how == "publish_no_replace":
        assert target.read_bytes() == data
    ops = [p for p in published if p[0] == op]
    assert len(ops) == 1, published
    _op, src_id, synced_before = ops[0]
    assert src_id[2] == expected_size, "the published tmp file must be complete"
    assert src_id in synced_before, (
        "the tmp file must be fsync'd, at its full size, before os.%s" % op
    )
    assert not [p for p in tmp_path.iterdir() if runio.is_tmp(p.name)]


def test_promise_r4_save_config_writes_through_runio_atomic_write_bytes(tmp_path, monkeypatch):
    cfg = _cfg(run="m12_cfg", tilt_intervals=[2, 3])
    target = tmp_path / "m12_cfg.toml"
    calls = []
    real = runio.atomic_write_bytes

    def recording(path, data):
        calls.append((Path(path), bytes(data)))
        return real(path, data)

    monkeypatch.setattr(runio, "atomic_write_bytes", recording)
    save_config(cfg, target)
    assert len(calls) == 1, calls
    assert calls[0][0] == target
    assert tomllib.loads(calls[0][1].decode("utf-8")) == cfg
    assert target.read_bytes() == calls[0][1]

    # A failing atomic write must surface, and nothing is written directly.
    other = tmp_path / "other.toml"

    def failing(path, data):
        raise OSError("injected")

    monkeypatch.setattr(runio, "atomic_write_bytes", failing)
    with pytest.raises(OSError):
        save_config(cfg, other)
    assert not other.exists()


# --- promise R60 / M11: policy pooling order and content ---------------------


def test_promise_r60_policy_pooling_rows_are_mean0_mean1_max0_max1_over_rows():
    from tiltaz.model import TiltNet

    rows, cols = 4, 5  # non-square: pooling over columns would change the shape
    net = TiltNet(blocks=1, channels=4).eval()

    # Deterministic non-negative feature map (unchanged by the ReLU after the
    # BN), with different row means and row maxima per channel and column,
    # and a different second batch item.
    feat = np.zeros((2, 2, rows, cols), dtype=np.float32)
    for b in range(2):
        for r in range(rows):
            for c in range(cols):
                feat[b, 0, r, c] = (b + 1) * (((r * 3 + c) % rows) + 10 * c)
                feat[b, 1, r, c] = (b + 1) * (100 + (r - 1.5) ** 2 + 3 * c)
    expected = np.concatenate(
        [feat.mean(axis=2), feat.max(axis=2)], axis=1
    )  # [B, 4, cols] = mean_ch0, mean_ch1, max_ch0, max_ch1
    # The four rows really differ, so a dropped max or a swapped order fails.
    for i in range(4):
        for j in range(i + 1, 4):
            assert not np.allclose(expected[:, i], expected[:, j])

    captured = []
    h1 = net.policy_bn.register_forward_hook(
        lambda _m, _inp, out: torch.from_numpy(feat).to(out.dtype)
    )
    h2 = net.policy_mix.register_forward_pre_hook(lambda _m, args: captured.append(args[0].detach().clone()))
    try:
        with torch.no_grad():
            logits, _value = net(torch.zeros(2, 4, rows, cols))
    finally:
        h1.remove()
        h2.remove()
    assert len(captured) == 1
    got = captured[0].numpy()
    assert got.shape == (2, 4, cols), got.shape
    np.testing.assert_allclose(got, expected, rtol=1e-6, atol=1e-5)
    # And the logits are policy_mix applied to exactly that input.
    w = net.policy_mix.weight.detach().numpy()[0, :, 0]
    bias = float(net.policy_mix.bias.detach().numpy()[0])
    np.testing.assert_allclose(
        logits.numpy(), np.einsum("k,bkc->bc", w, expected) + bias, rtol=1e-5, atol=1e-4
    )
