"""Unit tests for the M14 held-out names, complementing the grader
tests/milestones/test_M14.py: the importable pieces of scripts/make_heldout.py
and scripts/eval_heldout.py, and the edges of the tiltaz.arena additions the
grader reaches only through its own helpers."""

import json

import numpy as np
import pytest

from scripts import eval_heldout, make_heldout
from scripts.make_heldout import collect, document_bytes, heldout_document
from tiltaz import arena
from tiltaz.config import save_config, validate_config
from tiltaz.game import TiltState
from tiltaz.mcts import UniformEvaluator
from tiltaz.solver import best_actions, move_values


# --- make_heldout ------------------------------------------------------------------


def test_collect_is_deterministic_and_a_smaller_count_is_a_prefix():
    small = collect(4, 4, 0, 10, seed=19)
    large = collect(4, 4, 0, 20, seed=19)
    assert small == large[:10]
    assert collect(4, 4, 0, 10, seed=19) == small
    # A different seed is a different stream.
    assert collect(4, 4, 0, 4, seed=20) != collect(4, 4, 0, 4, seed=19)[:4]


def test_kept_positions_recheck_with_the_solver_and_boards_are_unique():
    positions = collect(4, 4, 3, 12, seed=5)
    assert len(positions) == 12
    seen = set()
    for position in positions:
        state = TiltState.from_moves(4, 4, 3, position["moves"])
        assert not state.is_terminal()
        # The piece count is drawn from [4, rows*cols - 4] = [4, 12].
        assert 4 <= len(position["moves"]) <= 12
        assert position["scores"] == move_values(state)
        # Kept only when the legal scores are not all equal.
        assert len({s for s in position["scores"] if s is not None}) > 1
        # No board appears twice, and the solver's best columns agree with the
        # scores (the grader's perfect evaluator relies on that).
        key = state.key()
        assert key not in seen
        seen.add(key)
        best = max(s for s in position["scores"] if s is not None)
        assert best_actions(state) == [c for c, s in enumerate(position["scores"]) if s == best]


def test_document_split_is_even_odd_with_the_solver_source():
    positions = collect(4, 4, 0, 9, seed=3)
    doc = heldout_document(positions, 4, 4, 0)
    assert set(doc) == {"rows", "cols", "tilt_every", "source", "select", "gate"}
    assert doc["source"] == "tiltaz.solver"
    assert doc["select"] == positions[0::2]
    assert doc["gate"] == positions[1::2]
    assert len(doc["select"]) == 5 and len(doc["gate"]) == 4
    assert document_bytes(doc) == (json.dumps(doc, sort_keys=True, indent=1) + "\n").encode()


def test_collect_rejects_bad_count_and_oversized_boards():
    with pytest.raises(ValueError):
        collect(4, 4, 0, 0, seed=1)
    with pytest.raises(ValueError):  # 5x5 = 25 cells > MAX_CELLS
        collect(5, 5, 0, 1, seed=1)


# --- load_heldout ------------------------------------------------------------------

VALID = {"rows": 4, "cols": 4, "tilt_every": 0, "source": "test",
         "select": [{"moves": [0, 1], "scores": [0, -1, 1, 0]}], "gate": []}


def _write(tmp_path, doc, name="heldout.json"):
    path = tmp_path / name
    path.write_text(json.dumps(doc))
    return path


def test_load_heldout_round_trips_a_generated_file(tmp_path):
    positions = collect(4, 4, 3, 8, seed=3)
    doc = heldout_document(positions, 4, 4, 3)
    path = tmp_path / "heldout.json"
    path.write_bytes(document_bytes(doc))
    assert arena.load_heldout(path) == doc


def test_load_heldout_rejects_wrong_keys_rules_and_scores(tmp_path):
    bad_documents = [
        {**VALID, "extra": 1},                      # unexpected key
        {k: v for k, v in VALID.items() if k != "source"},  # missing key
        {**VALID, "tilt_every": 1},                 # check_rules
        {**VALID, "select": "no"},                  # split not a list
        {**VALID, "select": [{"moves": [0, 1], "scores": [0, -1, 1]}]},   # short scores
        {**VALID, "select": [{"moves": [0, 1], "scores": [0, -1, 1, 0, 0]}]},  # long scores
        {**VALID, "select": [{"moves": [0, 1], "scores": [0, -1, None, 0]}]},  # null on open
        {**VALID, "select": [{"moves": [0, 0, 0, 0], "scores": [0, -2, -3, -5]}]},  # no null on full
        # P1 wins vertically in column 0 on move 7; move 8 is after the game.
        {**VALID, "select": [{"moves": [0, 1, 0, 1, 0, 1, 0, 0],
                              "scores": [None, None, None, None]}]},
    ]
    for doc in bad_documents:
        with pytest.raises(ValueError):
            arena.load_heldout(_write(tmp_path, doc))


def test_load_heldout_rejects_missing_and_non_object_files(tmp_path):
    with pytest.raises(FileNotFoundError):
        arena.load_heldout(tmp_path / "missing.json")
    (tmp_path / "null.json").write_text("null")
    with pytest.raises(ValueError):
        arena.load_heldout(tmp_path / "null.json")


def test_load_heldout_accepts_a_null_only_on_a_full_column(tmp_path):
    doc = {**VALID, "select": [{"moves": [0, 0, 0, 0], "scores": [None, -2, -3, -5]}]}
    assert arena.load_heldout(_write(tmp_path, doc)) == doc


# --- score_choice ------------------------------------------------------------------


def test_score_choice_ties_signs_and_illegal_columns():
    assert arena.score_choice([2, -2, 2], 0) == (True, True)
    assert arena.score_choice([2, -2, 2], 2) == (True, True)
    assert arena.score_choice([2, -2, 2], 1) == (False, False)
    # Right sign, slower loss than the best.
    assert arena.score_choice([-2, -4], 1) == (False, True)
    # Draw next to a win: neither best nor the right sign.
    assert arena.score_choice([3, 0], 1) == (False, False)
    with pytest.raises(ValueError):  # illegal (full) column
        arena.score_choice([1, None], 1)
    with pytest.raises(ValueError):  # every column full
        arena.score_choice([None, None], 0)


# --- heldout_accuracy ----------------------------------------------------------------


class _BestColumnEvaluator:
    """All prior mass on the solver's first best column, value 0 (perfect)."""

    def evaluate(self, states):
        states = list(states)
        priors = []
        for state in states:
            action = best_actions(state)[0]
            priors.append([float(col == action) for col in range(state.cols)])
        return np.array(priors), np.zeros(len(states))


def test_heldout_accuracy_perfect_stub_is_one_on_a_generated_set():
    positions = collect(4, 4, 3, 10, seed=7)
    doc = heldout_document(positions, 4, 4, 3)
    assert arena.heldout_accuracy(_BestColumnEvaluator(), doc, "select", 1) == {
        "best": 1.0, "sign": 1.0, "count": 5, "sims": 1, "split": "select",
    }


def test_heldout_accuracy_empty_split_and_bad_arguments():
    doc = heldout_document([], 4, 4, 0)
    assert arena.heldout_accuracy(UniformEvaluator(), doc, "gate", 1) == {
        "best": 0.0, "sign": 0.0, "count": 0, "sims": 1, "split": "gate",
    }
    with pytest.raises(ValueError):
        arena.heldout_accuracy(UniformEvaluator(), doc, "train", 1)
    with pytest.raises(ValueError):
        arena.heldout_accuracy(UniformEvaluator(), doc, "select", 0)


def test_heldout_accuracy_uniform_is_deterministic_and_well_below_one():
    positions = collect(4, 4, 0, 20, seed=11)
    doc = heldout_document(positions, 4, 4, 0)
    first = arena.heldout_accuracy(UniformEvaluator(), doc, "select", 1)
    second = arena.heldout_accuracy(UniformEvaluator(), doc, "select", 1)
    assert first == second
    assert first["count"] == 10 and first["sims"] == 1
    assert first["best"] < 1.0 and first["sign"] < 1.0


# --- eval_heldout CLI ----------------------------------------------------------------


def _run_dir(tmp_path, run="m14t"):
    run_dir = tmp_path / "runs" / run
    (run_dir / "ckpt").mkdir(parents=True)
    cfg = validate_config({"run": run, "rows": 4, "cols": 4, "tilt_intervals": [0]})
    save_config(cfg, run_dir / "config.toml")
    return run_dir


def _heldout_file(tmp_path, doc, name="heldout.json"):
    path = tmp_path / name
    path.write_text(json.dumps(doc))
    return path


def test_eval_cli_exit_2_when_the_heldout_does_not_fit_the_run(tmp_path, capsys):
    run_dir = _run_dir(tmp_path)
    cases = [
        # 6x7 against a 4x4 run.
        {"rows": 6, "cols": 7, "tilt_every": 0, "source": "test",
         "select": [{"moves": [0, 1], "scores": [0, -1, 1, 0, 0, 0, 0]}], "gate": []},
        # tilt 3 against a run trained on [0] only.
        {"rows": 4, "cols": 4, "tilt_every": 3, "source": "test",
         "select": [{"moves": [], "scores": [0, 0, 1, 0]}], "gate": []},
    ]
    for i, doc in enumerate(cases):
        path = _heldout_file(tmp_path, doc, name=f"bad{i}.json")
        code = eval_heldout.main(["--run", str(run_dir), "--heldout", str(path),
                                  "--sims", "1", "--untrained", "--append"])
        assert code == 2
        assert not (run_dir / "arena" / "heldout.json").exists()


def test_eval_cli_untrained_prints_json_and_appends_one_entry_per_call(tmp_path, capsys):
    run_dir = _run_dir(tmp_path)
    doc = {"rows": 4, "cols": 4, "tilt_every": 0, "source": "test",
           "select": [{"moves": [0, 1], "scores": [0, -1, 1, 0]}],
           # Column 2 is full after four moves, so only its score may be null.
           "gate": [{"moves": [2, 2, 2, 2], "scores": [1, 0, None, -1]}]}
    path = _heldout_file(tmp_path, doc)
    argv = ["--run", str(run_dir), "--heldout", str(path), "--sims", "1",
            "--untrained", "--append"]
    assert eval_heldout.main(argv) == 0
    first = json.loads(capsys.readouterr().out)
    assert set(first) == {"best", "sign", "count", "sims", "split", "heldout", "step"}
    assert first["heldout"] == str(path)
    assert first["step"] == 0
    assert first["split"] == "select" and first["count"] == 1 and first["sims"] == 1

    assert eval_heldout.main([*argv, "--split", "gate"]) == 0
    second = json.loads(capsys.readouterr().out)
    assert second["split"] == "gate" and second["count"] == 1

    history = json.loads((run_dir / "arena" / "heldout.json").read_text())
    assert history == [first, second]

    # Without --append nothing new is written.
    assert eval_heldout.main(argv[:-1]) == 0
    capsys.readouterr()
    assert json.loads((run_dir / "arena" / "heldout.json").read_text()) == [first, second]


def test_eval_cli_exit_1_on_a_malformed_heldout_file(tmp_path, capsys):
    run_dir = _run_dir(tmp_path)
    path = _heldout_file(tmp_path, {**VALID, "tilt_every": 1})
    assert eval_heldout.main(["--run", str(run_dir), "--heldout", str(path),
                              "--sims", "1", "--untrained"]) == 1
    assert "tilt_every" in capsys.readouterr().err