"""Unit tests for tiltaz.experiment (M9). The grader is tests/milestones/test_M9.py.

Small budgets throughout (size 4, sims 4, 1-3 openings) to keep the suite fast;
the grader carries the heavy acceptance checks.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from tiltaz.experiment import aware_vs_blind, play_cli, sweep
from tiltaz.mcts import MCTS, SearchResult

ROOT = Path(__file__).resolve().parents[1]

SWEEP_KEYS = {"interval", "games", "p1_win", "p2_win", "draw", "mean_plies",
              "decided_by_tilt", "tilt_win_trigger", "tilt_win_other", "tilt_draw"}
BLIND_KEYS = {"interval", "games", "aware_score", "aware_as_p1_score", "aware_as_p2_score"}


def _capture():
    lines = []

    def print_fn(*args, sep=" ", end="\n"):
        lines.extend((sep.join(str(a) for a in args) + end).splitlines())

    return lines, print_fn


def _board_rows(lines):
    rows = [re.sub(r"\s+", "", line) for line in lines]
    return [row for row in rows if re.fullmatch(r"[.XO]{4}", row)]


# --- sweep -----------------------------------------------------------------------------


def test_sweep_rows_carry_the_brief_keys_and_the_rates_add_up():
    rows = sweep(4, [3], 4, 2, 1, jobs=1)
    assert [r["interval"] for r in rows] == [0, 3]  # interval 0 first, as the reference
    for row in rows:
        assert set(row) == SWEEP_KEYS
        assert row["games"] == 4  # 2 x openings
        assert row["p1_win"] + row["p2_win"] + row["draw"] == pytest.approx(1.0)
        assert (row["tilt_win_trigger"] + row["tilt_win_other"] + row["tilt_draw"]
                == pytest.approx(row["decided_by_tilt"]))
        assert all(0.0 <= row[k] <= 1.0 for k in
                   ("p1_win", "p2_win", "draw", "decided_by_tilt",
                    "tilt_win_trigger", "tilt_win_other", "tilt_draw"))
        assert row["mean_plies"] > 0
    assert rows[0]["decided_by_tilt"] == 0.0  # interval 0 never tilts


def test_sweep_puts_interval_zero_first_and_collapses_duplicates():
    rows = sweep(4, [0, 3, 0, 3], 4, 1, 2, jobs=1)
    assert [r["interval"] for r in rows] == [0, 3]


def test_sweep_rejects_an_interval_out_of_range():
    with pytest.raises(ValueError):
        sweep(4, [9], 4, 1, 0, jobs=1)


# --- aware vs blind ----------------------------------------------------------------------


def test_aware_vs_blind_keys_games_and_score_ranges():
    result = aware_vs_blind(4, 3, 4, 2, 3, jobs=1)
    assert set(result) == BLIND_KEYS
    assert result["interval"] == 3
    assert result["games"] == 4  # 2 x openings
    for key in ("aware_score", "aware_as_p1_score", "aware_as_p2_score"):
        assert 0.0 <= result[key] <= 1.0


# --- play_cli -----------------------------------------------------------------------------


def test_play_cli_validates_direction_and_human():
    with pytest.raises(ValueError):
        play_cli(4, 0, direction="sideways")
    with pytest.raises(ValueError):
        play_cli(4, 0, human=3)


def test_play_cli_quit_returns_none_and_prints_the_board_first():
    lines, print_fn = _capture()
    prompts = []

    def input_fn(prompt=""):
        prompts.append(prompt)
        return "q"

    outcome = play_cli(4, 0, direction="cw", sims=4, input_fn=input_fn, print_fn=print_fn)
    assert outcome is None
    assert len(prompts) == 1
    assert _board_rows(lines)[:4] == ["....", "....", "....", "...."]
    assert any("1 2 3 4" in line for line in lines)  # the column header
    assert "Tilt off" in lines
    assert any("Quit" in line for line in lines)


def test_play_cli_reprompts_on_bad_and_out_of_range_input():
    lines, print_fn = _capture()
    inputs = iter(["9", "abc", "2", "q"])
    prompts = []

    def input_fn(prompt=""):
        prompts.append(len(lines))
        return next(inputs)

    outcome = play_cli(4, 0, direction="cw", sims=4, input_fn=input_fn, print_fn=print_fn)
    assert outcome is None
    assert len(prompts) == 4  # 9 and abc re-prompt, then the move, then the quit
    text = "\n".join(lines)
    assert "out of range" in text and "not a number" in text


def _fixed_column_search(monkeypatch, column):
    """Patch MCTS.search so the AI always plays `column`."""
    def search(self, state, sims, *args, **kwargs):
        visits = np.zeros(state.cols)
        visits[column] = sims
        return SearchResult(visits=visits, q=0.0, priors=visits / sims)

    monkeypatch.setattr(MCTS, "search", search)


def test_play_cli_full_column_reprompts(monkeypatch):
    _fixed_column_search(monkeypatch, 3)  # the AI fills column 3
    lines, print_fn = _capture()
    inputs = iter(["4"] * 5 + ["q"])  # every human input targets displayed column 4 (internal 3)
    prompts = []

    def input_fn(prompt=""):
        prompts.append(len(lines))
        return next(inputs)

    outcome = play_cli(4, 0, direction="cw", sims=4, input_fn=input_fn, print_fn=print_fn)
    assert outcome is None
    assert len(prompts) == 6  # 2 moves, then the full column re-prompts, then the quit
    assert any("full" in line for line in lines)


def test_play_cli_completed_game_returns_the_outcome(monkeypatch):
    _fixed_column_search(monkeypatch, 0)  # the AI stacks column 0
    lines, print_fn = _capture()
    inputs = iter(["2", "2", "2", "2"])  # the human stacks column 1 into a vertical four
    prompts = []

    def input_fn(prompt=""):
        prompts.append(len(lines))
        return next(inputs)

    outcome = play_cli(4, 0, direction="cw", human=1, sims=4, input_fn=input_fn, print_fn=print_fn)
    assert outcome == 1  # P1 (the human) wins
    assert len(prompts) == 4  # the game ends on the 4th human move; no 5th prompt
    assert any("you win" in line for line in lines)


def test_play_cli_ccw_displays_the_mirror_and_maps_columns(monkeypatch):
    seen = []

    def search(self, state, sims, *args, **kwargs):
        seen.append(tuple(state.moves))
        visits = np.zeros(state.cols)
        visits[0] = sims
        return SearchResult(visits=visits, q=0.0, priors=visits / sims)

    monkeypatch.setattr(MCTS, "search", search)
    lines, print_fn = _capture()
    inputs = iter(["1", "q"])  # displayed column 1 for ccw is internal column 3
    prompts = []

    def input_fn(prompt=""):
        prompts.append(len(lines))
        return next(inputs)

    outcome = play_cli(4, 0, direction="ccw", sims=4, input_fn=input_fn, print_fn=print_fn)
    assert outcome is None
    assert seen == [(3,)]  # the internal game sees the mirrored column
    # the AI's internal column 0 is displayed as column 4 for ccw
    assert any("AI played column 4." in line for line in lines)
    # the last printed board block (before the quit) shows the mirrored board:
    # internal X(3,3) O(3,0) -> displayed X(3,0) O(3,3)
    assert _board_rows(lines)[-4:] == ["....", "....", "....", "X..O"]


def test_play_cli_prints_tilt_block_on_every_tilting_ply(monkeypatch):
    # 4x4, tilt every 2: the AI plays column 0, the human column 1; plies 2
    # and 4 (both the AI's) tilt, so exactly two TILT! blocks, each with the
    # drop board then the settled board.
    _fixed_column_search(monkeypatch, 0)
    lines, print_fn = _capture()
    inputs = iter(["2", "2", "q"])
    prompts = []

    def input_fn(prompt=""):
        prompts.append(len(lines))
        return next(inputs)

    outcome = play_cli(4, 2, direction="cw", sims=4, input_fn=input_fn, print_fn=print_fn)
    assert outcome is None
    tilts = [i for i, line in enumerate(lines) if line.strip() == "TILT!"]
    assert len(tilts) == 2  # ply 2 and ply 4
    for i in tilts:
        assert lines[i + 1] == "after drop:"
        assert lines[i + 6] == "after tilt:"


# --- CLI ----------------------------------------------------------------------------------


def test_cli_blind_writes_parseable_json_and_prints_a_table(tmp_path):
    out = tmp_path / "blind.json"
    completed = subprocess.run(
        [sys.executable, "-m", "tiltaz.experiment", "blind", "--size", "4",
         "--intervals", "2,3", "--sims", "4", "--openings", "2", "--seed", "1",
         "--jobs", "1", "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert completed.returncode == 0, completed.stderr
    assert "| aware_score |" in completed.stdout  # the markdown table
    rows = json.loads(out.read_text(encoding="utf-8"))
    assert isinstance(rows, list) and len(rows) == 2
    assert [r["interval"] for r in rows] == [2, 3]
    for row in rows:
        assert set(row) == BLIND_KEYS
        assert row["games"] == 4
        assert 0.0 <= row["aware_score"] <= 1.0


def test_cli_rejects_an_out_of_range_interval(tmp_path):
    out = tmp_path / "sweep.json"
    completed = subprocess.run(
        [sys.executable, "-m", "tiltaz.experiment", "sweep", "--size", "4",
         "--intervals", "9", "--sims", "4", "--openings", "1", "--seed", "0",
         "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert completed.returncode != 0
    assert not out.exists()  # nothing written on a rejected argument