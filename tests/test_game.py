"""Unit tests for tiltaz.game (M1): the Tilt Four rules per SPEC §2.3.

Independent of the milestone grader: every board literal here is hand-derived
from the BRIEF reference cases or built cell by cell, and the random-game
cross-check below uses a small pure-Python rules model written for this file.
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

CH = {".": 0, "X": 1, "O": -1}


def B(text):
    """Board literal, top row first, cells separated by spaces -> np.int8."""
    rows = [[CH[t] for t in line.split()] for line in text.strip().splitlines()]
    return np.array(rows, dtype=np.int8)


# --------------------------------------------------------------------------------------
# Pure-Python reference model (independent of tiltaz)
# --------------------------------------------------------------------------------------
def ref_drop(g, c, p):
    g = [row[:] for row in g]
    for r in range(len(g) - 1, -1, -1):
        if g[r][c] == 0:
            g[r][c] = p
            return g, r
    raise AssertionError("column full in reference")


def ref_rotate(g):
    n = len(g)
    m = len(g[0])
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
                if all(
                    0 <= r + dr * k < n and 0 <= c + dc * k < m and g[r + dr * k][c + dc * k] == p
                    for k in (1, 2, 3)
                ):
                    found.add(p)
    return found


def lists(board):
    return np.asarray(board).tolist()


# --------------------------------------------------------------------------------------
# Constants and check_rules
# --------------------------------------------------------------------------------------
def test_constants():
    assert (P1, P2, EMPTY) == (1, -1, 0)
    assert (MIN_SIZE, MAX_SIZE, MAX_INTERVAL, N_PLANES) == (4, 9, 8, 4)


@pytest.mark.parametrize(
    "rules", [(4, 4, 0), (9, 9, 0), (4, 9, 0), (6, 7, 0), (4, 4, 2), (9, 9, 8), (7, 7, 4)]
)
def test_check_rules_accepts(rules):
    check_rules(*rules)
    TiltState(*rules)


@pytest.mark.parametrize(
    "rules",
    [
        (3, 4, 0),  # rows too small
        (4, 3, 0),  # cols too small
        (10, 4, 0),  # rows too big
        (4, 10, 0),  # cols too big
        (4, 4, 1),  # interval 1 is not a tilt
        (4, 4, 9),  # interval above MAX_INTERVAL
        (4, 4, -1),  # negative interval
        (6, 7, 4),  # tilt on non-square
        (True, 4, 0),  # bool rows
        (4, False, 0),  # bool cols
        (4, 4, False),  # bool tilt_every
        (4.0, 4, 0),  # float rows
        (4, 4, 2.0),  # float tilt_every
    ],
)
def test_check_rules_rejects(rules):
    with pytest.raises(ValueError):
        check_rules(*rules)
    with pytest.raises(ValueError):
        TiltState(*rules)


# --------------------------------------------------------------------------------------
# R1: rotate / settle / tilt geometry
# --------------------------------------------------------------------------------------
R1_BEFORE = ". . . .\n. . . .\n. . X .\nO X O X"
R1_ROTATED = "O . . .\nX . . .\nO X . .\nX . . ."
R1_SETTLED = "O . . .\nX . . .\nO . . .\nX X . ."


def test_r1_geometry_and_purity():
    before = B(R1_BEFORE)
    snapshot = before.copy()

    rot = rotate_cw(before)
    assert rot.dtype == np.int8
    assert np.array_equal(rot, B(R1_ROTATED))
    # new[r][c] = old[rows-1-c][r], checked cell by cell
    for r in range(4):
        for c in range(4):
            assert rot[r, c] == before[3 - c, r]

    rotated = B(R1_ROTATED)
    board, moves = settle(rotated)
    assert np.array_equal(board, B(R1_SETTLED))
    assert [tuple(m) for m in moves] == [(2, 1, 3, 1)]

    board, moves = tilt(before)
    assert np.array_equal(board, B(R1_SETTLED))
    assert [tuple(m) for m in moves] == [(2, 1, 3, 1)]

    assert np.array_equal(before, snapshot)
    assert np.array_equal(rotated, B(R1_ROTATED))


def test_rotate_cw_four_times_is_identity_and_shape():
    rng = random.Random(5)
    for shape in [(4, 4), (5, 5), (7, 7), (4, 6), (6, 7), (9, 9)]:
        g = [[rng.choice((1, -1, 0)) for _ in range(shape[1])] for _ in range(shape[0])]
        b = np.array(g, dtype=np.int8)
        r = b
        for _ in range(4):
            r = rotate_cw(r)
        assert r.shape == shape
        assert np.array_equal(r, b)
        # one rotation swaps the axes
        r1 = rotate_cw(b)
        assert r1.shape == (shape[1], shape[0])
        assert lists(r1) == ref_rotate(g)


# --------------------------------------------------------------------------------------
# R2 and R5: state cases (the other reference cases live in the milestone grader)
# --------------------------------------------------------------------------------------
def test_r2_win_on_tilt_ply_no_tilt_happens():
    start = B(
        """
        . . . .
        O . . .
        O X . .
        O X X X
        """
    )
    s = TiltState.from_board(4, 4, 4, start)
    assert s.ply == 7 and s.to_move == P2
    t = s.play(0)
    assert np.array_equal(
        t.board,
        B(
            """
            O . . .
            O . . .
            O X . .
            O X X X
            """
        ),
    )
    assert t.last_tilt is None  # a four wins before the tilt of ply 8
    assert t.outcome == P2
    assert t.to_move == P1
    assert t.terminal_value() == -1.0


def test_r5_tilt_wins_mover_with_several_falls_in_one_column():
    start = B(
        """
        . . . . .
        . . . . .
        X X . . .
        O O . . O
        X X . X O
        """
    )
    s = TiltState.from_board(5, 5, 5, start)
    assert s.ply == 9 and s.to_move == P2
    t = s.play(3)
    assert t.outcome == P2
    assert t.to_move == P1
    assert t.terminal_value() == -1.0
    # two pieces fall in column 2, in bottom-first order
    assert [tuple(m) for m in t.last_tilt] == [
        (1, 0, 2, 0),
        (0, 0, 1, 0),
        (1, 1, 2, 1),
        (0, 1, 1, 1),
        (1, 2, 4, 2),
        (0, 2, 3, 2),
    ]


# --------------------------------------------------------------------------------------
# drop
# --------------------------------------------------------------------------------------
def test_drop_lands_lowest_is_pure_and_validates():
    b = B(
        """
        . . X .
        . . O .
        . X O .
        O X X .
        """
    )
    snap = b.copy()
    nb, row = drop(b, 1, P2)
    assert row == 1 and nb[1, 1] == P2
    # only the dropped cell changed
    diff = nb != b
    assert diff.sum() == 1 and diff[1, 1]
    nb, row = drop(b, 3, P1)  # empty column -> floor
    assert row == 3 and nb[3, 3] == P1
    assert np.array_equal(b, snap)  # input untouched
    for bad in (-1, 4, 99):
        with pytest.raises(ValueError):
            drop(b, bad, P1)
    with pytest.raises(ValueError):  # column 2 top cell occupied -> full
        drop(b, 2, P1)
    with pytest.raises(ValueError):
        drop(b, 0.5, P1)


def test_drop_full_means_top_cell_occupied_even_with_gaps_below():
    b = B(
        """
        . X . .
        . . . .
        . . . .
        . O . .
        """
    )
    with pytest.raises(ValueError):
        drop(b, 1, P2)
    nb, row = drop(b, 0, P2)  # column 0 is empty: lands on the floor
    assert row == 3 and nb[3, 0] == P2


# --------------------------------------------------------------------------------------
# settle and fours
# --------------------------------------------------------------------------------------
def test_settle_floating_pieces_keep_order_and_list_only_movers():
    before = B(
        """
        X . X O
        . . O .
        O . X .
        . . O .
        X . O .
        """
    )
    after = B(
        """
        . . X .
        . . O .
        X . X .
        O . O .
        X . O O
        """
    )
    snap = before.copy()
    nb, moves = settle(before)
    assert np.array_equal(nb, after)
    assert [tuple(m) for m in moves] == [(2, 0, 3, 0), (0, 0, 2, 0), (0, 3, 4, 3)]
    assert np.array_equal(before, snap)


def test_settle_on_already_settled_and_empty_boards_no_moves():
    b = B(". . . .\n. . . .\n. O . .\nX X . O")
    nb, moves = settle(b)
    assert np.array_equal(nb, b) and moves == []
    nb, moves = settle(np.zeros((4, 4), dtype=np.int8))
    assert moves == []


@pytest.mark.parametrize(
    "text,expected",
    [
        (". . . . .\n. . . . .\n. . . . .\n. . . . .\nX X X . X", set()),
        (". . . . .\n. . . . .\n. . . . .\n. . . . .\n. X X X X", {P1}),
        (". . . . .\nO . . . .\nO . . . .\nO . . . .\nO X X X .", {P2}),
        (". . . . X\n. . . X O\n. . X O O\n. X O O X\nO X O X O", {P1}),  # anti-diagonal
        (". . . . .\nX O . . .\nX O . . .\nX O . . .\nX O . . .", {P1, P2}),
        ("X X X X X\n. . . . .\n. . . . .\n. . . . .\n. . . . .", {P1}),  # five in a row
    ],
)
def test_fours(text, expected):
    b = B(text)
    snap = b.copy()
    got = fours(b)
    assert isinstance(got, set) and got == expected
    assert np.array_equal(b, snap)


# --------------------------------------------------------------------------------------
# Tilt timing
# --------------------------------------------------------------------------------------
def test_tilt_every_2_tilts_on_even_plies_and_3_on_multiples_of_3():
    line = [0, 5, 0, 5, 2, 3, 1]  # 6x6, no four in this line (checked below)
    for n, tilt_plies in [(2, [2, 4, 6]), (3, [3, 6])]:
        s = TiltState(6, 6, n)
        assert s.plies_until_tilt() == n
        seen = []
        for c in line:
            s = s.play(c)
            assert not s.is_terminal()
            if s.last_tilt is not None:
                seen.append(s.ply)
        assert seen == tilt_plies


def test_plies_until_tilt_counts_down_and_resets_and_is_zero_when_off():
    s = TiltState(6, 6, 3)
    assert s.plies_until_tilt() == 3
    seq = []
    for c in [0, 1, 2, 0, 1, 2]:  # ply 3 tilts
        s = s.play(c)
        seq.append(s.plies_until_tilt())
    assert seq == [2, 1, 3, 2, 1, 3]
    off = TiltState(6, 7, 0)
    assert off.plies_until_tilt() == 0
    for c in [3, 3, 4]:
        off = off.play(c)
        assert off.plies_until_tilt() == 0 and off.last_tilt is None


# --------------------------------------------------------------------------------------
# play purity, from_moves, errors
# --------------------------------------------------------------------------------------
def test_play_returns_new_state_and_from_moves_replays():
    moves = [3, 3, 2, 4, 0, 6, 1, 1, 5]
    s = TiltState(7, 7, 4)
    replayed = TiltState(7, 7, 4)
    for i, c in enumerate(moves):
        old = s
        old_board, old_moves, old_ply = old.board.copy(), list(old.moves), old.ply
        s = s.play(c)
        replayed = replayed.play(c)
        assert s is not old and s.board is not old.board
        # the old state is unchanged
        assert np.array_equal(old.board, old_board)
        assert old.moves == old_moves and old.ply == old_ply
        assert np.array_equal(s.board, replayed.board)
        assert list(s.moves) == replayed.moves and s.ply == replayed.ply
        assert s.key() == replayed.key()
        # an independent replay path from the empty board gives the same board
        assert np.array_equal(_replay_board(moves, i), s.board)
    assert s.moves == moves and s.ply == len(moves)


def _replay_board(moves, upto):
    """Board after the first `upto + 1` moves, from a fresh state (independent path)."""
    s = TiltState(7, 7, 4)
    for c in moves[: upto + 1]:
        s = s.play(c)
    return s.board


def test_play_errors():
    s = TiltState.from_moves(4, 4, 0, [0, 0, 0, 0])
    assert s.legal_actions() == [1, 2, 3]
    for bad in (0, -1, 4, 99):
        with pytest.raises(ValueError):
            s.play(bad)
    won = TiltState.from_moves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0])
    assert won.outcome == P1 and won.is_terminal() and won.terminal_value() == -1.0
    assert won.legal_actions() == []
    for c in range(4):
        with pytest.raises(ValueError):
            won.play(c)


@pytest.mark.parametrize("rules", [(4, 4, 1), (4, 4, 9), (6, 7, 4), (3, 3, 0)])
def test_from_moves_rejects_bad_rules(rules):
    with pytest.raises(ValueError):
        TiltState.from_moves(*rules, [])


def test_from_moves_rejects_illegal_sequences():
    with pytest.raises(ValueError):  # column full on the 5th
        TiltState.from_moves(4, 4, 0, [0, 0, 0, 0, 0])
    with pytest.raises(ValueError):  # column out of range
        TiltState.from_moves(4, 4, 0, [4])
    with pytest.raises(ValueError):  # game already over
        TiltState.from_moves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0, 1])


# --------------------------------------------------------------------------------------
# from_board
# --------------------------------------------------------------------------------------
def test_from_board_sets_ply_to_move_and_copies():
    board = B(
        """
        . . . .
        . . . .
        . X . .
        O X . .
        """
    )
    s = TiltState.from_board(4, 4, 2, board)
    assert s.ply == 3 and s.to_move == P2
    assert s.moves == [] and s.outcome is None and s.last_tilt is None
    board[0, 3] = 1  # mutate the caller's array afterwards
    assert s.board[0, 3] == EMPTY
    e = TiltState.from_board(4, 4, 0, np.zeros((4, 4), dtype=np.int8))
    assert e.ply == 0 and e.to_move == P1
    s2 = TiltState.from_board(4, 4, 0, B(". . . .\n. . . .\n. . . .\nX O . ."))
    assert s2.ply == 2 and s2.to_move == P1  # equal counts -> P1 to move
    with pytest.raises(ValueError):  # bad rules rejected here too
        TiltState.from_board(6, 7, 4, np.zeros((6, 7), dtype=np.int8))


@pytest.mark.parametrize(
    "label,rows,cols,text",
    [
        ("wrong_shape", 4, 5, ". . . .\n. . . .\n. . . .\nX . . ."),
        ("floating", 4, 4, ". . . .\n. X . .\n. . . .\nX O O ."),
        ("count_off_by_two", 4, 4, ". . . .\n. . . .\nX . . .\nX X . O"),
        ("p2_ahead", 4, 4, ". . . .\n. . . .\n. . . .\nO X O ."),
        ("has_four", 5, 5, ". . . . .\n. . . . .\n. . . . .\nO O O . .\nX X X X ."),
        ("full", 4, 4, "X O X O\nX O X O\nO X O X\nO X O X"),
    ],
)
def test_from_board_rejects_violations(label, rows, cols, text):
    with pytest.raises(ValueError):
        TiltState.from_board(rows, cols, 0, B(text))


def test_from_board_rejects_bad_shapes_and_values():
    good = B(". . . .\n. . . .\n. X . .\nO X . .")
    for bad in [
        good.flatten().tolist(),  # flat list
        good.flatten(),  # flat array
        [[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [1, -1, 2, 0]],  # value 2
    ]:
        with pytest.raises(ValueError):
            TiltState.from_board(4, 4, 0, bad)


# --------------------------------------------------------------------------------------
# copy, key, without_tilt, to_text, defaults
# --------------------------------------------------------------------------------------
def test_defaults_copy_key_without_tilt_to_text():
    d = TiltState()
    assert (d.rows, d.cols, d.tilt_every) == (7, 7, 0)
    assert d.board.shape == (7, 7) and d.board.dtype == np.int8 and not d.board.any()
    assert d.to_move == P1 and d.ply == 0 and d.moves == []
    assert d.outcome is None and d.last_tilt is None
    assert d.legal_actions() == list(range(7))
    assert d.key() == (7, 7, 0, d.board.tobytes())

    s = TiltState.from_moves(5, 5, 3, [0, 1, 2])  # ply 3 tilts; last_tilt is per-ply
    c = s.copy()
    assert c.key() == s.key() and c.tilt_every == s.tilt_every
    assert c.last_tilt is not None and [tuple(m) for m in c.last_tilt] == [tuple(m) for m in s.last_tilt]
    c.moves.append(9)
    assert s.moves == [0, 1, 2]  # the copy's move list is independent

    w = s.without_tilt()
    assert w.tilt_every == 0 and w.plies_until_tilt() == 0
    assert np.array_equal(w.board, s.board) and w.ply == s.ply and list(w.moves) == list(s.moves)
    assert w.to_move == s.to_move and s.tilt_every == 3  # original untouched
    with pytest.raises(ValueError):
        TiltState.from_moves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0]).without_tilt()

    t = TiltState.from_board(4, 4, 4, B(". . . .\nO . . .\nO X . .\nO X X X"))
    assert t.to_text().splitlines() == [". . . .", "O . . .", "O X . .", "O X X X"]
    assert TiltState(4, 5, 0).to_text() == "\n".join([". . . . ."] * 4)


# --------------------------------------------------------------------------------------
# Random games against the pure-Python reference model (§2.3 order)
# --------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "rules", [(4, 4, 0), (4, 4, 2), (5, 5, 3), (6, 7, 0), (7, 7, 4), (7, 7, 5)]
)
def test_random_games_match_reference_model(rules):
    rows, cols, n = rules
    for game in range(10):
        rng = random.Random(f"unit-{rules}-{game}")
        s = TiltState(rows, cols, n)
        g = [[0] * cols for _ in range(rows)]
        outcome = None
        mover = P1
        for ply in range(1, rows * cols + 1):
            legal = [c for c in range(cols) if g[0][c] == 0]
            assert s.legal_actions() == legal
            assert s.to_move == mover
            c = rng.choice(legal)
            s = s.play(c)
            g, _ = ref_drop(g, c, mover)
            moves = None
            if mover in ref_fours(g):
                outcome = mover
            elif n > 0 and ply % n == 0:
                g, moves = ref_settle(ref_rotate(g))
                found = ref_fours(g)
                outcome = 0 if len(found) == 2 else (found.pop() if found else None)
            if outcome is None and all(v != 0 for row in g for v in row):
                outcome = 0
            board = lists(s.board)
            assert board == g, f"{rules} game {game} ply {ply}"
            assert s.ply == ply
            assert s.to_move == -mover
            if moves is None:
                assert s.last_tilt is None
            else:
                assert [tuple(m) for m in s.last_tilt] == moves
            assert s.outcome == outcome
            mover = -mover
            if outcome is not None:
                break
        assert s.is_terminal() and s.outcome == outcome
        assert s.legal_actions() == []
        expected_value = 0.0 if outcome == 0 else (1.0 if outcome == s.to_move else -1.0)
        assert s.terminal_value() == expected_value