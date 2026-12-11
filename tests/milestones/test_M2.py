"""M2 acceptance checks: encoding, legal mask and mirroring (tiltaz/game.py), SPEC §2.3 + M2.

Expected values are hand-written literals, hand-computed constants from the §2.3 formulas
(plane 0 = board == to_move, plane 2 = plies_until_tilt()/8, plane 3 = tilt_every/8), or come
from the independent pure-Python models in this file (lists; the CW/CCW equivalence test
implements counter-clockwise rules from scratch). Nothing is compared against the
implementation's own output except where the acceptance check itself defines a consistency
property between two entry points (encode() vs encode_arrays()).

The bottom section holds the _dev/PROMISES.md items due by M2 (they test M0/M1 code).
"""

import random

import numpy as np
import pytest

from tiltaz.game import (
    N_PLANES,
    P1,
    P2,
    TiltState,
    augment_mirror,
    drop,
    encode_arrays,
    mirror_action,
    mirror_board,
    mirror_moves,
)

# --------------------------------------------------------------------------------------
# Independent helpers (never call tiltaz for expected values)
# --------------------------------------------------------------------------------------
CH = {".": 0, "X": 1, "O": -1}


def B(text):
    """Board literal, top row first, cells separated by spaces -> np.int8 (rows, cols)."""
    rows = [[CH[t] for t in line.split()] for line in text.strip().splitlines()]
    return np.array(rows, dtype=np.int8)


def as_lists(board):
    # PROMISES.md nit (M1 review): board->list conversion must not go through int(),
    # which would silently round a fractional cell. .tolist() keeps values exactly.
    return np.asarray(board).tolist()


def norm_moves(moves):
    return [tuple(m) for m in moves]


def ref_drop(g, c, p):
    g = [row[:] for row in g]
    for r in range(len(g) - 1, -1, -1):
        if g[r][c] == 0:
            g[r][c] = p
            return g, r
    raise AssertionError("column full in reference")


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


def ref_rot_cw(g):
    """§2.3: new[r][c] = old[n-1-c][r]; result has shape (cols, rows)."""
    n, m = len(g), len(g[0])
    return [[g[n - 1 - c][r] for c in range(n)] for r in range(m)]


def ref_rot_ccw(g):
    """Rotate the displayed board counter-clockwise before independent compaction."""
    return np.rot90(g, k=1).tolist()


def ref_compact(g):
    """Settle any grid downward keeping top-to-bottom order; moves only for pieces whose
    row changes, ordered by column ascending then from_r descending (§2.3)."""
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


def plane_at(positions, size):
    """float32 plane with 1.0 at the given (r, c) positions, 0.0 elsewhere."""
    p = np.zeros((size, size), dtype=np.float32)
    for r, c in positions:
        p[r, c] = 1.0
    return p


# --------------------------------------------------------------------------------------
# Acceptance check 1: planes 0/1 follow the side to move; planes 2/3 countdown constants
# --------------------------------------------------------------------------------------
# Hand-checked literal boards (no fours, no floating pieces):
#  - P1 to move: 3 X vs 3 O -> ply 6.
#  - P2 to move: 4 X vs 3 O -> ply 7.
LIT_P1_TO_MOVE = """
. . . .
. . . .
. X O .
X O X O
"""
LIT_P2_TO_MOVE = """
. . . .
. . . .
. X O X
X O X O
"""

# (label, literal, to_move, ply, tilt_every, plane2 value, plane3 value) -- plane 2/3
# values hand-computed: off -> 0.0; on with tilt_every=3 -> (3 - ply % 3)/8 and 3/8.
PLANE_CASES = [
    ("p1_to_move_tilt_off", LIT_P1_TO_MOVE, P1, 6, 0, 0.0, 0.0),
    ("p1_to_move_tilt_every_3", LIT_P1_TO_MOVE, P1, 6, 3, 0.375, 0.375),
    ("p2_to_move_tilt_off", LIT_P2_TO_MOVE, P2, 7, 0, 0.0, 0.0),
    ("p2_to_move_tilt_every_3", LIT_P2_TO_MOVE, P2, 7, 3, 0.25, 0.375),
]


@pytest.mark.parametrize("label,text,to_move,ply,te,p2v,p3v", PLANE_CASES, ids=[c[0] for c in PLANE_CASES])
def test_encode_planes_0_1_follow_side_to_move(label, text, to_move, ply, te, p2v, p3v):
    lit = B(text)
    # the literal really has the stated piece counts / side to move (independent recount)
    n1 = sum(row.count(P1) for row in as_lists(lit))
    n2 = sum(row.count(P2) for row in as_lists(lit))
    assert (n1, n2) == ((3, 3) if to_move == P1 else (4, 3))
    assert not ref_fours(as_lists(lit))
    s = TiltState.from_board(4, 4, te, lit)
    assert s.ply == ply == n1 + n2 and s.to_move == to_move

    enc = s.encode()
    assert isinstance(enc, np.ndarray)
    assert enc.shape == (N_PLANES, 4, 4) and enc.dtype == np.float32
    # planes 0/1: board == to_move / board == -to_move, computed from the literal
    arr = np.asarray(lit)
    np.testing.assert_array_equal(enc[0], (arr == to_move).astype(np.float32))
    np.testing.assert_array_equal(enc[1], (arr == -to_move).astype(np.float32))
    # planes 2/3: constant planes with the hand-computed values
    assert enc[2].shape == (4, 4) and enc[3].shape == (4, 4)
    assert np.all(enc[2] == p2v), (label, enc[2])
    assert np.all(enc[3] == p3v), (label, enc[3])
    # cross-check the constants against the §2.3 formulae
    assert p2v == (0.0 if te == 0 else (te - ply % te) / 8)
    assert p3v == (0.0 if te == 0 else te / 8)


# 7x7, tilt_every = 4: plane 2 is 0.5 at ply 0, counts down to 0.125 at ply 3 and resets
# to 0.5 right after the tilt at ply 4. Boards and moves are hand-derived (worked out
# with the independent model below, which re-checks them inside the test).
PROGRESSION_PLANE2 = {0: 0.5, 1: 0.375, 2: 0.25, 3: 0.125, 4: 0.5}
# positions holding 1.0 in plane 0 (board == to_move) / plane 1 (board == -to_move)
PROGRESSION_P0 = {
    0: set(),
    1: set(),
    2: {(6, 0)},
    3: {(6, 1)},
    4: {(3, 0), (5, 0)},
}
PROGRESSION_P1 = {
    0: set(),
    1: {(6, 0)},
    2: {(6, 1)},
    3: {(6, 0), (6, 2)},
    4: {(4, 0), (6, 0)},
}


def test_encode_plane_2_counts_down_and_resets_after_the_tilt():
    s = TiltState(7, 7, 4)
    seen_boards = []
    for ply in range(5):
        enc = s.encode()
        assert enc.shape == (N_PLANES, 7, 7) and enc.dtype == np.float32
        assert np.all(enc[2] == PROGRESSION_PLANE2[ply]), f"ply {ply}: plane 2 != {PROGRESSION_PLANE2[ply]}"
        assert np.all(enc[3] == 0.5), f"ply {ply}: plane 3 != 0.5"
        tm = P1 if ply % 2 == 0 else P2
        got0 = {tuple(rc) for rc in np.argwhere(enc[0] == 1.0)}
        got1 = {tuple(rc) for rc in np.argwhere(enc[1] == 1.0)}
        assert got0 == PROGRESSION_P0[ply], f"ply {ply}: plane 0 at {sorted(got0)}"
        assert got1 == PROGRESSION_P1[ply], f"ply {ply}: plane 1 at {sorted(got1)}"
        assert not np.any((enc[0] != 0.0) & (enc[0] != 1.0))
        seen_boards.append(as_lists(s.board))
        if ply < 4:
            s = s.play(ply)  # columns 0, 1, 2, 3

    # The hand-derived ply-4 values above are re-checked here against the independent
    # rotate-and-compact model applied to the hand-written pre-tilt board.
    pre_tilt = [[0] * 7 for _ in range(7)]
    for row, col, val in ((6, 0, P1), (6, 1, P2), (6, 2, P1), (6, 3, P2)):
        pre_tilt[row][col] = val
    settled, moves = ref_compact(ref_rot_cw(pre_tilt))
    assert settled == seen_boards[4]
    assert norm_moves(moves) == [(3, 0, 6, 0), (2, 0, 5, 0), (1, 0, 4, 0), (0, 0, 3, 0)]
    # ... and the state really tilted on ply 4 with those settle moves
    assert s.ply == 4 and s.to_move == P1 and s.outcome is None
    assert s.last_tilt is not None and norm_moves(s.last_tilt) == [(3, 0, 6, 0), (2, 0, 5, 0), (1, 0, 4, 0), (0, 0, 3, 0)]
    assert [row[0] for row in seen_boards[4]] == [0, 0, 0, 1, -1, 1, -1]


def test_encode_tilt_off_has_zero_planes_2_and_3():
    s = TiltState(6, 7, 0)
    for c in (3, 3, 4):
        enc = s.encode()
        assert enc.shape == (N_PLANES, 6, 7) and enc.dtype == np.float32
        assert np.all(enc[2] == 0.0) and np.all(enc[3] == 0.0)
        assert s.plies_until_tilt() == 0
        s = s.play(c)
    enc = s.encode()
    assert np.all(enc[2] == 0.0) and np.all(enc[3] == 0.0)
    # planes 0/1 still track the side to move on a tilt-off board
    arr = np.asarray(s.board)
    np.testing.assert_array_equal(enc[0], (arr == s.to_move).astype(np.float32))
    np.testing.assert_array_equal(enc[1], (arr == -s.to_move).astype(np.float32))


# --------------------------------------------------------------------------------------
# Acceptance check 2: encode() == encode_arrays(...)[0]; encode_arrays batch behaviour
# --------------------------------------------------------------------------------------
R6_START = """
X O X .
X O X O
O X O X
O X O X
"""


def _consistency_states():
    """(name, state) pairs covering tilt on/off, pre/post tilt and terminal states."""
    empty_t4 = TiltState(7, 7, 4)
    tilted = TiltState(7, 7, 4)
    for c in (0, 1, 2, 3):
        tilted = tilted.play(c)
    plain = TiltState(6, 7, 0)
    for c in (3, 3, 4):
        plain = plain.play(c)
    won = TiltState.from_moves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0])
    drawn = TiltState.from_board(4, 4, 0, B(R6_START)).play(3)
    return [
        ("empty_7x7_tilt4", empty_t4),
        ("after_tilt_7x7_tilt4", tilted),
        ("mid_game_6x7_tilt_off", plain),
        ("terminal_win_4x4_tilt_off", won),
        ("terminal_full_draw_4x4_tilt_off", drawn),
    ]


@pytest.mark.parametrize("name,state", _consistency_states(), ids=[n for n, _ in _consistency_states()])
def test_encode_equals_encode_arrays_for_the_same_sample(name, state):
    rel = np.asarray(state.board * state.to_move, dtype=np.int8)[np.newaxis]
    until = np.array([state.plies_until_tilt()], dtype=np.int8)
    interval = np.array([state.tilt_every], dtype=np.int8)
    got = encode_arrays(rel, until, interval)
    assert isinstance(got, np.ndarray)
    assert got.shape == (1, N_PLANES, state.rows, state.cols) and got.dtype == np.float32
    np.testing.assert_array_equal(got[0], state.encode())


def test_encode_arrays_builds_each_batch_sample_from_its_own_inputs():
    # Hand-built batch (rel = board * to_move as int8, until/interval int8), T = 3.
    rel = np.array(
        [
            [[1, 1, 0, 0], [-1, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, -1]],
            [[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]],
            [[-1, 0, 1, 0], [0, 0, 0, 0], [1, 0, 0, -1], [0, 0, 0, 0]],
        ],
        dtype=np.int8,
    )
    until = np.array([2, 0, 8], dtype=np.int8)
    interval = np.array([4, 0, 8], dtype=np.int8)

    got = encode_arrays(rel, until, interval)
    assert isinstance(got, np.ndarray)
    assert got.shape == (3, N_PLANES, 4, 4) and got.dtype == np.float32

    # Expected planes per the §2.3 formulae, written out by hand sample by sample.
    exp = np.zeros((3, N_PLANES, 4, 4), dtype=np.float32)
    for t in range(3):
        exp[t, 0] = (rel[t] == 1)
        exp[t, 1] = (rel[t] == -1)
        exp[t, 2].fill(until[t] / 8)
        exp[t, 3].fill(interval[t] / 8 if interval[t] else 0.0)
    np.testing.assert_array_equal(got, exp)
    # spot checks that pin the constants (a constant-plane or scaling bug cannot hide)
    assert np.all(got[0, 2] == 0.25) and np.all(got[0, 3] == 0.5)
    assert np.all(got[1, 2] == 0.0) and np.all(got[1, 3] == 0.0)  # tilt off
    assert np.all(got[2, 2] == 1.0) and np.all(got[2, 3] == 1.0)  # maximum scaling
    assert np.all(got[0, 0][0, :2] == 1.0) and got[0, 0][1, 0] == 0.0 and got[0, 0][3, 3] == 0.0
    assert got[0, 1][0, 0] == 0.0 and got[0, 1][1, 0] == 1.0 and got[0, 1][3, 3] == 1.0


# --------------------------------------------------------------------------------------
# Acceptance check 2 (cont.): legal_mask()
# --------------------------------------------------------------------------------------
def test_legal_mask_is_one_exactly_on_open_columns():
    # Empty 7x7: every column open.
    s = TiltState(7, 7, 4)
    mask = s.legal_mask()
    assert isinstance(mask, np.ndarray) and mask.dtype == np.uint8 and mask.shape == (7,)
    assert np.array_equal(mask, np.ones(7, dtype=np.uint8))
    assert [c for c in range(7) if mask[c] == 1] == s.legal_actions()

    # 4x4, tilt off, column 0 filled (top to bottom O X O X after four drops):
    # only columns 1..3 stay open. Top row hand-checked: [-1, 0, 0, 0].
    s = TiltState(4, 4, 0)
    for _ in range(4):
        s = s.play(0)
    assert as_lists(s.board)[0] == [-1, 0, 0, 0]  # independent top-row check
    mask = s.legal_mask()
    assert mask.dtype == np.uint8 and mask.shape == (4,)
    assert np.array_equal(mask, np.array([0, 1, 1, 1], dtype=np.uint8))
    assert set(mask.tolist()) <= {0, 1}
    assert [c for c in range(4) if mask[c] == 1] == s.legal_actions() == [1, 2, 3]
    # Column 1 is empty and open.
    assert mask[1] == 1

    # Review fix: the full column sits at an index OTHER than 0 while column 0 holds a
    # piece and is still open. 4x4, tilt off, moves [2, 2, 2, 2, 0]: column 2 is full
    # (top O), column 0 has the lone X at the bottom and stays open. Hand-written mask
    # [1, 1, 0, 1]; no four anywhere (ref_fours re-checks below).
    s = TiltState.from_moves(4, 4, 0, [2, 2, 2, 2, 0])
    assert as_lists(s.board) == [  # hand-built position, top row first
        [0, 0, -1, 0],
        [0, 0, 1, 0],
        [0, 0, -1, 0],
        [1, 0, 1, 0],
    ]
    assert not ref_fours(as_lists(s.board)) and not s.is_terminal()
    mask = s.legal_mask()
    assert np.array_equal(mask, np.array([1, 1, 0, 1], dtype=np.uint8))  # hand literal
    assert [c for c in range(4) if mask[c] == 1] == s.legal_actions() == [0, 1, 3]

    # Review fix, stronger: TWO full columns at different indices (0 and 2) with column 1
    # holding a piece and staying open. Moves [2, 2, 2, 2, 0, 0, 0, 0, 1], tilt off.
    s = TiltState.from_moves(4, 4, 0, [2, 2, 2, 2, 0, 0, 0, 0, 1])
    assert as_lists(s.board) == [  # hand-built position, top row first
        [-1, 0, -1, 0],
        [1, 0, 1, 0],
        [-1, 0, -1, 0],
        [1, 1, 1, 0],
    ]
    assert not ref_fours(as_lists(s.board)) and not s.is_terminal()
    mask = s.legal_mask()
    assert np.array_equal(mask, np.array([0, 1, 0, 1], dtype=np.uint8))  # hand literal
    assert [c for c in range(4) if mask[c] == 1] == s.legal_actions() == [1, 3]
    # the mask follows the top row, not "column has pieces": column 1 holds a piece
    assert s.board[3, 1] == P1 and mask[1] == 1

    # non-square board (the classic 6x7 preset): mask length follows cols, not rows
    s67 = TiltState(6, 7, 0)
    mask = s67.legal_mask()
    assert mask.dtype == np.uint8 and mask.shape == (7,)
    assert np.array_equal(mask, np.ones(7, dtype=np.uint8))
    assert [c for c in range(7) if mask[c] == 1] == s67.legal_actions() == list(range(7))


def test_legal_mask_is_all_zeros_for_a_finished_game():
    won = TiltState.from_moves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0])  # P1 vertical four at ply 7
    assert won.outcome == P1 and won.is_terminal() and won.legal_actions() == []
    mask = won.legal_mask()
    assert mask.dtype == np.uint8 and mask.shape == (4,)
    assert np.array_equal(mask, np.zeros(4, dtype=np.uint8))

    drawn = TiltState.from_board(4, 4, 0, B(R6_START)).play(3)  # full board, no four
    assert drawn.outcome == 0 and drawn.is_terminal() and drawn.legal_actions() == []
    mask = drawn.legal_mask()
    assert mask.dtype == np.uint8 and mask.shape == (4,)
    assert np.array_equal(mask, np.zeros(4, dtype=np.uint8))


# --------------------------------------------------------------------------------------
# Acceptance check 3: augment_mirror
# --------------------------------------------------------------------------------------
def test_augment_mirror_flips_planes_policy_and_mask_left_right():
    # §2.3: augment_mirror flips ONE sample: planes[..., ::-1], pi[::-1], mask[::-1].
    planes = np.arange(N_PLANES * 2 * 3, dtype=np.float32).reshape(N_PLANES, 2, 3)
    pi = np.array([10.0, 20.0, 30.0], dtype=np.float32)
    mask = np.array([1, 1, 0], dtype=np.uint8)
    pl, pil, ml = augment_mirror(planes, pi, mask)
    # hand-written flipped expectation (last-axis reversal of arange(24) per channel)
    expected = np.array(
        [
            [[2, 1, 0], [5, 4, 3]],
            [[8, 7, 6], [11, 10, 9]],
            [[14, 13, 12], [17, 16, 15]],
            [[20, 19, 18], [23, 22, 21]],
        ],
        dtype=np.float32,
    )
    np.testing.assert_array_equal(pl, expected)
    np.testing.assert_array_equal(pl, planes[..., ::-1])  # §2.3 formula cross-check
    assert as_lists(pl[0]) == [[2, 1, 0], [5, 4, 3]]
    np.testing.assert_array_equal(pil, np.array([30.0, 20.0, 10.0], dtype=np.float32))
    np.testing.assert_array_equal(ml, np.array([0, 1, 1], dtype=np.uint8))
    assert as_lists(pl[0]) != as_lists(planes[0])  # the flip really did something


def test_augment_mirror_twice_is_the_identity_and_returns_new_arrays():
    rng = random.Random(5)
    R, C = 4, 4
    for _ in range(2):  # two distinct single-sample inputs
        planes = np.array(
            [[[rng.randrange(100) for _ in range(C)] for _ in range(R)] for _ in range(N_PLANES)],
            dtype=np.float32,
        )
        for ch in range(N_PLANES):
            planes[ch] += 1000 * ch  # distinct channels: a wrong axis would show up
        pi = np.array([rng.random() + 0.1 for _ in range(C)], dtype=np.float32)
        mask = np.array([rng.choice((0, 1)) for _ in range(C)], dtype=np.uint8)

        planes_snap, pi_snap, mask_snap = planes.copy(), pi.copy(), mask.copy()
        pl1, pi1, mk1 = augment_mirror(planes, pi, mask)
        assert pl1 is not planes and pi1 is not pi and mk1 is not mask  # new arrays
        np.testing.assert_array_equal(pl1, planes[..., ::-1])
        np.testing.assert_array_equal(pi1, pi[::-1])
        np.testing.assert_array_equal(mk1, mask[::-1])
        # flipping twice restores the originals exactly
        pl2, pi2, mk2 = augment_mirror(pl1, pi1, mk1)
        np.testing.assert_array_equal(pl2, planes)
        np.testing.assert_array_equal(pi2, pi)
        np.testing.assert_array_equal(mk2, mask)
        # Review fix: an implementation returning VIEWS (planes[..., ::-1], pi[::-1],
        # mask[::-1] without .copy()) would pass the value checks above and the
        # `is not` check, so mutate all three returned arrays at BOTH ends and assert
        # every input still equals a snapshot taken before augmentation (§2.3: "new
        # arrays"). The weak one-element checks this replaces could not see a view.
        pl1[0, 0, 0] = 12345.0
        pl1[N_PLANES - 1, R - 1, C - 1] = -54321.0
        pi1[0] = 999.0
        pi1[C - 1] = -999.0
        mk1[0] = 1 - mk1[0]
        mk1[C - 1] = 1 - mk1[C - 1]
        np.testing.assert_array_equal(planes, planes_snap)
        np.testing.assert_array_equal(pi, pi_snap)
        np.testing.assert_array_equal(mask, mask_snap)


# --------------------------------------------------------------------------------------
# Mirror helpers used for the CW/CCW display equivalence
# --------------------------------------------------------------------------------------
def test_mirror_action_maps_a_column_to_cols_minus_1_minus_a():
    for cols in range(4, 10):
        for a in range(cols):
            assert mirror_action(cols, a) == cols - 1 - a
            # involution: clicking the mirrored column plays back the original
            assert mirror_action(cols, mirror_action(cols, a)) == a


def test_mirror_board_reverses_columns_and_leaves_the_input_alone():
    b = B("""
    X O .
    . . X
    """)
    orig = b.copy()
    m = mirror_board(b)
    assert isinstance(m, np.ndarray) and m.dtype == np.int8 and m.shape == (2, 3)
    np.testing.assert_array_equal(m, B("""
    . O X
    X . .
    """))
    np.testing.assert_array_equal(b, orig)  # pure
    np.testing.assert_array_equal(mirror_board(m), b)  # twice is the identity
    rng = random.Random(11)
    for _ in range(50):
        rows, cols = rng.randint(4, 9), rng.randint(4, 9)
        arr = np.array([[rng.choice((1, -1, 0)) for _ in range(cols)] for _ in range(rows)], dtype=np.int8)
        np.testing.assert_array_equal(mirror_board(arr), arr[:, ::-1])  # §2.3 definition


def test_mirror_moves_mirrors_coordinates_and_resorts_into_settle_order():
    # §2.3 order: column ascending, then from_r descending (lowest piece first).
    # Worked example: mirroring reverses the column groups, so the re-sort swaps them.
    got = norm_moves(mirror_moves(4, [(1, 0, 3, 0), (0, 0, 2, 0), (1, 2, 3, 2), (0, 2, 1, 2)]))
    assert got == [(1, 1, 3, 1), (0, 1, 1, 1), (1, 3, 3, 3), (0, 3, 2, 3)]
    # single move (R1's settle move on a 4-wide board)
    assert norm_moves(mirror_moves(4, [(2, 1, 3, 1)])) == [(2, 2, 3, 2)]
    # odd width
    assert norm_moves(mirror_moves(5, [(0, 0, 1, 0), (0, 4, 2, 4)])) == [(0, 0, 2, 0), (0, 4, 1, 4)]
    # a tilt where nothing moved: empty list in, empty list out
    assert norm_moves(mirror_moves(4, [])) == []
    src = [(1, 0, 3, 0), (0, 0, 2, 0)]
    mirror_moves(4, src)
    assert src == [(1, 0, 3, 0), (0, 0, 2, 0)]  # input list untouched


# --------------------------------------------------------------------------------------
# Acceptance check 4: CW/CCW equivalence against an independent CCW model
# --------------------------------------------------------------------------------------
CCW_RULES = [(4, 4, 2), (4, 4, 3), (7, 7, 3), (7, 7, 4), (7, 7, 5)]


@pytest.mark.parametrize("rules", CCW_RULES)
def test_ccw_display_games_match_the_internal_cw_state(rules):
    """The test plays its own counter-clockwise game on displayed columns; a TiltState
    playing mirror_action(cols, d) internally must, after every ply, satisfy
    mirror_board(state.board) == the CCW board, equal outcomes, and on tilt plies
    mirror_moves(cols, state.last_tilt) == the CCW model's own settle moves (§2.3 order)."""
    rows, cols, n = rules
    tilts_seen = 0
    for game in range(200):
        rng = random.Random(f"m2-ccw-{rows}-{cols}-{n}-{game}")
        s = TiltState(rows, cols, n)
        g = [[0] * cols for _ in range(rows)]  # displayed CCW board (test-owned)
        mover = P1
        outcome = None
        game_tilts = 0
        for ply in range(1, rows * cols + 1):
            legal_d = [c for c in range(cols) if g[0][c] == 0]
            d = rng.choice(legal_d)
            c_int = mirror_action(cols, d)
            assert c_int in s.legal_actions()

            # --- displayed CCW step (independent model) ---
            g, _ = ref_drop(g, d, mover)
            disp_moves = None
            if mover in ref_fours(g):
                outcome = mover
            elif n > 0 and ply % n == 0:
                g, disp_moves = ref_compact(ref_rot_ccw(g))
                found = ref_fours(g)
                if len(found) == 2:
                    outcome = 0
                elif found:
                    outcome = found.pop()
            if outcome is None and all(v != 0 for row in g for v in row):
                outcome = 0

            # --- internal CW step ---
            s = s.play(c_int)

            # --- equivalence ---
            where = f"{rules} game {game} ply {ply}"
            # review nit: legal_mask() must agree with legal_actions() at every ply
            # (covers the mask across all 1000 games, not just the hand-built positions)
            assert [c for c in range(cols) if s.legal_mask()[c] == 1] == s.legal_actions(), where
            assert as_lists(mirror_board(s.board)) == g, where
            assert s.outcome == outcome, where
            assert s.ply == ply and s.to_move == (P1 if ply % 2 == 0 else P2), where
            if disp_moves is None:
                assert s.last_tilt is None, where
            else:
                assert s.last_tilt is not None, where
                assert norm_moves(mirror_moves(cols, s.last_tilt)) == disp_moves, where
                game_tilts += 1
            if outcome is not None:
                break
            mover = -mover
        assert s.is_terminal(), f"{rules} game {game} did not finish"
        assert outcome in (P1, P2, 0)
        # every game reaches its first tilt before any four is possible (>= ply 7)
        assert game_tilts > 0, f"{rules} game {game} saw no tilt"
        tilts_seen += game_tilts
    assert tilts_seen > 0


# --------------------------------------------------------------------------------------
# _dev/PROMISES.md items due by M2 (they exercise M0/M1 code; fair to pass today)
# --------------------------------------------------------------------------------------
def test_drop_lands_in_the_lowest_empty_cell_even_below_an_existing_piece():
    """PROMISES (from R8 / M1): target column [., ., X, .] top to bottom -> dropping O
    returns row 3 (the gap *below* the X), X stays at row 2, input unchanged."""
    b = B("""
    . . . .
    . . . .
    . X . .
    . . . X
    """)
    orig = b.copy()
    nb, row = drop(b, 1, P2)
    assert row == 3
    assert nb.dtype == np.int8
    assert nb[3, 1] == P2       # O landed in the bottom gap
    assert nb[2, 1] == P1       # the X did not move
    assert np.array_equal(nb[0], [0, 0, 0, 0])
    assert np.array_equal(nb[1], [0, 0, 0, 0])
    assert nb[3, 3] == P1       # unrelated cells untouched
    assert int(np.count_nonzero(nb)) == int(np.count_nonzero(orig)) + 1
    assert np.array_equal(b, orig)  # input unchanged


def test_copy_of_r3_terminal_state_keeps_outcome_and_isolates_last_tilt():
    """PROMISES (from R9 / M1): copy() of the R3 terminal state keeps outcome P1,
    terminal_value() == 1.0, legal_actions() == []; mutating the copy's last_tilt list
    leaves the original's unchanged."""
    start = B("""
    . . . . .
    . . . . .
    O . . . .
    O . . O .
    X X . X X
    """)
    s = TiltState.from_board(5, 5, 4, start)
    assert s.ply == 7 and s.to_move == P2
    s = s.play(4)  # ply 8 tilts; P1 gets the four
    assert s.is_terminal() and s.outcome == P1
    assert s.terminal_value() == 1.0
    assert s.last_tilt is not None and norm_moves(s.last_tilt) == [
        (1, 0, 2, 0), (0, 0, 1, 0), (0, 1, 2, 1), (0, 2, 4, 2)]

    c = s.copy()
    assert c is not s
    assert c.outcome == P1
    assert c.terminal_value() == 1.0
    assert c.legal_actions() == []
    np.testing.assert_array_equal(c.board, s.board)
    assert isinstance(c.last_tilt, list) and len(c.last_tilt) == 4

    # mutate the copy's last_tilt list in place
    c.last_tilt.append((9, 9, 9, 9))
    c.last_tilt[0] = (7, 7, 7, 7)
    del c.last_tilt[1]
    assert norm_moves(s.last_tilt) == [(1, 0, 2, 0), (0, 0, 1, 0), (0, 1, 2, 1), (0, 2, 4, 2)]
    assert s.outcome == P1 and s.terminal_value() == 1.0


def test_cell_conversion_helper_does_not_round_through_int():
    """PROMISES nit (from the M1 test review): the board->list conversion used by the
    milestone tests must keep cell values exactly; an int()-based as_lists would silently
    round a fractional cell. This file's as_lists uses .tolist() (see its docstring)."""
    ints = np.array([[1, -1, 0], [0, 1, -1]], dtype=np.int8)
    assert as_lists(ints) == [[1, -1, 0], [0, 1, -1]]
    frac = np.array([[1.5, -2.25]], dtype=np.float64)
    assert as_lists(frac) == [[1.5, -2.25]]  # .tolist() keeps it; int() would give [1, -2]
    assert as_lists(np.array([[True, False]]).astype(np.int8)) == [[1, 0]]
