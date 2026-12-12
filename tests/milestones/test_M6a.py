"""M6a acceptance tests: Python serial MCTS (`tiltaz.mcts`) and the search fixture.

Expected search results come from `reference_search` below, an independent
re-implementation of the serial rules in BRIEF M6a (root expansion is not a
simulation, edge N/W/P with W from the mover's view, PUCT score
`q + c_puct * p * sqrt(total + 1) / (1 + n)` with q = 0 on unvisited edges,
first strict maximum in ascending column order, terminal leaves valued by
`terminal_value()` with no evaluator call, alternating-sign backup).

The file also holds the test promises due by M6a (`test_promise_*`).
"""

import itertools
import json
import math
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from tiltaz.game import TiltState

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
SEARCH_JSON = FIXTURES / "search.json"
FIXTURE_FILES = ("games.json", "settle.json", "encode.json", "search.json")
GLYPH = {".": 0, "X": 1, "O": -1}

# SPEC §2.3 reference starts (rows = cols, tilt_every, board text, the named move).
R_STARTS = {
    "R2": (4, 4, ".... O... OX.. OXXX", 0),
    "R3": (5, 4, "..... ..... O.... O..O. XX.XX", 4),
    "R4": (5, 4, "..... ..... ..... OO.O. XX.XX", 4),
    "R5": (5, 5, "..... ..... XX... OO..O XX.XO", 3),
}


def mcts_api():
    from tiltaz import mcts

    return mcts


def literal(text):
    return [GLYPH[ch] for ch in "".join(text.split())]


def board_state(text, size, tilt_every):
    flat = literal(text)
    assert len(flat) == size * size
    board = np.array(flat, dtype=np.int8).reshape(size, size)
    return TiltState.from_board(size, size, tilt_every, board)


def r_start(name):
    size, interval, text, _ = R_STARTS[name]
    return board_state(text, size, interval)


# --- independent evaluators and reference search -----------------------------------


def stub_eval(state):
    """BRIEF M6a StubEvaluator formula, written out independently."""
    weights = [0.0] * state.cols
    for a in state.legal_actions():
        weights[a] = float(1 + ((a * 7 + state.ply) % 5))
    total = sum(weights)
    priors = [w / total for w in weights]
    value = ((sum((i + 1) * (m + 1) for i, m in enumerate(state.moves)) % 9) - 4) / 4
    return priors, value


def uniform_eval(state):
    legal = state.legal_actions()
    priors = [0.0] * state.cols
    for a in legal:
        priors[a] = 1.0 / len(legal)
    return priors, 0.0


class Node:
    def __init__(self, state):
        self.state = state
        self.actions = None

    def expand(self, priors):
        self.actions = self.state.legal_actions()
        self.P = [float(priors[a]) for a in self.actions]
        self.N = [0.0] * len(self.actions)
        self.W = [0.0] * len(self.actions)
        self.children = [None] * len(self.actions)


def reference_search(state, sims, evaluate, c_puct=1.5, root_priors=None):
    """Serial PUCT search. Returns (visits list[cols], q, evaluator call count)."""
    calls = 1
    root = Node(state)
    priors, _ = evaluate(state)
    root.expand(priors if root_priors is None else root_priors)
    for _ in range(sims):
        node, path = root, []
        while node.actions is not None:
            total = sum(node.N)
            best = choice = None
            for i in range(len(node.actions)):
                n = node.N[i]
                q = node.W[i] / n if n > 0 else 0.0
                score = q + c_puct * node.P[i] * math.sqrt(total + 1) / (1 + n)
                if best is None or score > best:
                    best, choice = score, i
            if node.children[choice] is None:
                node.children[choice] = Node(node.state.play(node.actions[choice]))
            path.append((node, choice))
            node = node.children[choice]
        if node.state.is_terminal():
            value = node.state.terminal_value()
        else:
            priors, value = evaluate(node.state)
            calls += 1
            node.expand(priors)
        for parent, i in reversed(path):
            value = -value
            parent.N[i] += 1
            parent.W[i] += value
    visits = [0.0] * state.cols
    for a, n in zip(root.actions, root.N):
        visits[a] = n
    return visits, sum(root.W) / sum(root.N), calls


def batch_of(single):
    """Wrap a one-state evaluator into the `evaluate(states)` interface."""

    class Batch:
        def __init__(self):
            self.seen = []

        def evaluate(self, states):
            states = list(states)
            self.seen.extend(states)
            out = [single(s) for s in states]
            priors = np.array([p for p, _ in out], dtype=np.float64)
            values = np.array([v for _, v in out], dtype=np.float64)
            return priors, values

    return Batch()


def run_search(evaluator, state, sims, c_puct=1.5, **kwargs):
    mcts = mcts_api()
    result = mcts.MCTS(evaluator, c_puct=c_puct).search(state, sims, **kwargs)
    visits = np.asarray(result.visits)
    assert visits.dtype == np.float64 and visits.shape == (state.cols,)
    return result, visits


# --- search.json -------------------------------------------------------------------


def fixture_state(case):
    rows, cols, interval = case["rows"], case["cols"], case["tilt_every"]
    if case["start_board"] is None:
        state = TiltState(rows, cols, interval)
    else:
        board = np.array(case["start_board"], dtype=np.int8).reshape(rows, cols)
        state = TiltState.from_board(rows, cols, interval, board)
    for column in case["moves"]:
        state = state.play(column)
    return state


def read_search_cases():
    assert SEARCH_JSON.is_file(), f"missing M6a fixture: {SEARCH_JSON}"
    cases = json.loads(SEARCH_JSON.read_bytes())
    assert isinstance(cases, list) and cases
    return cases


def test_search_fixture_covers_required_rules_starts_and_budgets():
    cases = read_search_cases()
    keys = {"name", "rows", "cols", "tilt_every", "start_board", "moves", "sims", "c_puct",
            "visits", "q"}
    assert all(set(case) == keys for case in cases)
    plain_rules = {(c["rows"], c["cols"], c["tilt_every"]) for c in cases if c["start_board"] is None}
    assert {(4, 4, 3), (6, 7, 0), (7, 7, 4)} <= plain_rules
    assert {1, 8, 64} <= {case["sims"] for case in cases}
    for name, (size, interval, text, _) in R_STARTS.items():
        assert any(
            case["start_board"] == literal(text) and case["moves"] == []
            and (case["rows"], case["cols"], case["tilt_every"]) == (size, size, interval)
            for case in cases
        ), f"search.json has no entry searching the {name} start"


def test_search_fixture_matches_reference_search_and_replays_exactly():
    mcts = mcts_api()
    for case in read_search_cases():
        state = fixture_state(case)
        assert not state.is_terminal(), case["name"]
        visits, q, _ = reference_search(state, case["sims"], stub_eval, case["c_puct"])
        assert case["visits"] == visits, case["name"]
        assert abs(case["q"] - q) <= 1e-12, case["name"]
        result = mcts.MCTS(mcts.StubEvaluator(), c_puct=case["c_puct"], leaf_batch=1).search(
            state, case["sims"], add_noise=False)
        assert np.asarray(result.visits).tolist() == case["visits"], case["name"]
        assert abs(result.q - case["q"]) <= 1e-12, case["name"]


# --- evaluators --------------------------------------------------------------------


EVAL_STATES = [
    TiltState(4, 4, 3),
    TiltState.from_moves(6, 7, 0, [0, 0, 0, 0, 0, 0, 3, 6, 6]),  # column 0 full, P2 to move
    TiltState.from_moves(7, 7, 4, [3, 2, 3, 4, 1, 5]),
    r_start("R3"),  # from_board: ply 7, no move history
]


def test_stub_and_uniform_evaluators_follow_the_formulas():
    mcts = mcts_api()
    for evaluator, single in ((mcts.StubEvaluator(), stub_eval),
                              (mcts.UniformEvaluator(), uniform_eval)):
        for state in EVAL_STATES:
            priors, values = evaluator.evaluate([state, state])
            priors, values = np.asarray(priors), np.asarray(values)
            assert priors.dtype == values.dtype == np.float64
            assert priors.shape == (2, state.cols) and values.shape == (2,)
            want_priors, want_value = single(state)
            np.testing.assert_allclose(priors, [want_priors] * 2, rtol=0, atol=1e-15)
            assert values.tolist() == [want_value] * 2
    # Batches mix states of one size freely; each row is its own state's answer.
    a, b = EVAL_STATES[2], TiltState.from_moves(7, 7, 4, [1, 1, 6])
    priors, values = mcts.StubEvaluator().evaluate([a, b])
    np.testing.assert_allclose(priors, [stub_eval(a)[0], stub_eval(b)[0]], rtol=0, atol=1e-15)
    assert np.asarray(values).tolist() == [stub_eval(a)[1], stub_eval(b)[1]]


# --- search against the reference ---------------------------------------------------


REFERENCE_CASES = [
    pytest.param(TiltState(4, 4, 3), 1, 1.5, id="4x4t3-sims1"),
    pytest.param(TiltState.from_moves(6, 7, 0, [0] * 6 + [3]), 64, 1.5, id="6x7-full-column"),
    pytest.param(TiltState.from_moves(7, 7, 4, [3, 3, 2]), 200, 1.5, id="7x7t4-tilt-next"),
    pytest.param(TiltState.from_moves(4, 4, 3, [1, 2]), 300, 0.7, id="4x4t3-cpuct0.7"),
    pytest.param(TiltState.from_moves(5, 5, 2, [2, 2, 1]), 150, 3.0, id="5x5t2-cpuct3"),
    pytest.param(r_start("R5"), 64, 1.5, id="R5-start"),
]


@pytest.mark.parametrize(("state", "sims", "c_puct"), REFERENCE_CASES)
def test_serial_search_matches_independent_reference(state, sims, c_puct):
    mcts = mcts_api()
    result, visits = run_search(mcts.StubEvaluator(), state, sims, c_puct=c_puct)
    want_visits, want_q, _ = reference_search(state, sims, stub_eval, c_puct)
    assert visits.tolist() == want_visits
    assert visits.sum() == sims  # the root expansion is not a simulation
    assert all(visits[c] == 0 for c in range(state.cols) if c not in state.legal_actions())
    assert abs(result.q - want_q) <= 1e-12
    np.testing.assert_allclose(np.asarray(result.priors), stub_eval(state)[0], rtol=0, atol=1e-15)


def test_root_noise_is_seeded_mixes_into_priors_and_steers_the_search():
    mcts = mcts_api()
    state = TiltState.from_moves(6, 7, 0, [0] * 6 + [3, 4])  # column 0 full
    base = np.array(stub_eval(state)[0])

    def noisy(seed, frac=0.25):
        search = mcts.MCTS(mcts.StubEvaluator(), c_puct=1.5, dirichlet_alpha=1.0,
                           dirichlet_frac=frac)
        return search.search(state, 96, add_noise=True, rng=np.random.default_rng(seed))

    first, again, other = noisy(3), noisy(3), noisy(4)
    p = np.asarray(first.priors)
    assert np.asarray(first.visits).tolist() == np.asarray(again.visits).tolist()
    assert p.tolist() == np.asarray(again.priors).tolist()
    assert not np.allclose(p, np.asarray(other.priors))
    assert p[0] == 0 and abs(p.sum() - 1) < 1e-12
    eta = (p - 0.75 * base) / 0.25  # the Dirichlet draw: a distribution over legal columns
    assert eta[0] == pytest.approx(0, abs=1e-12) and eta.min() >= -1e-12
    assert eta.sum() == pytest.approx(1, abs=1e-12) and not np.allclose(eta, base)
    # The search used the noised priors.
    want, want_q, _ = reference_search(state, 96, stub_eval, 1.5, root_priors=p)
    assert np.asarray(first.visits).tolist() == want
    assert abs(first.q - want_q) <= 1e-12
    # Weight 0 leaves the priors alone.
    np.testing.assert_allclose(np.asarray(noisy(3, frac=0.0).priors), base, rtol=0, atol=1e-15)


def test_root_noise_follows_dirichlet_alpha_and_frac_statistically():
    """The noise is Dirichlet(alpha) over legal columns, mixed in with weight frac.
    Checked by its statistics only, so any valid way of drawing it from `rng` passes."""
    mcts = mcts_api()
    state = TiltState.from_moves(6, 7, 0, [0] * 6 + [3, 4])  # column 0 full
    base = np.array(stub_eval(state)[0])
    legal = state.legal_actions()
    n_legal = len(legal)
    assert n_legal == 6

    def etas(alpha, frac):
        search = mcts.MCTS(mcts.StubEvaluator(), c_puct=1.5, dirichlet_alpha=alpha,
                           dirichlet_frac=frac)
        out = []
        for seed in range(200):
            result = search.search(state, 1, add_noise=True, rng=np.random.default_rng(seed))
            p = np.asarray(result.priors)
            assert p[0] == 0 and abs(p.sum() - 1) < 1e-12
            eta = (p - (1 - frac) * base) / frac
            assert eta[0] == pytest.approx(0, abs=1e-9) and eta.min() >= -1e-9
            assert eta.sum() == pytest.approx(1, abs=1e-9)
            out.append(eta[legal])
        return np.array(out)

    sparse = etas(0.03, 0.25)  # tiny alpha: nearly all mass on one column
    assert sparse.max(axis=1).mean() > 0.8, sparse.max(axis=1).mean()
    flat = etas(100.0, 0.25)  # huge alpha: close to uniform
    assert np.all(np.abs(flat - 1 / n_legal) <= 0.1), np.abs(flat - 1 / n_legal).max()
    # Dirichlet(100) over 6 columns: each entry has mean 1/6 and sd ~0.015, so the mean
    # over 200 draws sits within ~0.001 of 1/6.
    assert np.all(np.abs(flat.mean(axis=0) - 1 / n_legal) <= 0.02)
    # A non-default weight is really applied. If frac 0.5 were ignored (left at 0.25),
    # eta recovered with 0.5 would be 0.5*base + 0.5*noise. base here is
    # [1, 3, 5, 2, 4, 1] / 16 over columns 1..6, so column 3's mean would be off by ~0.073.
    half = etas(100.0, 0.5)
    assert np.all(np.abs(half - 1 / n_legal) <= 0.1), np.abs(half - 1 / n_legal).max()
    assert np.all(np.abs(half.mean(axis=0) - 1 / n_legal) <= 0.02), half.mean(axis=0).tolist()


def test_terminal_root_is_rejected():
    mcts = mcts_api()
    over = r_start("R2").play(0)
    assert over.is_terminal()
    with pytest.raises(ValueError):
        mcts.MCTS(mcts.StubEvaluator()).search(over, 8)


# --- exact terminal signs -----------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected_q"),
    [
        pytest.param("R2", 1.0, id="R2-drop-win"),
        pytest.param("R3", -1.0, id="R3-tilt-gives-opponent-four"),
        pytest.param("R5", 1.0, id="R5-tilt-gives-mover-four"),
        pytest.param("R4", 0.0, id="R4-double-four-draw"),
    ],
)
def test_exact_terminal_signs_after_one_simulation(name, expected_q):
    column = R_STARTS[name][3]
    state = r_start(name)

    def one_hot(s):
        priors = [0.0] * s.cols
        priors[column] = 1.0
        return priors, 0.5  # a non-zero value: it must never be used for the leaf

    evaluator = batch_of(one_hot)
    result, visits = run_search(evaluator, state, 1)
    expected_visits = [0.0] * state.cols
    expected_visits[column] = 1.0
    assert visits.tolist() == expected_visits
    assert result.q == expected_q
    assert len(evaluator.seen) == 1  # the root only: the terminal leaf needs no call
    assert evaluator.seen[0].key() == state.key()


# --- terminal leaves never reach the evaluator --------------------------------------


@pytest.mark.parametrize("name", ["R2", "R3", "R4", "R5"])
def test_terminal_leaves_never_reach_the_evaluator(name):
    state = r_start(name)
    column = R_STARTS[name][3]
    evaluator = batch_of(stub_eval)
    result, visits = run_search(evaluator, state, 64)
    assert not any(s.is_terminal() for s in evaluator.seen)
    want_visits, want_q, want_calls = reference_search(state, 64, stub_eval)
    assert visits.tolist() == want_visits
    assert abs(result.q - want_q) <= 1e-12
    assert len(evaluator.seen) == want_calls  # one per expanded non-terminal node
    assert visits[column] >= 1  # the terminal child was reached


# --- value sign on literal positions ------------------------------------------------

# Every position is a forced short line (BRIEF M6a): each expected_best column wins at
# once (drop or the tilt it triggers) or is the only block of the opponent's immediate
# win; every other column loses within 2 plies. `short_line` re-checks this below.
# (text top row first, tilt_every, expected_best, losing, why)
POSITIONS = [
    # --- tilt every 3 ---
    ("O X . .  O X . .  X X . O  X O O X", 3, [2], [3],
     "O to move, ply 12 tilts. Col 2: after the tilt row 2 reads O O O O. "
     "Col 3: the tilt lines X up on the main diagonal, O loses on this ply."),
    ("O . . .  O X . .  X O X X  O X X O", 3, [1], [2, 3],
     "O to move, ply 12 tilts. Col 1: the tilt puts four O on the main diagonal. "
     "Cols 2, 3: no four after the tilt, then X wins next ply with column 3."),
    (".... .... XXX. OOO.", 3, [3], [0, 1, 2],
     "X to move (ply 6, no tilt until ply 9). O threatens (3,3); only col 3 blocks; "
     "anything else and O drops col 3 for a bottom-row four."),
    (".... O... O... OXXX", 3, [0], [1, 2, 3],
     "X to move (ply 6). O threatens a vertical four in col 0; X's bottom row is capped "
     "by that O, so X has no win. Only col 0 blocks; else O plays col 0 at once."),
    ("O... XO.. OOX. XXX.", 3, [3], [1, 2],
     "O to move (ply 9, no tilt until ply 12). X threatens (3,3) with X X X on the bottom "
     "row; col 3 blocks; cols 1, 2 let X drop col 3 for four."),
    # --- tilt off ---
    (".... X.OX XOOX OOXX", 0, [3], [0, 1, 2],
     "O to move. Col 3 lands at (0,3) and completes O's anti-diagonal (it also blocks X). "
     "Any other column: X drops col 3 for a vertical four."),
    (".... OX.. OXX. OOXX", 0, [0], [1, 2, 3],
     "O to move. Col 0 completes O's vertical four. Any other column: X plays (0,0) and "
     "completes the diagonal (0,0)-(3,3)."),
    (".... ..O. XOO. XXOX", 0, [2], [0, 1, 3],
     "X to move. O threatens a vertical four at (0,2); X has no win; col 2 is the only "
     "block, everything else loses next ply."),
    (".... OXX. OOO. XXXO", 0, [3], [0, 1, 2],
     "X to move. O threatens (2,3) (col 3's next drop lands there); X has no win; col 3 "
     "is the only block."),
    ("..X. .XXO OXOO XXOO", 0, [1, 3], [0],
     "X to move. Col 1 makes a vertical four, col 3 completes the anti-diagonal; col 0 "
     "lets O drop col 3 for a vertical four (col 2 is full)."),
]


def short_line(state):
    """Per column: 'win' (mover wins this ply), 'lose' (opponent four on this ply's tilt,
    or an immediate opponent win next ply) or 'safe'."""
    mover = state.to_move
    kinds = {}
    for column in state.legal_actions():
        child = state.play(column)
        if child.is_terminal():
            kinds[column] = {mover: "win", -mover: "lose", 0: "draw"}[child.outcome]
        elif any(child.play(reply).outcome == -mover for reply in child.legal_actions()):
            kinds[column] = "lose"
        else:
            kinds[column] = "safe"
    return kinds


@pytest.mark.parametrize(
    ("text", "interval", "best", "losing", "why"), POSITIONS,
    ids=[f"t{p[1]}-{i}" for i, p in enumerate(POSITIONS)],
)
def test_uniform_search_finds_the_forced_move_on_literal_positions(
    text, interval, best, losing, why,
):
    from tiltaz import solver

    mcts = mcts_api()
    state = board_state(text, 4, interval)
    assert sum(1 for p in POSITIONS if p[1] == interval) == 5
    # The line really is forced and short.
    kinds = short_line(state)
    wins = [c for c, k in kinds.items() if k == "win"]
    if wins:
        assert wins == best, why
    else:
        assert [c for c, k in kinds.items() if k == "safe"] == best, why
    assert all(kinds[c] == "lose" for c in kinds if c not in best), why
    assert losing and set(losing) <= set(kinds) - set(best)
    # The exact solver agrees.
    solver.clear_cache()
    values = solver.move_values(state)
    assert solver.best_actions(state) == best, why
    assert all(values[c] == -1 for c in losing) and values[best[0]] >= 0, why
    # Search finds it.
    result, visits = run_search(mcts.UniformEvaluator(), state, 800)
    top = set(np.flatnonzero(visits == visits.max()).tolist())
    assert top <= set(best), (why, visits.tolist())
    assert mcts.select_action(visits, 0, np.random.default_rng(0)) in best


# --- never a losing drop on a tilt ply ----------------------------------------------

# 5x5, tilt every 4, O to move at ply 15: ply 16 tilts. No column wins for O.
# Col 0 (worked by hand): after the drop and the CW turn, settling leaves the bottom row
# X X X X O -> X four, O loses on this ply. Col 1 likewise hands X a four on the tilt.
# Cols 2, 3, 4 survive the tilt with no four and X has no immediate win afterwards.
TILT_PLY_BOARD = ".....  XX...  OOOX.  OXOX.  OOXXX"
TILT_PLY_LOSING = [0, 1]


def test_tilt_ply_search_never_picks_a_drop_that_loses_on_the_tilt():
    mcts = mcts_api()
    state = board_state(TILT_PLY_BOARD, 5, 4)
    assert state.plies_until_tilt() == 1
    for column in state.legal_actions():
        child = state.play(column)
        if column in TILT_PLY_LOSING:
            assert child.last_tilt is not None and child.outcome == -state.to_move
        else:
            assert not child.is_terminal()
    visits = np.asarray(mcts.MCTS(mcts.UniformEvaluator()).search(state, 400).visits)
    assert visits.sum() == 400
    assert mcts.select_action(visits, 0, np.random.default_rng(0)) not in TILT_PLY_LOSING
    assert all(visits[c] < visits.max() for c in TILT_PLY_LOSING), visits.tolist()


# --- select_action ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("visits", "expected"),
    [([0, 5, 5, 1], 1), ([3, 0, 0], 0), ([0, 0, 7], 2), ([2, 9, 4, 9, 9], 1)],
)
def test_select_action_temperature_zero_is_lowest_index_argmax(visits, expected):
    mcts = mcts_api()
    rng = np.random.default_rng(0)
    assert mcts.select_action(np.array(visits, dtype=np.float64), 0, rng) == expected


@pytest.mark.parametrize(
    ("temperature", "expected"),
    [(1.0, [0.1, 0.0, 0.3, 0.6, 0.0]), (0.5, [100 / 4600, 0.0, 900 / 4600, 3600 / 4600, 0.0])],
)
def test_select_action_samples_in_proportion_to_tempered_visits(temperature, expected):
    mcts = mcts_api()
    visits = np.array([10, 0, 30, 60, 0], dtype=np.float64)
    rng = np.random.default_rng(12345)
    draws = [mcts.select_action(visits, temperature, rng) for _ in range(10_000)]
    counts = np.bincount(draws, minlength=5) / 10_000
    assert counts[1] == counts[4] == 0
    assert np.all(np.abs(counts - np.array(expected)) <= 0.05), counts.tolist()
    # Seeded: the same Generator seed gives the same draws.
    rng2 = np.random.default_rng(12345)
    assert [mcts.select_action(visits, temperature, rng2) for _ in range(50)] == draws[:50]


# --- test promises due by M6a -------------------------------------------------------


def test_promise_make_fixtures_reproduces_all_fixture_bytes_with_pythonpath(tmp_path):
    """Port of M4a's reproduction test, now with search.json; `tiltaz` reaches the
    isolated run only through PYTHONPATH (from R27 / M4a)."""
    from scripts.make_fixtures import make_encode, make_games, make_search, make_settle

    assert all(callable(make) for make in (make_games, make_settle, make_encode, make_search))
    committed = {name: (FIXTURES / name).read_bytes() for name in FIXTURE_FILES}
    package_dir = tmp_path / "pkg"
    shutil.copytree(ROOT / "tiltaz", package_dir / "tiltaz",
                    ignore=shutil.ignore_patterns("__pycache__"))
    env = os.environ.copy()
    env.pop("PYTHONUSERBASE", None)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONPATH"] = str(package_dir)
    script = tmp_path / "repo" / "scripts" / "make_fixtures.py"
    script.parent.mkdir(parents=True)
    shutil.copy2(ROOT / "scripts" / script.name, script)
    output = script.parents[1] / "tests" / "fixtures"
    output.mkdir(parents=True)
    for _ in range(2):
        result = subprocess.run(
            [sys.executable, "scripts/make_fixtures.py"],
            cwd=script.parents[1], env=env, text=True, capture_output=True, timeout=120,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        for name, expected in committed.items():
            generated = (output / name).read_bytes()
            assert generated == expected, name
            formatted = json.dumps(json.loads(generated), sort_keys=True, indent=1).encode()
            assert generated in (formatted, formatted + b"\n"), name
            (output / name).unlink()


def test_promise_make_fixtures_drops_the_pythonuserbase_fallback():
    """M6a impl promise (from R26 / M4a): `_ensure_tiltaz` keeps the plain import and the
    checkout-root fallback, but no longer has the PYTHONUSERBASE branch."""
    source = (ROOT / "scripts" / "make_fixtures.py").read_text()
    assert "def _ensure_tiltaz" in source
    assert "PYTHONUSERBASE" not in source


def test_promise_make_fixtures_adds_no_user_site_path(monkeypatch, tmp_path):
    """Behaviour, not text (from R45, R48 / M6b): with `tiltaz` unimportable,
    `_ensure_tiltaz` puts the checkout root first on sys.path and adds no
    `site.getusersitepackages()` path (the patched sentinel or the real one)."""
    import site
    import types

    from scripts import make_fixtures

    real = site.getusersitepackages()
    sentinel = str(tmp_path / "usersite")
    monkeypatch.setattr(site, "getusersitepackages", lambda: sentinel)
    # User site counts as on (as in a plain interpreter), whatever this run's flags say.
    flags = {name: getattr(sys.flags, name) for name in dir(sys.flags)
             if not name.startswith("_") and not callable(getattr(sys.flags, name))}
    flags["no_user_site"] = 0
    monkeypatch.setattr(sys, "flags", types.SimpleNamespace(**flags))
    monkeypatch.setattr(sys, "path", [p for p in sys.path if p not in (str(ROOT), real)])
    monkeypatch.setitem(sys.modules, "tiltaz", None)  # `import tiltaz` -> ImportError
    try:
        make_fixtures._ensure_tiltaz()
    except ImportError:
        pass
    assert sentinel not in sys.path
    assert real not in sys.path
    assert sys.path[0] == str(ROOT)


def test_promise_fixture_makers_seed_every_rng_with_1234(monkeypatch):
    """(from R28 / M4a)"""
    from scripts import make_fixtures

    seeds = []

    class Recording(random.Random):
        def __init__(self, x=None):
            seeds.append(x)
            super().__init__(x)

    monkeypatch.setattr(make_fixtures.random, "Random", Recording)
    for make in (make_fixtures.make_games, make_fixtures.make_settle, make_fixtures.make_encode):
        before = len(seeds)
        assert make()
        assert len(seeds) > before, make.__name__
    assert seeds and all(seed == 1234 for seed in seeds), seeds


def pons_fake(path, body):
    path.write_text(f"#!{sys.executable}\nimport sys\n" + body)
    path.chmod(0o755)
    return path


def test_promise_pons_wrapper_reports_exit_code_after_a_complete_response(tmp_path):
    """(from R25 / M5a)"""
    from tiltaz.c4solver import PonsSolver

    binary = pons_fake(tmp_path / "pons", """
for line in sys.stdin.read().splitlines():
    print(line, "0 1 -2 3 4 5 6")
sys.stdout.flush()
sys.exit(1)
""")
    with pytest.raises(RuntimeError, match=r"(?i)exit.*\b1\b"):
        PonsSolver(str(binary)).analyze_many([[0, 1], [6, 1]])


# The fake solver's scores: full column -> -1000, else column - 3 (all distinct, so kept).
FAKE_SCORES = """
heights = [0] * 7
for ch in digits:
    heights[int(ch) - 1] += 1
print(digits, " ".join("-1000" if heights[c] == 6 else str(c - 3) for c in range(7)))
"""


def fake_scores(moves):
    heights = [moves.count(c) for c in range(7)]
    return [None if heights[c] == 6 else c - 3 for c in range(7)]


def test_promise_make_c4_heldout_runs_a_caller_relative_solver_in_an_empty_cwd(tmp_path):
    """(from R17 / M5a)"""
    caller = tmp_path / "caller"
    caller.mkdir()
    log = tmp_path / "cwd.log"
    pons_fake(caller / "fakepons", f"""
import os
with open({str(log)!r}, "a") as out:
    out.write(os.getcwd() + "|" + ",".join(sorted(os.listdir("."))) + "\\n")
for line in sys.stdin.read().splitlines():
    digits = line.strip()
""" + "\n".join("    " + row for row in FAKE_SCORES.strip().splitlines()) + "\n")
    commit = "ab" * 20
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT)  # stands in for the documented editable install
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "make_c4_heldout.py"), "--solver", "./fakepons",
         "--commit", commit, "--count", "3", "--seed", "11", "--batch", "2",
         "--out", "heldout.json"],
        cwd=caller, env=env, text=True, capture_output=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    runs = log.read_text().splitlines()
    assert runs
    for run in runs:
        cwd, listing = run.split("|")
        assert listing == "" and Path(cwd).resolve() != caller.resolve(), run
    doc = json.loads((caller / "heldout.json").read_text())
    assert set(doc) == {"rows", "cols", "tilt_every", "source", "select", "gate"}
    assert (doc["rows"], doc["cols"], doc["tilt_every"], doc["source"]) == (
        6, 7, 0, "pons@" + commit)
    assert len(doc["select"]) == 2 and len(doc["gate"]) == 1
    for entry in doc["select"] + doc["gate"]:
        state = TiltState.from_moves(6, 7, 0, entry["moves"])
        assert 8 <= state.ply <= 30 and not state.is_terminal()
        assert entry["scores"] == fake_scores(entry["moves"])


def test_promise_make_c4_heldout_main_writes_through_runio(tmp_path, monkeypatch):
    """(from R19 / M5a)"""
    from scripts import make_c4_heldout as sampler
    from tiltaz import runio

    stream = [[0] * 6 + [1, 2], [1, 5] + [6] * 6, [2, 4] + [6] * 6]

    def fake_candidates(seed):
        assert seed == 11
        for moves in stream:
            yield TiltState.from_moves(6, 7, 0, moves)

    class FakeSolver:
        def __init__(self, binary, cwd=None):
            self.binary = binary

        def analyze_many(self, move_lists):
            return [fake_scores(list(moves)) for moves in move_lists]

    writes = []
    monkeypatch.setattr(sampler, "candidates", fake_candidates)
    monkeypatch.setattr(sampler, "PonsSolver", FakeSolver)
    monkeypatch.setattr(runio, "atomic_write_bytes", lambda path, data: writes.append((path, data)))
    out = tmp_path / "sub" / "heldout.json"
    sampler.main(["--solver", "pons", "--commit", "c" * 40, "--count", "3", "--seed", "11",
                  "--batch", "2", "--out", str(out)])
    positions = [{"moves": moves, "scores": fake_scores(moves)} for moves in stream]
    document = {"rows": 6, "cols": 7, "tilt_every": 0, "source": "pons@" + "c" * 40,
                "select": [positions[0], positions[2]], "gate": [positions[1]]}
    assert len(writes) == 1
    path, data = writes[0]
    assert Path(path) == out
    assert data == (json.dumps(document, sort_keys=True, indent=1) + "\n").encode("utf-8")
    assert not out.exists()


class ScriptedRandom:
    """Stands in for random.Random inside make_c4_heldout: targets 30 (a game that ends
    early and is discarded), then 20 and 25; random() alternates 0.7999 (heuristic) and
    0.8 (uniform); choice() takes the middle element."""

    made = []

    def __init__(self, seed=None):
        ScriptedRandom.made.append(seed)
        self.targets = iter([30, 20, 25])
        self.values = itertools.cycle([0.7999, 0.8])

    def randint(self, a, b):
        assert (a, b) == (8, 30)
        return next(self.targets)

    def random(self):
        return next(self.values)

    def choice(self, seq):
        seq = list(seq)
        return seq[len(seq) // 2]


def test_promise_candidates_move_policy_is_pinned_by_a_scripted_rng(monkeypatch):
    """(from R18 / M5a) Expected games worked out with an independent replay of the policy
    (win, else block, else choice; heuristic iff random() < 0.8). The first game, target 30,
    ends with a four at ply 15 ([3]*6 + [4]*6 + [2, 2, 1]) and is discarded; the same RNG
    continues. HEURISTIC_P = 0.0 or 1.0, a `<=` cutoff, or a fresh RNG per game all change
    the output."""
    from scripts import make_c4_heldout as sampler

    ScriptedRandom.made.clear()
    monkeypatch.setattr(sampler.random, "Random", ScriptedRandom)
    got = [list(state.moves) if isinstance(state, TiltState) else list(state)
           for state in itertools.islice(sampler.candidates(5), 2)]
    head = [3] * 6 + [4] * 6 + [2, 1, 2, 5, 2, 2, 2, 2]
    assert got == [head, head + [5, 5, 5, 5, 5]]
    assert ScriptedRandom.made == [5]
