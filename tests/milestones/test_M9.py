"""M9 acceptance checks and the three M8 regression promises due at M9."""

import json
import multiprocessing
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from tiltaz import arena
from tiltaz.game import TiltState, fours
from tiltaz.mcts import MCTS, SearchResult, StubEvaluator

ROOT = Path(__file__).resolve().parents[2]


def rollout_records(size, interval, sims, openings, seed, *, blind=False):
    """Use the M8 arena to supply game records, then score them in the tests."""
    return arena.run_match(
        arena.Player("aware_a", arena.RolloutEvaluator(0), sims),
        arena.Player("aware_b", arena.RolloutEvaluator(0), sims, blind=blind),
        (size, size, interval),
        arena.make_openings(size, openings, seed),
        seed,
    )["records"]


def sweep_row(size, interval, sims, openings, seed):
    records = rollout_records(size, interval, sims, openings, seed)
    outcomes = [record["outcome"] for record in records]
    triggers = [
        (record["outcome"], record["tilt_trigger"])
        for record in records if record["decided_by_tilt"]
    ]
    games = 2 * openings
    return {
        "interval": interval,
        "games": games,
        "p1_win": outcomes.count(1) / games,
        "p2_win": outcomes.count(-1) / games,
        "draw": outcomes.count(0) / games,
        "mean_plies": sum(len(record["moves"]) for record in records) / games,
        "decided_by_tilt": len(triggers) / games,
        "tilt_win_trigger": sum(winner == mover for winner, mover in triggers) / games,
        "tilt_win_other": sum(winner == -mover for winner, mover in triggers) / games,
        "tilt_draw": sum(winner == 0 for winner, _ in triggers) / games,
    }


def test_sweep_keeps_interval_order_and_counts_each_tilt_outcome_in_both_job_modes():
    from tiltaz.experiment import sweep

    # Between them these intervals produce a trigger win, non-trigger win, and tilt draw.
    intervals = [5, 3, 2]
    expected = [sweep_row(4, interval, 4, 3, 6) for interval in [0, *intervals]]
    serial = sweep(4, intervals, 4, 3, 6, jobs=1)
    parallel = sweep(4, intervals, 4, 3, 6, jobs=2)
    assert len(serial) == len(expected)
    for row, expected_row in zip(serial, expected):
        assert row == pytest.approx(expected_row)
        assert row["p1_win"] + row["p2_win"] + row["draw"] == pytest.approx(1)
        assert row["tilt_win_trigger"] + row["tilt_win_other"] + row["tilt_draw"] == (
            pytest.approx(row["decided_by_tilt"])
        )
    assert serial[0]["interval"] == 0 and serial[0]["decided_by_tilt"] == 0
    assert parallel == serial


@pytest.mark.parametrize(("size", "interval", "sims", "openings", "seed"), [
    (4, 3, 4, 3, 9),
    (5, 2, 5, 2, 2),
])
def test_aware_vs_blind_scores_each_seat_and_counts_draws_as_half(
    size, interval, sims, openings, seed,
):
    from tiltaz.experiment import aware_vs_blind

    records = rollout_records(size, interval, sims, openings, seed, blind=True)
    points = [
        0.5 if record["outcome"] == 0 else float(record["outcome"] == seat)
        for record, seat in zip(records, [1, -1] * openings)
    ]
    result = aware_vs_blind(size, interval, sims, openings, seed)
    assert result == pytest.approx({
        "interval": interval,
        "games": 2 * openings,
        "aware_score": sum(points) / (2 * openings),
        "aware_as_p1_score": sum(points[::2]) / openings,
        "aware_as_p2_score": sum(points[1::2]) / openings,
    })


def board_rows(lines):
    """Read the project's X/O/dot grid whether rows are printed together or separately."""
    rows = [re.sub(r"\s+", "", line) for line in lines]
    return [row for row in rows if re.fullmatch(r"[.XO]{4}", row)]


@pytest.mark.parametrize("direction", ["cw", "ccw"])
def test_play_cli_reprompts_maps_display_columns_and_prints_drop_and_settle(direction, monkeypatch):
    from tiltaz.experiment import play_cli

    lines = []
    prompts = []
    searched = []
    actions = iter([1, 3, 2])
    human_columns = [1, 3, 2] if direction == "cw" else [4, 2, 3]
    inputs = iter(["oops", *map(str, human_columns), "q"])

    def record_print(*args, sep=" ", end="\n"):
        lines.extend((sep.join(map(str, args)) + end).splitlines())

    def scripted_input(*args):
        prompts.append(len(lines))
        return next(inputs)

    def search(self, state, sims, *args, **kwargs):
        assert sims == 4
        searched.append((tuple(state.moves), len(lines)))
        visits = np.zeros(4)
        visits[next(actions)] = sims
        return SearchResult(visits=visits, q=0.0, priors=visits / sims)

    monkeypatch.setattr(MCTS, "search", search)
    play_cli(4, 3, direction=direction, sims=4, input_fn=scripted_input, print_fn=record_print)

    assert len(prompts) == 5
    assert [moves for moves, _ in searched] == [(0,), (0, 1, 2), (0, 1, 2, 3, 1)]
    first_search, second_search, third_search = [index for _, index in searched]
    human_tilt, ai_tilt = [i for i, line in enumerate(lines) if line.strip() == "TILT!"]
    assert prompts[2] <= human_tilt < second_search <= prompts[3]
    assert prompts[3] <= third_search <= ai_tilt < prompts[4]

    def displayed(text):
        rows = text.split()
        return [row[::-1] for row in rows] if direction == "ccw" else rows

    assert board_rows(lines[:prompts[0]])[-4:] == displayed(".... .... .... ....")
    assert board_rows(lines[first_search:prompts[2]])[-4:] == displayed(".... .... .... XO..")
    assert board_rows(lines[human_tilt + 1:second_search])[:8] == displayed(
        ".... .... .... XOX.  .... X... O... X..."
    )
    assert board_rows(lines[second_search:prompts[3]])[-4:] == displayed(".... X... O... X..O")
    assert board_rows(lines[ai_tilt + 1:prompts[4]])[:8] == displayed(
        ".... X... O... XXOO  X... X... O... OOX."
    )
    assert any(re.findall(r"\d+", line) == ["1", "2", "3", "4"] for line in lines[:prompts[0]])
    assert "Tilt in 3 moves" in "\n".join(lines[:prompts[0]])
    assert "Tilt after this move" in "\n".join(lines[first_search:prompts[2]])


def test_sweep_cli_writes_parseable_json_with_the_requested_intervals(tmp_path):
    out = tmp_path / "sweep.json"
    completed = subprocess.run(
        [sys.executable, "-m", "tiltaz.experiment", "sweep", "--size", "4",
         "--intervals", "4,2", "--sims", "4", "--openings", "2", "--seed", "7",
         "--jobs", "1", "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    rows = json.loads(out.read_text(encoding="utf-8"))
    assert isinstance(rows, list) and len(rows) == 3
    for row, interval in zip(rows, [0, 4, 2]):
        assert row == pytest.approx(sweep_row(4, interval, 4, 2, 7))


class CountingEvaluator:
    """Non-reseedable policy whose favored column changes every evaluation."""

    def __init__(self):
        self.count = 0

    def evaluate(self, states):
        priors = np.zeros((len(states), states[0].cols))
        for row, state in enumerate(states):
            legal = state.legal_actions()
            priors[row, legal[self.count % len(legal)]] = 1
            self.count += 1
        return priors, np.zeros(len(states))


def test_run_match_gives_every_game_fresh_players_in_serial_and_spawn_modes(monkeypatch):
    get_context = multiprocessing.get_context
    contexts = []

    def record_context(method=None):
        contexts.append(method)
        return get_context(method)

    monkeypatch.setattr(multiprocessing, "get_context", record_context)
    rules = (4, 4, 3)
    openings = arena.make_openings(4, 6, 13)
    seed = 11

    def players():
        return arena.Player("a", CountingEvaluator(), 4), arena.Player("b", CountingEvaluator(), 5)

    a, b = players()
    serial = arena.run_match(a, b, rules, openings, seed, jobs=1)
    assert a.evaluator.count == b.evaluator.count == 0
    contexts.clear()
    parallel = arena.run_match(a, b, rules, openings, seed, jobs=2)
    assert contexts and set(contexts) == {"spawn"}
    assert a.evaluator.count == b.evaluator.count == 0
    assert {k: v for k, v in serial.items() if k != "time"} == {
        k: v for k, v in parallel.items() if k != "time"
    }

    assert len(serial["records"]) == 12
    for game, record in enumerate(serial["records"]):
        fresh_a, fresh_b = players()
        p1, p2 = (fresh_b, fresh_a) if game % 2 else (fresh_a, fresh_b)
        select_seed = seed * 1_000_003 + game
        expected = arena.play_match_game(
            p1, p2, rules, openings[game // 2], np.random.default_rng(select_seed),
        )
        assert {key: record[key] for key in expected} == expected


def test_full_board_draw_after_final_tilt_is_not_counted_as_tilt_decided():
    rules = (4, 4, 4)
    moves = [1, 3, 2, 1, 3, 2, 0, 2, 3, 3, 3, 2, 2, 2, 3, 3]
    final = TiltState.from_moves(*rules, moves)
    assert final.ply == 16 and final.last_tilt is not None
    assert not fours(final.board)
    a = arena.Player("a", StubEvaluator(), 4)
    b = arena.Player("b", StubEvaluator(), 4)
    result = arena.run_match(a, b, rules, [moves], seed=0)
    assert result["draws"] == 2 and result["decided_by_tilt"] == 0
    for record in result["records"]:
        assert record["outcome"] == 0
        assert record["decided_by_tilt"] is False
        assert record["tilt_trigger"] == 0
