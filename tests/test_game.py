"""Unit tests for tiltaz.game (M1 rules + M2 encoding/mask/mirroring): per SPEC §2.3.

Independent of the milestone graders: every board literal here is hand-derived
from the BRIEF reference cases or built cell by cell, and the random-game
cross-checks below use small pure-Python rules models written for this file.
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
    augment_mirror,
    check_rules,
    drop,
    encode_arrays,
    fours,
    mirror_action,
    mirror_board,
    mirror_moves,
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


# --------------------------------------------------------------------------------------
# M2: encode() — planes 0/1 follow the side to move, planes 2/3 are the tilt constants
# --------------------------------------------------------------------------------------
def _expected_planes(board_lists, to_move, ply, tilt_every):
    """Pure-Python expected encoding for one sample (§2.3 formulae, no tiltaz)."""
    rows = len(board_lists)
    cols = len(board_lists[0])
    planes = np.zeros((N_PLANES, rows, cols), dtype=np.float32)
    for r in range(rows):
        for c in range(cols):
            v = board_lists[r][c]
            planes[0, r, c] = 1.0 if v == to_move else 0.0
            planes[1, r, c] = 1.0 if v == -to_move else 0.0
    if tilt_every > 0:
        planes[2].fill((tilt_every - ply % tilt_every) / 8.0)
        planes[3].fill(tilt_every / 8.0)
    return planes


def test_encode_matches_the_spec_formulae_every_ply_of_a_tilt_game():
    # Deterministic 5x5 tilt_every=4 game (no four ever appears before the plies end):
    # columns 0-3 fill the bottom row, ply 4 tilts them into column 0, then column 4.
    s = TiltState(5, 5, 4)
    for ply, col in enumerate([0, 1, 2, 3, 4, 4, 4, 4]):
        snap = lists(s.board)
        enc = s.encode()
        assert isinstance(enc, np.ndarray)
        assert enc.shape == (N_PLANES, 5, 5) and enc.dtype == np.float32
        np.testing.assert_array_equal(
            enc, _expected_planes(snap, s.to_move, ply, s.tilt_every)
        )
        # encode() never touches the state
        assert lists(s.board) == snap and s.ply == ply and not s.is_terminal()
        s = s.play(col)


def test_encode_tilt_off_has_zero_constant_planes():
    s = TiltState(6, 7, 0)
    for col in (3, 3, 4):
        s = s.play(col)
    enc = s.encode()
    assert enc.shape == (N_PLANES, 6, 7) and enc.dtype == np.float32
    assert np.all(enc[2] == 0.0) and np.all(enc[3] == 0.0)
    assert s.plies_until_tilt() == 0
    np.testing.assert_array_equal(
        enc, _expected_planes(lists(s.board), s.to_move, s.ply, 0)
    )


def test_encode_plane_2_counts_down_and_resets_on_the_tilt_ply():
    # 7x7, tilt_every=4: 4/8 -> 3/8 -> 2/8 -> 1/8, then back to 4/8 right after
    # the tilt that ply 4 triggers (hand-computed from §2.3).
    s = TiltState(7, 7, 4)
    expected_plane2 = [0.5, 0.375, 0.25, 0.125, 0.5]
    for ply in range(5):
        enc = s.encode()
        assert np.all(enc[2] == expected_plane2[ply]), f"ply {ply}"
        assert np.all(enc[3] == 0.5)
        if ply < 4:
            s = s.play(ply)  # columns 0, 1, 2, 3; the fourth makes ply 4 a tilt ply
    assert s.ply == 4 and s.last_tilt is not None and not s.is_terminal()


# --------------------------------------------------------------------------------------
# M2: encode() == encode_arrays(...)[0]; encode_arrays batch behaviour
# --------------------------------------------------------------------------------------
def _consistency_states():
    empty = TiltState(7, 7, 4)
    tilted = TiltState(7, 7, 4)
    for col in (0, 1, 2, 3):
        tilted = tilted.play(col)
    plain = TiltState(6, 7, 0)
    for col in (3, 3, 4):
        plain = plain.play(col)
    won = TiltState.from_moves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0])  # P1 vertical four, ply 7
    # R6-style full-board draw: 15 pieces from the reference case, then the last drop.
    start = B("""
    X O X .
    X O X O
    O X O X
    O X O X
    """)
    drawn = TiltState.from_board(4, 4, 0, start).play(3)
    assert won.is_terminal() and drawn.is_terminal()
    return [("empty", empty), ("tilted", tilted), ("plain", plain), ("won", won), ("drawn", drawn)]


def test_encode_equals_encode_arrays_for_every_state_kind():
    for name, s in _consistency_states():
        got = encode_arrays(
            np.asarray(s.board * s.to_move, dtype=np.int8)[np.newaxis],
            np.array([s.plies_until_tilt()], dtype=np.int8),
            np.array([s.tilt_every], dtype=np.int8),
        )
        assert got.shape == (1, N_PLANES, s.rows, s.cols) and got.dtype == np.float32
        np.testing.assert_array_equal(got[0], s.encode())


def test_encode_arrays_hand_built_batch():
    # T = 2: one tilt-on sample (interval 4, until 2 -> planes 0.25 / 0.5) and one
    # tilt-off sample (interval 0, until 0 -> both planes 0). rel built by hand.
    rel = np.array(
        [
            [[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [1, -1, 0, 0]],  # to_move's pieces: +1
            [[-1, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]],  # opponent: -1
        ],
        dtype=np.int8,
    )
    until = np.array([2, 0], dtype=np.int8)
    interval = np.array([4, 0], dtype=np.int8)
    got = encode_arrays(rel, until, interval)
    assert got.shape == (2, N_PLANES, 4, 4) and got.dtype == np.float32
    exp = np.zeros((2, N_PLANES, 4, 4), dtype=np.float32)
    for t in range(2):
        exp[t, 0] = rel[t] == 1
        exp[t, 1] = rel[t] == -1
        exp[t, 2].fill(until[t] / 8)
        exp[t, 3].fill(interval[t] / 8)
    np.testing.assert_array_equal(got, exp)
    assert np.all(got[0, 2] == 0.25) and np.all(got[0, 3] == 0.5)
    assert np.all(got[1, 2] == 0.0) and np.all(got[1, 3] == 0.0)
    assert np.array_equal(got[0, 0][3], [1, 0, 0, 0]) and np.array_equal(got[0, 1][3], [0, 1, 0, 0])


def test_encode_arrays_rejects_bad_shapes():
    rel = np.zeros((2, 4, 4), dtype=np.int8)
    with pytest.raises(ValueError):
        encode_arrays(np.zeros((4, 4), dtype=np.int8), [0, 0], [0, 0])  # rel not 3-D
    with pytest.raises(ValueError):
        encode_arrays(rel, np.array([0]), np.array([0, 0]))  # until too short
    with pytest.raises(ValueError):
        encode_arrays(rel, np.array([0, 0]), np.array([0, 0, 0]))  # interval too long


# --------------------------------------------------------------------------------------
# M2: legal_mask()
# --------------------------------------------------------------------------------------
def test_legal_mask_is_one_exactly_on_open_columns():
    s = TiltState(4, 4, 0)
    for _ in range(4):
        s = s.play(2)  # column 2 full (top O), columns 0/1/3 open
    mask = s.legal_mask()
    assert isinstance(mask, np.ndarray) and mask.dtype == np.uint8 and mask.shape == (4,)
    assert np.array_equal(mask, np.array([1, 1, 0, 1], dtype=np.uint8))
    assert [c for c in range(4) if mask[c] == 1] == s.legal_actions() == [0, 1, 3]

    s = s.play(0).play(0).play(0).play(0)  # column 0 now full too (top O after 4 drops)
    mask = s.legal_mask()
    assert np.array_equal(mask, np.array([0, 1, 0, 1], dtype=np.uint8))
    assert [c for c in range(4) if mask[c] == 1] == s.legal_actions() == [1, 3]

    # non-square classic preset: mask length follows cols
    mask = TiltState(6, 7, 0).legal_mask()
    assert mask.dtype == np.uint8 and mask.shape == (7,)
    assert np.array_equal(mask, np.ones(7, dtype=np.uint8))


def test_legal_mask_is_all_zeros_when_the_game_is_over():
    won = TiltState.from_moves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0])
    assert won.outcome == P1
    assert np.array_equal(won.legal_mask(), np.zeros(4, dtype=np.uint8))
    start = B("""
    X O X .
    X O X O
    O X O X
    O X O X
    """)
    drawn = TiltState.from_board(4, 4, 0, start).play(3)
    assert drawn.outcome == 0
    assert np.array_equal(drawn.legal_mask(), np.zeros(4, dtype=np.uint8))


def test_legal_mask_agrees_with_legal_actions_in_random_games():
    for rules in [(4, 4, 2), (7, 7, 4), (6, 7, 0)]:
        rows, cols, n = rules
        for game in range(5):
            rng = random.Random(f"m2-mask-{rules}-{game}")
            s = TiltState(rows, cols, n)
            while not s.is_terminal():
                mask = s.legal_mask()
                assert mask.dtype == np.uint8 and mask.shape == (cols,)
                assert [c for c in range(cols) if mask[c] == 1] == s.legal_actions()
                s = s.play(rng.choice(s.legal_actions()))
            assert np.array_equal(s.legal_mask(), np.zeros(cols, dtype=np.uint8))


# --------------------------------------------------------------------------------------
# M2: augment_mirror
# --------------------------------------------------------------------------------------
def test_augment_mirror_flips_planes_policy_and_mask():
    planes = np.arange(N_PLANES * 2 * 3, dtype=np.float32).reshape(N_PLANES, 2, 3)
    pi = np.array([0.1, 0.2, 0.7], dtype=np.float32)
    mask = np.array([1, 0, 1], dtype=np.uint8)
    snap = (planes.copy(), pi.copy(), mask.copy())
    pl, pil, ml = augment_mirror(planes, pi, mask)
    assert pl is not planes and pil is not pi and ml is not mask
    np.testing.assert_array_equal(pl, planes[..., ::-1])
    np.testing.assert_array_equal(pil, pi[::-1])
    np.testing.assert_array_equal(ml, mask[::-1])
    np.testing.assert_array_equal(pil, np.array([0.7, 0.2, 0.1], dtype=np.float32))
    np.testing.assert_array_equal(ml, np.array([1, 0, 1], dtype=np.uint8))
    assert ml.dtype == np.uint8 and pil.dtype == np.float32 and pl.dtype == np.float32
    # flipping twice restores the originals exactly
    pl2, pil2, ml2 = augment_mirror(pl, pil, ml)
    np.testing.assert_array_equal(pl2, snap[0])
    np.testing.assert_array_equal(pil2, snap[1])
    np.testing.assert_array_equal(ml2, snap[2])
    # mutating the results never touches the inputs (they must be new arrays)
    pl[0, 0, 0] = 999.0
    pil[0] = -1.0
    ml[0] = 1 - ml[0]
    np.testing.assert_array_equal(planes, snap[0])
    np.testing.assert_array_equal(pi, snap[1])
    np.testing.assert_array_equal(mask, snap[2])


# --------------------------------------------------------------------------------------
# M2: mirror helpers
# --------------------------------------------------------------------------------------
def test_mirror_board_reverses_columns_is_pure_and_an_involution():
    b = B("""
    X O .
    . . X
    """)
    orig = b.copy()
    m = mirror_board(b)
    assert m.dtype == np.int8 and m.shape == (2, 3)
    np.testing.assert_array_equal(m, B("""
    . O X
    X . .
    """))
    np.testing.assert_array_equal(b, orig)
    np.testing.assert_array_equal(mirror_board(m), b)
    rng = random.Random(12)
    for _ in range(20):
        rows, cols = rng.randint(4, 9), rng.randint(4, 9)
        arr = np.array([[rng.choice((1, -1, 0)) for _ in range(cols)] for _ in range(rows)], dtype=np.int8)
        np.testing.assert_array_equal(mirror_board(arr), arr[:, ::-1])


def test_mirror_action_is_cols_minus_1_minus_a_and_an_involution():
    for cols in range(MIN_SIZE, MAX_SIZE + 1):
        for a in range(cols):
            assert mirror_action(cols, a) == cols - 1 - a
            assert mirror_action(cols, mirror_action(cols, a)) == a


def test_mirror_moves_mirrors_and_resorts_into_settle_order():
    # §2.3 order: column ascending, then from_r descending. Worked example on a
    # 6-wide board: two columns with two falling pieces each; mirroring reverses
    # the column groups, so the re-sort swaps their order.
    src = [(2, 1, 5, 1), (0, 1, 3, 1), (1, 4, 5, 4), (0, 4, 2, 4)]
    assert mirror_moves(6, src) == [(1, 1, 5, 1), (0, 1, 2, 1), (2, 4, 5, 4), (0, 4, 3, 4)]
    assert src == [(2, 1, 5, 1), (0, 1, 3, 1), (1, 4, 5, 4), (0, 4, 2, 4)]  # input untouched
    assert mirror_moves(4, [(2, 1, 3, 1)]) == [(2, 2, 3, 2)]  # single move (R1, mirrored)
    assert mirror_moves(5, []) == []  # a tilt where nothing moved
    # odd width: columns 0 and 4 of a 5-wide board trade places and keep from_r order
    assert mirror_moves(5, [(0, 0, 1, 0), (0, 4, 2, 4)]) == [(0, 0, 2, 0), (0, 4, 1, 4)]


# --------------------------------------------------------------------------------------
# M2: CW/CCW equivalence — the displayed CCW game is the internal CW game mirrored
# --------------------------------------------------------------------------------------
def ref_rot_ccw(g):
    """Counter-clockwise rotation: the inverse of §2.3's rotate_cw. For a square
    n x n grid, new[r][c] = old[c][n-1-r] (checked against ref_rotate below)."""
    n = len(g)
    return [[g[c][n - 1 - r] for c in range(n)] for r in range(n)]


@pytest.mark.parametrize("rules", [(4, 4, 2), (4, 4, 3), (7, 7, 3), (7, 7, 4), (7, 7, 5)])
def test_ccw_display_games_match_the_internal_cw_state(rules):
    """Play random DISPLAYED columns d in an independent CCW model; play
    mirror_action(cols, d) internally. After every ply: mirror_board(state.board)
    equals the CCW board, outcomes are equal, and on tilt plies
    mirror_moves(cols, state.last_tilt) equals the CCW model's settle moves."""
    rows, cols, n = rules
    assert rows == cols
    # the CCW helper really is the inverse of the §2.3 CW rotation
    sample = [[(r + c) % 3 - 1 for c in range(5)] for r in range(5)]
    assert ref_rot_ccw(sample) == ref_rotate(ref_rotate(ref_rotate(sample)))
    for game in range(20):
        rng = random.Random(f"m2-ccw-{rules}-{game}")
        s = TiltState(rows, cols, n)
        g = [[0] * cols for _ in range(rows)]  # displayed CCW board (test-owned)
        mover = P1
        outcome = None
        tilts = 0
        for ply in range(1, rows * cols + 1):
            d = rng.choice([c for c in range(cols) if g[0][c] == 0])
            # --- displayed CCW step (independent model) ---
            g, _row = ref_drop(g, d, mover)
            disp_moves = None
            if mover in ref_fours(g):
                outcome = mover
            elif n > 0 and ply % n == 0:
                g, disp_moves = ref_settle(ref_rot_ccw(g))
                found = ref_fours(g)
                outcome = 0 if len(found) == 2 else (found.pop() if found else None)
            if outcome is None and all(v != 0 for row in g for v in row):
                outcome = 0
            # --- internal CW step ---
            s = s.play(mirror_action(cols, d))
            where = f"{rules} game {game} ply {ply}"
            assert lists(mirror_board(s.board)) == g, where
            assert s.outcome == outcome, where
            assert [c for c in range(cols) if s.legal_mask()[c] == 1] == s.legal_actions(), where
            if disp_moves is None:
                assert s.last_tilt is None, where
            else:
                assert [tuple(m) for m in mirror_moves(cols, s.last_tilt)] == disp_moves, where
                tilts += 1
            if outcome is not None:
                break
            mover = -mover
        assert s.is_terminal() and outcome in (P1, P2, 0)
        assert tilts > 0, f"{rules} game {game} saw no tilt"