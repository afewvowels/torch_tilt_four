"""Unit tests for tiltaz.solver (M3): the exact solver for tiny boards.

Independent of the milestone grader: the boards below are hand-built cell by
cell, and the seeded cross-check uses a P1-perspective max/min formulation
written for this file (the grader uses negamax; this file never imports it).
"""

import random

import numpy as np
import pytest

from tiltaz import solver
from tiltaz.game import P1, P2, TiltState

CH = {".": 0, "X": 1, "O": -1}


def B(text):
    """Board literal, top row first, cells separated by spaces -> np.int8."""
    rows = [[CH[t] for t in line.split()] for line in text.strip().splitlines()]
    return np.array(rows, dtype=np.int8)


# --------------------------------------------------------------------------------------
# Independent reference: P1-perspective max/min, no memo, no early cut.
# --------------------------------------------------------------------------------------
def p1_value(state):
    """Outcome from P1's perspective: +1 P1 wins, 0 draw, -1 P2 wins."""
    if state.is_terminal():
        return 0 if state.outcome == 0 else (1 if state.outcome == P1 else -1)
    vals = [p1_value(state.play(c)) for c in state.legal_actions()]
    return max(vals) if state.to_move == P1 else min(vals)


def value_for(state, player):
    pv = p1_value(state)
    return pv if player == P1 else -pv


def expected_move_values(state):
    """Per-column values for the mover, None for full columns, via p1_value."""
    out = [None] * state.cols
    for c in state.legal_actions():
        pv = p1_value(state.play(c))
        # the child's side to move is -mover; negate their value for the mover
        out[c] = -(pv if -state.to_move == P1 else -pv)
    return out


def gen_position(rules, seed, min_pieces):
    """A seeded random non-terminal position with >= min_pieces, or None."""
    rng = random.Random(seed)
    state = TiltState(*rules)
    while not state.is_terminal():
        if state.ply >= min_pieces:
            return state
        state = state.play(rng.choice(state.legal_actions()))
    return None


# --------------------------------------------------------------------------------------
# Hand-built positions.
# --------------------------------------------------------------------------------------
# P2 to move (ply 5). P1 threatens a four in column 3 (X X X on the bottom row);
# every column except 3 loses at once, column 3 blocks.
MUST_BLOCK = """
. . . .
. . . .
O . O .
X X X .
"""

# P1 to move (ply 12) with two immediate winning moves, columns 0 and 3 (vertical
# threes, top row empty in both); columns 1 and 2 lose (P2 wins at once). A tie.
TWO_WINS = """
. . . .
X O O X
X O O X
X O O X
"""

# Columns 0 and 1 full, 2 and 3 not; P1 to move (ply 10, counts 5/5).
TWO_FULL = """
O X . .
X O . .
O X O .
X O X .
"""

# R6 from the BRIEF reference cases (4x4, tilt off), verbatim: only column 3 is
# legal and it is a draw.
R6 = """
X O X .
X O X O
O X O X
O X O X
"""


def test_max_cells_constant():
    assert solver.MAX_CELLS == 20


def test_must_block_every_non_blocking_column_loses():
    state = TiltState.from_board(4, 4, 0, B(MUST_BLOCK))
    values = solver.move_values(state)
    assert values[0] == -1 and values[1] == -1 and values[2] == -1
    assert solver.solve(state) == max(v for v in values if v is not None)
    best = solver.best_actions(state)
    assert best == [3]  # blocking column 3 is the only non-losing move


def test_two_immediate_wins_is_a_tie():
    state = TiltState.from_board(4, 4, 0, B(TWO_WINS))
    values = solver.move_values(state)
    assert values[0] == 1 and values[3] == 1  # immediate vertical fours
    assert values[1] == -1 and values[2] == -1  # P2 wins at once there
    assert solver.solve(state) == 1
    assert solver.best_actions(state) == [0, 3]  # ascending, both tied best


def test_move_values_none_for_full_columns():
    state = TiltState.from_board(4, 4, 0, B(TWO_FULL))
    assert state.legal_actions() == [2, 3]
    values = solver.move_values(state)
    assert len(values) == 4
    assert values[0] is None and values[1] is None
    assert values[2] is not None and values[3] is not None
    assert solver.solve(state) == max(values[2], values[3])
    assert solver.best_actions(state) == [
        c for c, v in enumerate(values) if v == solver.solve(state)
    ]


def test_r6_start_from_brief():
    state = TiltState.from_board(4, 4, 0, B(R6))
    assert state.legal_actions() == [3]
    assert solver.move_values(state) == [None, None, None, 0]
    assert solver.solve(state) == 0
    assert solver.best_actions(state) == [3]


def test_terminal_state_returns_int_terminal_value():
    # P2 fails to block; P1 completes the four -> terminal, P1 won.
    state = TiltState.from_board(4, 4, 0, B(MUST_BLOCK))
    lost = state.play(0)  # P2 does not block
    won = lost.play(3)  # P1's four
    assert won.is_terminal() and won.outcome == P1
    value = solver.solve(won)
    assert type(value) is int
    assert value == -1  # value for the side to move (P2): they lost
    assert solver.move_values(won) == [None, None, None, None]
    assert solver.best_actions(won) == []


def test_size_guard():
    with pytest.raises(ValueError):
        solver.solve(TiltState(5, 5, 0))
    with pytest.raises(ValueError):
        solver.move_values(TiltState(5, 5, 0))
    with pytest.raises(ValueError):
        solver.best_actions(TiltState(5, 5, 0))
    with pytest.raises(ValueError):
        solver.solve(TiltState(4, 6, 0))  # 24 cells > 20
    with pytest.raises(ValueError):
        solver.move_values(TiltState(6, 4, 0))
    with pytest.raises(ValueError):
        solver.best_actions(TiltState(9, 9, 0))
    # 4x5 = 20 cells is allowed: a terminal 4x5 state solves without raising.
    # P1 takes column 0 on plies 1,3,5,7 (P2 fills column 1): P1 vertical four.
    ok = TiltState.from_moves(4, 5, 0, [0, 1, 0, 1, 0, 1, 0])
    assert ok.is_terminal() and ok.outcome == P1
    assert solver.solve(ok) in (-1, 0, 1)


def test_clear_cache_keeps_results():
    state = TiltState.from_board(4, 4, 0, B(TWO_FULL))
    solver.clear_cache()
    first = solver.solve(state)
    second = solver.solve(state)
    solver.clear_cache()
    third = solver.solve(state)
    assert first == second == third
    assert solver.move_values(state) == expected_move_values(state)


def test_solve_does_not_mutate_the_state():
    state = TiltState.from_board(4, 4, 0, B(TWO_FULL))
    before_board = state.board.tobytes()
    before = (state.to_move, state.ply, list(state.moves), state.outcome,
              state.last_tilt)
    solver.clear_cache()
    solver.solve(state)
    solver.move_values(state)
    solver.best_actions(state)
    after = (state.to_move, state.ply, list(state.moves), state.outcome,
             state.last_tilt)
    assert state.board.tobytes() == before_board
    assert after == before


@pytest.mark.parametrize("rules", [(4, 4, 0), (4, 4, 2), (4, 4, 3)])
def test_matches_p1_perspective_minimax(rules):
    """Seeded positions: solve/move_values/best_actions agree with an
    independent P1-perspective max/min (written for this file)."""
    _rows, cols, _tilt = rules
    found = attempts = 0
    while found < 5 and attempts < 500:
        attempts += 1
        state = gen_position(rules, f"unit-m3-{rules}-{attempts}", 11)
        if state is None:
            continue
        found += 1
        where = f"{rules} position #{found}"
        assert solver.solve(state) == value_for(state, state.to_move), where
        assert solver.move_values(state) == expected_move_values(state), where
        best = solver.best_actions(state)
        assert best == sorted(c for c, v in enumerate(expected_move_values(state))
                              if v is not None and v == solver.solve(state)), where
    assert found == 5, f"could only generate {found} valid positions for {rules}"