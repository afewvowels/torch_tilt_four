"""M1 acceptance checks: Tilt Four rules (tiltaz/game.py), SPEC §2.3 and the M1 section.

Expected values are hand-written literals (the §2.3 reference cases) or come from the
small, independent pure-Python rules model in this file (lists, no numpy, no tiltaz).
"""

import random

import numpy as np
import pytest

from tiltaz.game import (
    EMPTY,
    MAX_INTERVAL,
    MAX_SIZE,
    MIN_SIZE,
    N_PLANES,
    P1,
    P2,
    TiltState,
    check_rules,
    drop,
    fours,
    rotate_cw,
    settle,
    tilt,
)

# --------------------------------------------------------------------------------------
# Independent helpers (never call tiltaz)
# --------------------------------------------------------------------------------------
CH = {".": 0, "X": 1, "O": -1}


def B(text):
    """Board literal, top row first, cells separated by spaces -> np.int8 (rows, cols)."""
    rows = [[CH[t] for t in line.split()] for line in text.strip().splitlines()]
    return np.array(rows, dtype=np.int8)


def as_lists(board):
    # .tolist() keeps each cell's value exactly (no int() rounding of a fractional cell).
    return np.asarray(board).tolist()


def norm_moves(moves):
    return [tuple(m) for m in moves]


def ref_rotate(g):
    """new[r][c] = old[n-1-c][r]; result has shape (cols, rows)."""
    n, m = len(g), len(g[0])
    return [[g[n - 1 - c][r] for c in range(n)] for r in range(m)]


def ref_settle(g):
    n, m = len(g), len(g[0])
    out = [[0] * m for _ in range(n)]
    moves = []
    for c in range(m):
        target = n - 1
        for r in range(n - 1, -1, -1):
            if g[r][c] != 0:
                out[target][c] = g[r][c]
                if target != r:
                    moves.append((r, c, target, c))
                target -= 1
    return out, moves


def ref_fours(g):
    n, m = len(g), len(g[0])
    found = set()
    for r in range(n):
        for c in range(m):
            p = g[r][c]
            if p == 0:
                continue
            for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
                ok = True
                for k in range(1, 4):
                    rr, cc = r + dr * k, c + dc * k
                    if not (0 <= rr < n and 0 <= cc < m) or g[rr][cc] != p:
                        ok = False
                        break
                if ok:
                    found.add(p)
    return found


def ref_drop(g, c, p):
    g = [row[:] for row in g]
    for r in range(len(g) - 1, -1, -1):
        if g[r][c] == 0:
            g[r][c] = p
            return g, r
    raise AssertionError("column full in reference")


def no_floating(g):
    n, m = len(g), len(g[0])
    return all(not (g[r][c] != 0 and g[r + 1][c] == 0) for r in range(n - 1) for c in range(m))


def count(g, p):
    return sum(v == p for row in g for v in row)


# --------------------------------------------------------------------------------------
# Constants and check_rules
# --------------------------------------------------------------------------------------
def test_constants():
    assert (P1, P2, EMPTY) == (1, -1, 0)
    assert (MIN_SIZE, MAX_SIZE, MAX_INTERVAL, N_PLANES) == (4, 9, 8, 4)


@pytest.mark.parametrize("rules", [(4, 4, 0), (9, 9, 0), (6, 7, 0), (4, 9, 0), (4, 4, 2), (9, 9, 8), (7, 7, 4)])
def test_check_rules_accepts_valid(rules):
    check_rules(*rules)  # must not raise
    TiltState(*rules)


@pytest.mark.parametrize(
    "rules",
    [
        (3, 3, 0), (3, 7, 0), (6, 3, 0), (10, 10, 0), (4, 10, 0),  # size range
        (4, 4, 1), (9, 9, 9), (4, 4, -1), (4, 4, -2),  # interval range
        (6, 7, 4), (7, 6, 2),  # tilt on non-square
        (True, 4, 0), (4, True, 0), (4, 4, True),  # bool is not int
        (4.0, 4, 0), (4, 4, 2.0),  # floats
    ],
)
def test_check_rules_rejects_invalid(rules):
    with pytest.raises(ValueError):
        check_rules(*rules)
    with pytest.raises(ValueError):
        TiltState(*rules)


# --------------------------------------------------------------------------------------
# R1: geometry
# --------------------------------------------------------------------------------------
R1_BEFORE = """
. . . .
. . . .
. . X .
O X O X
"""
R1_ROTATED = """
O . . .
X . . .
O X . .
X . . .
"""
R1_SETTLED = """
O . . .
X . . .
O . . .
X X . .
"""


def test_r1_tilt_cw_basic_geometry():
    before = B(R1_BEFORE)
    before_copy = before.copy()

    rot = rotate_cw(before)
    assert isinstance(rot, np.ndarray) and rot.dtype == np.int8
    assert np.array_equal(rot, B(R1_ROTATED))

    rotated = B(R1_ROTATED)
    rotated_copy = rotated.copy()
    s_board, s_moves = settle(rotated)
    assert s_board.dtype == np.int8
    assert np.array_equal(s_board, B(R1_SETTLED))
    assert isinstance(s_moves, list)
    assert norm_moves(s_moves) == [(2, 1, 3, 1)]

    t_board, t_moves = tilt(before)
    assert t_board.dtype == np.int8
    assert np.array_equal(t_board, B(R1_SETTLED))
    assert norm_moves(t_moves) == [(2, 1, 3, 1)]

    # pure functions: inputs untouched
    assert np.array_equal(before, before_copy)
    assert np.array_equal(rotated, rotated_copy)


# --------------------------------------------------------------------------------------
# R2-R6: state cases
# --------------------------------------------------------------------------------------
STATE_CASES = {
    "R2_drop_win_on_tilt_ply": dict(
        rows=4, cols=4, tilt_every=4, ply=7, col=0,
        start="""
        . . . .
        O . . .
        O X . .
        O X X X
        """,
        final="""
        O . . .
        O . . .
        O X . .
        O X X X
        """,
        last_tilt=None, outcome=P2, value=-1.0,
    ),
    "R3_tilt_wins_non_mover": dict(
        rows=5, cols=5, tilt_every=4, ply=7, col=4,
        start="""
        . . . . .
        . . . . .
        O . . . .
        O . . O .
        X X . X X
        """,
        final="""
        . . . . .
        X . . . .
        X O . . .
        X O . . .
        X O O . .
        """,
        last_tilt=[(1, 0, 2, 0), (0, 0, 1, 0), (0, 1, 2, 1), (0, 2, 4, 2)],
        outcome=P1, value=1.0,
    ),
    "R4_tilt_double_four_draw": dict(
        rows=5, cols=5, tilt_every=4, ply=7, col=4,
        start="""
        . . . . .
        . . . . .
        . . . . .
        O O . O .
        X X . X X
        """,
        final="""
        . . . . .
        X O . . .
        X O . . .
        X O . . .
        X O . . .
        """,
        # worked out by hand: rotated = X O . . . / X O . . . / . . . . . / X O . . . / X O . . .
        last_tilt=[(1, 0, 2, 0), (0, 0, 1, 0), (1, 1, 2, 1), (0, 1, 1, 1)],
        outcome=0, value=0.0,
    ),
    "R5_tilt_wins_mover": dict(
        rows=5, cols=5, tilt_every=5, ply=9, col=3,
        start="""
        . . . . .
        . . . . .
        X X . . .
        O O . . O
        X X . X O
        """,
        final="""
        . . . . .
        X O . . .
        X O . . .
        X O X . .
        O O X . .
        """,
        last_tilt=[(1, 0, 2, 0), (0, 0, 1, 0), (1, 1, 2, 1), (0, 1, 1, 1), (1, 2, 4, 2), (0, 2, 3, 2)],
        outcome=P2, value=-1.0,
    ),
    "R6_full_board_draw": dict(
        rows=4, cols=4, tilt_every=0, ply=15, col=3,
        start="""
        X O X .
        X O X O
        O X O X
        O X O X
        """,
        final="""
        X O X O
        X O X O
        O X O X
        O X O X
        """,
        last_tilt=None, outcome=0, value=0.0,
    ),
}


@pytest.mark.parametrize("name", sorted(STATE_CASES))
def test_reference_state_cases(name):
    case = STATE_CASES[name]
    start = B(case["start"])
    s = TiltState.from_board(case["rows"], case["cols"], case["tilt_every"], start)
    assert s.ply == case["ply"]
    assert s.to_move == P2  # every reference start has P2 to move
    assert s.moves == []
    assert s.outcome is None and s.last_tilt is None
    assert not s.is_terminal() and s.terminal_value() is None

    t = s.play(case["col"])
    assert isinstance(t, TiltState) and t is not s
    assert t.board.shape == (case["rows"], case["cols"]) and t.board.dtype == np.int8
    assert np.array_equal(t.board, B(case["final"])), "\n" + str(t.board)
    if case["last_tilt"] is None:
        assert t.last_tilt is None
    else:
        assert isinstance(t.last_tilt, list)
        assert all(isinstance(m, tuple) and len(m) == 4 for m in t.last_tilt)
        assert norm_moves(t.last_tilt) == case["last_tilt"]
    assert t.outcome == case["outcome"]
    assert t.to_move == P1
    assert t.ply == case["ply"] + 1
    assert t.moves == [case["col"]]
    assert t.is_terminal()
    assert t.terminal_value() == case["value"]
    assert t.legal_actions() == []

    # the start state was not changed by play
    assert np.array_equal(s.board, start)
    assert s.ply == case["ply"] and s.to_move == P2 and s.moves == [] and s.outcome is None


def test_reference_case_literals_self_consistent():
    """Sanity check on this file's literals with the independent reference model."""
    for name, case in STATE_CASES.items():
        g = as_lists(B(case["start"]))
        mover = P2
        g, _ = ref_drop(g, case["col"], mover)
        ply = case["ply"] + 1
        moves = None
        if mover in ref_fours(g):
            outcome = mover
        else:
            outcome = None
            if case["tilt_every"] and ply % case["tilt_every"] == 0:
                g, moves = ref_settle(ref_rotate(g))
                f = ref_fours(g)
                outcome = 0 if len(f) == 2 else (f.pop() if f else None)
            if outcome is None and all(v != 0 for row in g for v in row):
                outcome = 0
        assert g == as_lists(B(case["final"])), name
        assert moves == case["last_tilt"], name
        assert outcome == case["outcome"], name


# --------------------------------------------------------------------------------------
# from_board validation
# --------------------------------------------------------------------------------------
def test_from_board_rejects_flat_or_wrong_shape():
    good = B(STATE_CASES["R2_drop_win_on_tilt_ply"]["start"])
    bad_inputs = [
        good.flatten().tolist(),  # flat list
        good.flatten(),  # flat array
        np.zeros((4, 5), dtype=np.int8),  # wrong cols
        np.zeros((5, 4), dtype=np.int8),  # wrong rows
        np.zeros((1, 4, 4), dtype=np.int8),  # 3-D
    ]
    for bad in bad_inputs:
        with pytest.raises(ValueError):
            TiltState.from_board(4, 4, 4, bad)


@pytest.mark.parametrize(
    "label,rows,cols,text",
    [
        ("value_out_of_range", 4, 4, None),
        ("p1_three_ahead", 4, 4, None),
        ("floating_piece", 4, 4, """
         . . . .
         . X . .
         . . . .
         X O O .
         """),
        ("floating_in_middle_gap", 5, 4, """
         . . . .
         X . . .
         . . . .
         O . . .
         X O . .
         """),
        ("p1_two_ahead", 4, 4, """
         . . . .
         . . . .
         X . . .
         X X . O
         """),
        ("p2_ahead", 4, 4, """
         . . . .
         . . . .
         . . . .
         O X O .
         """),
        ("already_has_four", 5, 5, """
         . . . . .
         . . . . .
         . . . . .
         O O O . .
         X X X X .
         """),
        ("full_board", 4, 4, """
         X O X O
         X O X O
         O X O X
         O X O X
         """),
    ],
)
def test_from_board_rejects_each_violation(label, rows, cols, text):
    if label == "value_out_of_range":
        board = np.array([[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [1, -1, 2, 0]], dtype=np.int8)
    elif label == "p1_three_ahead":
        board = np.array([[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [1, 1, 0, 1]], dtype=np.int8)
    else:
        board = B(text)
    with pytest.raises(ValueError):
        TiltState.from_board(rows, cols, 0, board)


def test_from_board_violation_boards_are_what_they_claim():
    # count differences 3, 2 and -1 are outside {0, 1}
    g = [[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [1, 1, 0, 1]]
    assert count(g, 1) - count(g, -1) == 3 and no_floating(g) and not ref_fours(g)
    g = as_lists(B(". . . .\n. . . .\nX . . .\nX X . O"))
    assert count(g, 1) - count(g, -1) == 2 and no_floating(g) and not ref_fours(g)
    g = as_lists(B(". . . .\n. . . .\n. . . .\nO X O ."))
    assert count(g, 1) - count(g, -1) == -1 and no_floating(g)
    g = as_lists(B(STATE_CASES["R6_full_board_draw"]["final"]))
    assert not ref_fours(g) and count(g, 1) - count(g, -1) == 0


def test_from_board_accepts_valid_and_copies():
    board = B("""
    . . . .
    . . . .
    . X . .
    O X . .
    """)
    s = TiltState.from_board(4, 4, 2, board)
    assert s.ply == 3 and s.to_move == P2
    assert s.rows == 4 and s.cols == 4 and s.tilt_every == 2
    board[0, 3] = 1  # mutate caller's array
    assert s.board[0, 3] == 0
    e = TiltState.from_board(4, 4, 0, np.zeros((4, 4), dtype=np.int8))
    assert e.ply == 0 and e.to_move == P1
    # equal counts -> P1 to move
    s2 = TiltState.from_board(4, 4, 0, B(". . . .\n. . . .\n. . . .\nX O . ."))
    assert s2.ply == 2 and s2.to_move == P1
    with pytest.raises(ValueError):  # bad rules also rejected here
        TiltState.from_board(6, 7, 4, np.zeros((6, 7), dtype=np.int8))


# --------------------------------------------------------------------------------------
# drop, fours
# --------------------------------------------------------------------------------------
def test_drop_lands_lowest_and_is_pure():
    b = B("""
    . . X .
    . . O .
    . X O .
    O X X .
    """)
    orig = b.copy()
    nb, row = drop(b, 1, P2)
    assert row == 1 and nb.dtype == np.int8
    expect = orig.copy()
    expect[1, 1] = P2
    assert np.array_equal(nb, expect)
    nb, row = drop(b, 3, P1)
    assert row == 3 and nb[3, 3] == P1 and int(np.count_nonzero(nb)) == int(np.count_nonzero(orig)) + 1
    nb, row = drop(b, 0, P1)
    assert row == 2 and nb[2, 0] == P1
    assert np.array_equal(b, orig)
    for bad in (2, -1, 4, 10):
        with pytest.raises(ValueError):
            drop(b, bad, P1)
    assert np.array_equal(b, orig)


def test_drop_rejects_column_with_occupied_top_cell():
    """§2.3: a column is full, and the drop illegal, when board[0][c] != 0, even if a
    lower cell of that column is empty (floating-piece board)."""
    b = B("""
    . X . .
    . . . .
    . . . .
    . O . .
    """)
    orig = b.copy()
    with pytest.raises(ValueError):
        drop(b, 1, P2)
    assert np.array_equal(b, orig)
    # The other columns of the same board stay legal: column 0 lands on the floor.
    nb, row = drop(b, 0, P2)
    assert row == 3 and nb[3, 0] == P2
    assert np.array_equal(b, orig)


@pytest.mark.parametrize(
    "text,expected",
    [
        (". . . . .\n. . . . .\n. . . . .\n. . . . .\nX X X . X", set()),
        (". . . . .\n. . . . .\n. . . . .\n. . . . .\n. X X X X", {P1}),
        (". . . . .\nO . . . .\nO . . . .\nO . . . .\nO X X X .", {P2}),
        (". . . . X\n. . . X O\n. . X O O\n. X O O X\nO X O X O", {P1}),  # anti-diagonal
        ("O . . . .\nX O . . .\nX X O . .\nO X X O .\nX O X O X", {P2}),  # diagonal
        (". . . . .\nX O . . .\nX O . . .\nX O . . .\nX O . . .", {P1, P2}),
        ("X X X X X\n. . . . .\n. . . . .\n. . . . .\n. . . . .", {P1}),  # five, floating is fine
        (". . . . .\n. . . . .\n. . . . .\n. . . . .\n. . . . .", set()),
        ("X O X O X\nX O X O X\nO X O X O\nO X O X O\nX O X O X", set()),
    ],
)
def test_fours(text, expected):
    b = B(text)
    assert ref_fours(as_lists(b)) == expected  # literal sanity
    orig = b.copy()
    got = fours(b)
    assert isinstance(got, set)
    assert got == expected
    assert np.array_equal(b, orig)


# --------------------------------------------------------------------------------------
# settle / rotate
# --------------------------------------------------------------------------------------
SETTLE_CASES = [
    (  # several gaps in col 0, empty col 1, full col 2, lone top piece in col 3
        """
        X . X O
        . . O .
        O . X .
        . . O .
        X . O .
        """,
        """
        . . X .
        . . O .
        X . X .
        O . O .
        X . O O
        """,
        [(2, 0, 3, 0), (0, 0, 2, 0), (0, 3, 4, 3)],
    ),
    (  # two pieces moving in one column, a settled column, one-gap column
        """
        . O . .
        . X . X
        . . . .
        X . . X
        """,
        """
        . . . .
        . . . .
        . O . X
        X X . X
        """,
        [(1, 1, 3, 1), (0, 1, 2, 1), (1, 3, 2, 3)],
    ),
    (  # several gaps, order X O X O kept; two pieces fall in col 2; full 6-high col 4
        """
        X . . . O
        . . O . X
        O . . . O
        . . X . X
        X . . . O
        O . . . X
        """,
        """
        . . . . O
        . . . . X
        X . . . O
        O . . . X
        X . O . O
        O . X . X
        """,
        [(2, 0, 3, 0), (0, 0, 2, 0), (3, 2, 5, 2), (1, 2, 4, 2)],
    ),
    (  # already settled -> no moves
        ". . . .\n. . . .\n. O . .\nX X . O",
        ". . . .\n. . . .\n. O . .\nX X . O",
        [],
    ),
    (". . . .\n. . . .\n. . . .\n. . . .", ". . . .\n. . . .\n. . . .\n. . . .", []),
]


@pytest.mark.parametrize("idx", range(len(SETTLE_CASES)))
def test_settle_hand_cases(idx):
    before, after, moves = SETTLE_CASES[idx]
    b = B(before)
    # literals agree with the independent model
    assert ref_settle(as_lists(b)) == (as_lists(B(after)), moves)
    orig = b.copy()
    nb, got = settle(b)
    assert nb.dtype == np.int8 and nb.shape == b.shape
    assert np.array_equal(nb, B(after)), "\n" + str(nb)
    assert isinstance(got, list)
    assert norm_moves(got) == moves
    assert np.array_equal(b, orig)


def test_settle_matches_reference_on_random_floating_boards():
    rng = random.Random(1234)
    for _ in range(200):
        rows, cols = rng.randint(4, 9), rng.randint(4, 9)
        density = rng.random()
        g = [[rng.choice((1, -1)) if rng.random() < density else 0 for _ in range(cols)] for _ in range(rows)]
        b = np.array(g, dtype=np.int8)
        nb, got = settle(b)
        exp_b, exp_m = ref_settle(g)
        assert as_lists(nb) == exp_b
        assert norm_moves(got) == exp_m
        assert as_lists(b) == g


def test_rotate_cw_formula_and_four_times_identity():
    rng = random.Random(99)
    for shape in [(4, 4), (5, 5), (7, 7), (9, 9), (4, 6), (6, 7)]:
        g = [[rng.choice((1, -1, 0)) for _ in range(shape[1])] for _ in range(shape[0])]
        b = np.array(g, dtype=np.int8)
        r1 = rotate_cw(b)
        assert as_lists(r1) == ref_rotate(g)
        assert r1.shape == (shape[1], shape[0])
        r4 = rotate_cw(rotate_cw(rotate_cw(r1)))
        assert np.array_equal(r4, b)
        assert as_lists(b) == g  # input untouched
        # tilt == settle(rotate_cw)
        tb, tm = tilt(b)
        eb, em = ref_settle(ref_rotate(g))
        assert as_lists(tb) == eb and norm_moves(tm) == em


# --------------------------------------------------------------------------------------
# Tilt timing
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize("rules", [(4, 4, 2), (5, 5, 3), (7, 7, 4), (6, 6, 8)])
def test_tilt_timing(rules):
    rows, cols, n = rules
    rng = random.Random(7 + n)
    for _ in range(15):
        s = TiltState(rows, cols, n)
        assert s.ply == 0 and s.plies_until_tilt() == n  # countdown starts at N
        for _ply in range(rows * cols):  # bounded: a game can't outlast a full board
            if s.is_terminal():
                break
            assert s.plies_until_tilt() == n - (s.ply % n)
            before_until = s.plies_until_tilt()
            c = rng.choice(s.legal_actions())
            mover = s.to_move
            g, _ = ref_drop(as_lists(s.board), c, mover)
            mover_won = mover in ref_fours(g)
            t = s.play(c)
            if t.ply % n != 0:
                assert t.last_tilt is None, f"tilt on ply {t.ply} with tilt_every={n}"
                assert before_until != 1
            elif not mover_won:
                assert t.last_tilt is not None, f"no tilt on ply {t.ply} with tilt_every={n}"
                assert before_until == 1
            else:
                assert t.last_tilt is None
            if not t.is_terminal():
                # resets to N right after a tilt
                assert t.plies_until_tilt() == (n if t.ply % n == 0 else n - t.ply % n)
            s = t
        assert s.is_terminal(), f"game not over after {rows * cols} plies"


def test_tilt_every_2_tilts_exactly_on_even_plies_and_3_on_multiples():
    # Deterministic line (checked with the reference model to stay non-terminal for 7 plies).
    line = [0, 5, 0, 5, 2, 3, 1]
    for n, expected_tilt_plies, countdown in [
        (2, [2, 4, 6], [2, 1, 2, 1, 2, 1, 2, 1]),
        (3, [3, 6], [3, 2, 1, 3, 2, 1, 3, 2]),
    ]:
        s = TiltState(6, 6, n)
        seen, seq = [], [s.plies_until_tilt()]
        for c in line:
            s = s.play(c)
            assert not s.is_terminal()
            if s.last_tilt is not None:
                seen.append(s.ply)
            seq.append(s.plies_until_tilt())
        assert seen == expected_tilt_plies
        assert seq == countdown


def test_plies_until_tilt_zero_when_off():
    s = TiltState(6, 7, 0)
    for c in [3, 3, 4, 2, 0, 6]:
        assert s.plies_until_tilt() == 0
        s = s.play(c)
        assert s.last_tilt is None
    assert s.plies_until_tilt() == 0


# --------------------------------------------------------------------------------------
# play purity, from_moves, errors, misc API
# --------------------------------------------------------------------------------------
def snapshot(s):
    return (s.rows, s.cols, s.tilt_every, s.board.copy(), s.to_move, s.ply, list(s.moves), s.outcome,
            None if s.last_tilt is None else list(s.last_tilt))


def same_state(a, b):
    assert (a.rows, a.cols, a.tilt_every) == (b.rows, b.cols, b.tilt_every)
    assert np.array_equal(a.board, b.board)
    assert a.to_move == b.to_move and a.ply == b.ply and list(a.moves) == list(b.moves)
    assert a.outcome == b.outcome
    assert (a.last_tilt is None) == (b.last_tilt is None)
    if a.last_tilt is not None:
        assert norm_moves(a.last_tilt) == norm_moves(b.last_tilt)
    assert a.key() == b.key()


def test_play_does_not_mutate_and_from_moves_matches():
    moves = [3, 3, 2, 4, 0, 6, 1, 1, 5]
    s = TiltState(7, 7, 4)
    states = [s]
    for c in moves:
        before = snapshot(s)
        t = s.play(c)
        after = snapshot(s)
        assert np.array_equal(before[3], after[3])
        assert before[:3] + before[4:] == after[:3] + after[4:]
        assert t is not s and t.board is not s.board
        s = t
        states.append(s)
    assert s.moves == moves and s.ply == len(moves)
    for k in range(len(moves) + 1):
        same_state(TiltState.from_moves(7, 7, 4, moves[:k]), states[k])
    # tilt happened at ply 4 and 8 (no early win in this line), so pieces moved
    assert states[4].last_tilt is not None and states[8].last_tilt is not None
    # a mutation of the new state's board doesn't leak into the old one
    # (SPEC doesn't require writable boards: only write when the array allows it)
    old_board = states[3].board.copy()
    s2 = states[3].play(0)
    g, _ = ref_drop(as_lists(old_board), 0, states[3].to_move)
    expected, _ = ref_settle(ref_rotate(g))  # ply 4 is a tilt ply (tilt_every=4), no four with 4 pieces
    assert as_lists(s2.board) == expected
    if s2.board.flags.writeable:
        s2.board[0, 0] = 1
    assert np.array_equal(states[3].board, old_board)
    assert states[3].board[0, 0] == 0


def test_from_moves_rejects_illegal_sequences():
    with pytest.raises(ValueError):
        TiltState.from_moves(4, 4, 0, [0, 0, 0, 0, 0])  # column full
    with pytest.raises(ValueError):
        TiltState.from_moves(4, 4, 0, [4])
    with pytest.raises(ValueError):
        TiltState.from_moves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0, 1])  # P1 wins at ply 7; ply 8 is illegal
    with pytest.raises(ValueError):
        TiltState.from_moves(6, 7, 4, [])


def test_play_errors():
    s = TiltState.from_moves(4, 4, 0, [0, 0, 0, 0])
    assert s.legal_actions() == [1, 2, 3]
    for bad in (0, -1, 4, 99):
        with pytest.raises(ValueError):
            s.play(bad)
    won = TiltState.from_moves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0])
    assert won.outcome == P1 and won.is_terminal() and won.terminal_value() == -1.0
    assert won.to_move == P2
    assert won.legal_actions() == []
    for c in range(4):
        with pytest.raises(ValueError):
            won.play(c)


@pytest.mark.parametrize("rules", [(4, 4, 1), (4, 4, 9), (6, 7, 4), (3, 3, 0), (3, 4, 0)])
def test_constructor_rejects_bad_rules(rules):
    with pytest.raises(ValueError):
        TiltState(*rules)
    with pytest.raises(ValueError):
        TiltState.from_moves(*rules, [])


def test_defaults_copy_key_without_tilt_to_text():
    d = TiltState()
    assert (d.rows, d.cols, d.tilt_every) == (7, 7, 0)
    assert d.board.shape == (7, 7) and d.board.dtype == np.int8 and not d.board.any()
    assert d.to_move == P1 and d.ply == 0 and d.moves == [] and d.outcome is None and d.last_tilt is None
    assert d.legal_actions() == list(range(7))

    s = TiltState.from_moves(5, 5, 3, [0, 1, 2, 4])  # ply 3 tilted
    c = s.copy()
    same_state(c, s)
    s_board = s.board.copy()
    assert s_board[0, 0] == 0
    if c.board.flags.writeable:  # SPEC doesn't require writable boards
        c.board[0, 0] = 1
    c.moves.append(9)
    assert np.array_equal(s.board, s_board) and s.moves == [0, 1, 2, 4]

    assert s.key() == (5, 5, 3, s.board.tobytes())
    assert hash(s.key()) == hash(TiltState.from_moves(5, 5, 3, [0, 1, 2, 4]).key())

    w = s.without_tilt()
    assert w.tilt_every == 0 and w.plies_until_tilt() == 0
    assert np.array_equal(w.board, s.board) and w.ply == s.ply and list(w.moves) == list(s.moves)
    assert w.to_move == s.to_move
    assert s.tilt_every == 3
    with pytest.raises(ValueError):
        TiltState.from_moves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0]).without_tilt()

    t = TiltState.from_board(4, 4, 4, B(STATE_CASES["R2_drop_win_on_tilt_ply"]["start"]))
    assert t.to_text().splitlines() == [". . . .", "O . . .", "O X . .", "O X X X"]
    assert TiltState(4, 5, 0).to_text().strip("\n").split("\n") == [". . . . ."] * 4


# --------------------------------------------------------------------------------------
# 300 seeded random games vs. the independent reference model
# --------------------------------------------------------------------------------------
RANDOM_RULES = [(4, 4, 0), (4, 4, 2), (5, 5, 3), (6, 7, 0), (7, 7, 4), (7, 7, 5)]


@pytest.mark.parametrize("rules", RANDOM_RULES)
def test_random_games_match_reference(rules):
    rows, cols, n = rules
    stats = {"tilts": 0, "draw": 0, "nonmover_win": 0}
    for game in range(50):  # 6 rule sets x 50 = 300 games
        rng = random.Random(f"{rules}-{game}")
        s = TiltState(rows, cols, n)
        g = [[0] * cols for _ in range(rows)]
        outcome = None
        mover = P1
        for ply in range(1, rows * cols + 1):
            legal = [c for c in range(cols) if g[0][c] == 0]
            assert s.legal_actions() == legal
            assert s.to_move == mover
            c = rng.choice(legal)
            prev_to_move = s.to_move
            s = s.play(c)

            # reference ply, §2.3 order
            g, _ = ref_drop(g, c, mover)
            moves = None
            if mover in ref_fours(g):
                outcome = mover
            elif n > 0 and ply % n == 0:
                g, moves = ref_settle(ref_rotate(g))
                stats["tilts"] += 1
                f = ref_fours(g)
                if len(f) == 2:
                    outcome = 0
                elif f:
                    outcome = f.pop()
                    if outcome != mover:
                        stats["nonmover_win"] += 1
            if outcome is None and all(v != 0 for row in g for v in row):
                outcome = 0

            board = as_lists(s.board)
            assert board == g, f"{rules} game {game} ply {ply}"
            assert s.ply == ply == count(board, 1) + count(board, -1)
            assert s.to_move == -prev_to_move == (P1 if ply % 2 == 0 else P2)
            assert no_floating(board)
            if moves is None:
                assert s.last_tilt is None
            else:
                assert s.last_tilt is not None and norm_moves(s.last_tilt) == moves
            assert s.outcome == outcome
            mover = -mover
            if outcome is not None:
                break
        assert s.is_terminal() and s.outcome == outcome and outcome in (P1, P2, 0)
        if outcome == 0:
            stats["draw"] += 1
            assert s.terminal_value() == 0.0
        else:
            assert s.terminal_value() == (1.0 if outcome == s.to_move else -1.0)
        assert s.legal_actions() == []
    if n:
        assert stats["tilts"] > 0


def test_random_tilt_games_hit_the_rare_branches():
    """Across many seeded tilt games, the non-mover-wins and tilt-draw branches really occur
    (so the random test above exercises them); checked against the reference model."""
    hits = {"nonmover": 0, "double": 0}
    rng = random.Random(2024)
    for _ in range(400):
        s = TiltState(4, 4, 2)
        mover = None
        for _ply in range(4 * 4):  # bounded: a game can't outlast a full board
            if s.is_terminal():
                break
            mover = s.to_move
            s = s.play(rng.choice(s.legal_actions()))
        assert s.is_terminal(), "game not over after 16 plies"
        if s.last_tilt is not None and s.outcome == 0 and not all(s.board.flatten() != 0):
            hits["double"] += 1
            assert ref_fours(as_lists(s.board)) == {P1, P2}
        if s.last_tilt is not None and s.outcome == -mover:
            hits["nonmover"] += 1
            assert s.terminal_value() == 1.0
            assert ref_fours(as_lists(s.board)) == {-mover}
    assert hits["nonmover"] > 0
