"""M3 acceptance checks: the exact solver for tiny boards (tiltaz/solver.py).

Ground truth is either a hand-written literal taken verbatim from the SPEC
reference cases (R2, R3, R6, and a hand-built blocking position) or the small
independent minimax below -- plain recursion and memoisation, both built only on
``TiltState.play``/``terminal_value`` and never on ``tiltaz.solver``.

The solver module is imported lazily through the ``slv`` fixture. That keeps the
promise tests at the bottom (which exercise M1 code that already exists) runnable
and passing before M3 is built, while every solver test fails until
``tiltaz/solver.py`` exists -- exactly as the milestone requires.

Expected values were worked out with the independent minimax before this file was
written; see the comments on each test. The slow tests print their values and
timings (visible with ``-s``) so the implementer can copy them into STATUS.md.
"""

import random
import time
from pathlib import Path

import numpy as np
import pytest

from tiltaz.game import P1, P2, TiltState, drop


# --------------------------------------------------------------------------------------
# Independent helpers -- these never call tiltaz.solver.
# --------------------------------------------------------------------------------------
def B(text):
    """Board literal, top row first, cells separated by spaces -> np.int8 (rows, cols)."""
    glyphs = {".": 0, "X": 1, "O": -1}
    rows = [[glyphs[t] for t in line.split()] for line in text.strip().splitlines()]
    return np.array(rows, dtype=np.int8)


def plain_minimax(state):
    """Plain recursive minimax, no memo. Value for the side to move: 1 win, 0 draw, -1 loss.

    Uses TiltState.play for transitions, as the M3 acceptance check requires.
    """
    if state.is_terminal():
        return int(state.terminal_value())
    best = None
    for c in state.legal_actions():
        v = -plain_minimax(state.play(c))
        if best is None or v > best:
            best = v
        if best == 1:
            return 1
    return best


def memo_minimax(state, memo):
    """Memoised minimax; identical values to plain_minimax. Used by the slow tests."""
    if state.is_terminal():
        return int(state.terminal_value())
    key = state.key()
    if key in memo:
        return memo[key]
    best = None
    for c in state.legal_actions():
        v = -memo_minimax(state.play(c), memo)
        if best is None or v > best:
            best = v
        if best == 1:
            break
    memo[key] = best
    return best


def gen_position(rules, seed, min_pieces):
    """A seeded random non-terminal position with >= min_pieces, or None if the game ended first."""
    rng = random.Random(seed)
    state = TiltState(*rules)
    while not state.is_terminal():
        if state.ply >= min_pieces:
            return state
        state = state.play(rng.choice(state.legal_actions()))
    return None


@pytest.fixture
def slv():
    """The M3 solver module. Fails until tiltaz/solver.py is built."""
    from tiltaz import solver
    return solver


# --------------------------------------------------------------------------------------
# SPEC reference-case boards (BRIEF section 2.3), used verbatim.
# --------------------------------------------------------------------------------------
R2_START = """
. . . .
O . . .
O X . .
O X X X
"""

R6_START = """
X O X .
X O X O
O X O X
O X O X
"""

# A hand-built 4x4 position (tilt off) where the side to move (P2, ply 5) must block
# P1's immediate vertical threat in column 0 (X at rows 1,2,3; row 0 empty). Every
# column except 0 loses at once (P1 completes the four next ply); blocking column 0
# forces a draw under perfect play. Independent minimax confirms: {0: 0, 1: -1, 2: -1, 3: -1}.
BLOCKING_START = """
. . . .
X . . .
X . . O
X . . O
"""


# --------------------------------------------------------------------------------------
# M3 acceptance checks.
# --------------------------------------------------------------------------------------
def test_r6_start_move_values(slv):
    # Acceptance: "R6's start: move_values == [None, None, None, 0]."
    # R6 start has only column 3 legal (0,1,2 are full); P2 plays it -> full board, no four -> draw.
    state = TiltState.from_board(4, 4, 0, B(R6_START))
    assert state.legal_actions() == [3]
    assert slv.move_values(state) == [None, None, None, 0]
    assert slv.solve(state) == 0  # the only move is the draw


def test_r2_start_column_zero_has_value_one_and_is_best(slv):
    # Acceptance: "R2's start: column 0 has value 1 and is in best_actions."
    # P2 to move; column 0 is an immediate vertical four for P2 (value 1, the maximum).
    state = TiltState.from_board(4, 4, 4, B(R2_START))
    values = slv.move_values(state)
    assert values[0] == 1
    # Independent minimax gives [1, -1, -1, -1]: column 0 is the only best move.
    assert values == [1, -1, -1, -1]
    best = slv.best_actions(state)
    assert 0 in best
    assert best == [0]


def test_blocking_position_every_non_blocking_column_loses(slv):
    # Acceptance: "A 4x4 position (tilt off) where the side to move must block an
    # immediate vertical threat: every non-blocking column has value -1."
    state = TiltState.from_board(4, 4, 0, B(BLOCKING_START))
    values = slv.move_values(state)
    # Column 0 is the block (draw, value 0); columns 1,2,3 are non-blocking and lose.
    assert values == [0, -1, -1, -1]
    assert slv.best_actions(state) == [0]
    assert slv.solve(state) == 0


@pytest.mark.parametrize("rules", [(4, 4, 0), (4, 4, 2), (4, 4, 3)])
def test_solve_and_move_values_match_plain_minimax(rules, slv):
    # Acceptance: "On 100 seeded random positions each for (4,4,0), (4,4,2), (4,4,3)
    # with at least 9 pieces, solve and move_values agree with the test's own plain
    # recursive minimax (no memo, using TiltState.play for transitions)."
    # best_actions must be exactly the columns attaining the solve value (SPEC:
    # "the ascending columns with the maximum value"), checked here on 300 positions
    # that naturally include tied best moves.
    _rows, cols, _tilt = rules
    found = attempts = 0
    saw_tie = False
    while found < 100 and attempts < 5000:
        attempts += 1
        state = gen_position(rules, f"m3-{rules}-{attempts}", 9)
        if state is None:  # the random game ended before 9 pieces; try the next seed
            continue
        found += 1
        # Independent plain minimax (no memo) is the ground truth.
        column_values = {c: -plain_minimax(state.play(c)) for c in state.legal_actions()}
        expected_solve = max(column_values.values())
        expected_move_values = [column_values.get(c) for c in range(cols)]
        expected_best = sorted(c for c, v in column_values.items() if v == expected_solve)
        if len(expected_best) >= 2:
            saw_tie = True
        where = f"{rules} position #{found}"
        assert slv.solve(state) == expected_solve, where
        assert slv.move_values(state) == expected_move_values, where
        assert slv.best_actions(state) == expected_best, where
    assert found == 100, f"could only generate {found} valid positions for {rules}"
    assert saw_tie, f"{rules}: none of the 100 positions had two or more best columns"


def test_terminal_state_solve_returns_int_terminal_value(slv):
    r2 = TiltState.from_board(4, 4, 4, B(R2_START)).play(0)  # P2's immediate vertical four
    r6 = TiltState.from_board(4, 4, 0, B(R6_START)).play(3)  # full board, no four: draw
    # P2 drops in column 1 on ply 8. The tilt aligns the four X pieces
    # along the bottom row, so P1 wins and is the player to move.
    before_tilt = TiltState.from_moves(4, 4, 4, [0, 2, 1, 3, 2, 1, 2])
    tilt_win = before_tilt.play(1)
    assert tilt_win.last_tilt is not None
    assert tilt_win.outcome == -before_tilt.to_move == P1
    for state, expected in ((r2, -1), (r6, 0), (tilt_win, 1)):
        assert state.is_terminal()
        assert state.terminal_value() == float(expected)
        value = slv.solve(state)
        assert type(value) is int  # int(terminal_value()): not np.int64, not bool
        assert value == expected


def test_5x5_raises_value_error(slv):
    # Acceptance: "ValueError for 5x5." 5*5 = 25 > MAX_CELLS = 20.
    assert slv.MAX_CELLS == 20
    state = TiltState(5, 5, 0)  # empty, non-terminal
    assert not state.is_terminal()
    with pytest.raises(ValueError):
        slv.solve(state)
    with pytest.raises(ValueError):
        slv.move_values(state)
    with pytest.raises(ValueError):
        slv.best_actions(state)


def test_clear_cache_empties_the_cache_and_keeps_results(slv, monkeypatch):
    # Acceptance: "clear_cache() empties the cache, and results are the same after it."
    # The cache dict's name is not fixed by SPEC, so we measure its observable
    # effect instead: with a memo, re-solving an already-cached position makes far
    # fewer TiltState.legal_actions calls than a cold solve; clear_cache() must
    # restore the cold behaviour exactly.
    calls = [0]
    original = TiltState.legal_actions

    def counting_legal_actions(self, *args, **kwargs):
        calls[0] += 1
        return original(self, *args, **kwargs)

    monkeypatch.setattr(TiltState, "legal_actions", counting_legal_actions)

    state = TiltState.from_board(4, 4, 0, B(BLOCKING_START))
    assert not state.is_terminal()  # fixture sanity: there is real search under it

    slv.clear_cache()
    calls[0] = 0
    first = slv.solve(state)
    n0 = calls[0]
    assert n0 > 0  # the cold solve really searched

    calls[0] = 0
    again = slv.solve(state)  # same object: cache hit
    assert calls[0] < n0
    assert again == first

    twin = TiltState.from_board(4, 4, 0, B(BLOCKING_START))  # fresh, equal state
    calls[0] = 0
    twin_value = slv.solve(twin)
    assert calls[0] < n0
    assert twin_value == first

    slv.clear_cache()
    calls[0] = 0
    after = slv.solve(state)
    assert calls[0] == n0  # the cache was emptied: the cold count is back
    assert after == first


@pytest.mark.slow
def test_timing_4x5_six_piece_positions_solve_under_60s(slv):
    # Acceptance: "10 random (4,5,0) positions with 6 pieces each solve in under
    # 60 s per position." The implementer records the printed times in STATUS.md.
    found = attempts = 0
    while found < 10 and attempts < 5000:
        attempts += 1
        state = gen_position((4, 5, 0), f"m3-timing-{attempts}", 6)
        if state is None:
            continue
        found += 1
        slv.clear_cache()  # cold solve per position, as the acceptance check means it
        start = time.monotonic()
        value = slv.solve(state)
        elapsed = time.monotonic() - start
        expected = memo_minimax(state, {})  # independent ground truth; cheap (<2 s measured)
        print(f"M3 timing: (4,5,0) position #{found} ply={state.ply} "
              f"value={value} expected={expected} elapsed={elapsed:.3f}s")
        assert value == expected, f"position #{found}: solver {value} != minimax {expected}"
        assert value in (-1, 0, 1)
        assert elapsed < 60.0, f"position #{found} took {elapsed:.1f}s (budget 60s)"
    assert found == 10


@pytest.mark.slow
def test_solve_empty_4x4_tilt_off(slv):
    # Acceptance (slow): "solve the empty (4,4,0) ... board and record the value
    # in STATUS.md." Ground truth: this file's memoised minimax (a draw, 0).
    state = TiltState(4, 4, 0)
    expected = memo_minimax(state, {})
    slv.clear_cache()
    start = time.monotonic()
    value = slv.solve(state)
    elapsed = time.monotonic() - start
    print(f"M3 slow: empty (4,4,0) value={value} expected={expected} elapsed={elapsed:.3f}s")
    assert value == expected
    assert value in (-1, 0, 1)


@pytest.mark.slow
def test_solve_empty_4x4_tilt_3(slv):
    # Acceptance (slow): "solve the empty ... (4,4,3) boards and record the value
    # in STATUS.md." Ground truth: this file's memoised minimax.
    state = TiltState(4, 4, 3)
    expected = memo_minimax(state, {})
    slv.clear_cache()
    start = time.monotonic()
    value = slv.solve(state)
    elapsed = time.monotonic() - start
    print(f"M3 slow: empty (4,4,3) value={value} expected={expected} elapsed={elapsed:.3f}s")
    assert value == expected
    assert value in (-1, 0, 1)


# --------------------------------------------------------------------------------------
# Test promises due by M3 (from _dev/PROMISES.md). These exercise M1 code that already
# exists and must pass on correct code; they do not touch tiltaz.solver.
# --------------------------------------------------------------------------------------
def test_promise_drop_into_floating_column_returns_lowest_row():
    # PROMISES (R8 / M1): "drop on a 4x4 board whose target column is [., ., X, .]
    # (top to bottom): dropping O returns row 3, X stays at row 2, input unchanged."
    board = B("""
    . . . .
    . . . .
    . . X .
    . . . .
    """)
    original = board.copy()
    new_board, row = drop(board, 2, P2)
    assert row == 3                 # the lowest empty cell of column 2 is row 3
    assert new_board[3, 2] == P2    # O landed there
    assert new_board[2, 2] == P1    # the X above stays put
    assert np.array_equal(board, original)  # drop is pure


def test_promise_copy_of_r3_terminal_state_is_independent():
    # PROMISES (R9 / M1): "copy() of the R3 terminal state keeps outcome P1,
    # terminal_value() == 1.0, legal_actions() == []; mutating the copy's last_tilt
    # list leaves the original's unchanged."
    terminal = TiltState.from_board(5, 5, 4, B("""
    . . . . .
    . . . . .
    O . . . .
    O . . O .
    X X . X X
    """)).play(4)
    assert terminal.outcome == P1
    assert terminal.terminal_value() == 1.0
    assert terminal.legal_actions() == []
    assert terminal.last_tilt is not None

    copy = terminal.copy()
    assert copy.outcome == P1
    assert copy.terminal_value() == 1.0
    assert copy.legal_actions() == []
    assert copy.last_tilt == terminal.last_tilt  # equal before any mutation

    n = len(terminal.last_tilt)
    copy.last_tilt.append((9, 9, 9, 9))          # mutate the copy's list in place
    assert len(terminal.last_tilt) == n          # the original is untouched
    assert len(copy.last_tilt) == n + 1


def test_promise_as_lists_does_not_coerce_cell_values():
    # PROMISES (M1 test review nit, due by M3): test_M1.py's as_lists helper used
    # to wrap every cell in int(), which would silently pass a fractional board
    # cell as its floor. The committed fix uses np.asarray(board).tolist(); this
    # guard loads that helper from the M1 test file and pins the fix: fractional
    # cells must survive exactly, int8 cells must round-trip.
    import importlib.util

    m1_path = Path(__file__).resolve().parent / "test_M1.py"
    spec = importlib.util.spec_from_file_location("m1_milestone_tests", m1_path)
    assert spec is not None, f"cannot load {m1_path}"
    loader = spec.loader
    assert loader is not None, f"cannot load {m1_path}"
    m1 = importlib.util.module_from_spec(spec)
    loader.exec_module(m1)

    fractional = [[0.0, 0.5], [-0.5, 0.0]]
    assert m1.as_lists(fractional) == [[0.0, 0.5], [-0.5, 0.0]]
    board = np.array([[1, 0], [0, -1]], dtype=np.int8)
    assert m1.as_lists(board) == [[1, 0], [0, -1]]
