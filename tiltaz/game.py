"""Tilt Four rules (SPEC §2.3). Python is the reference; the JS port mirrors this.

Board `board[r][c]`: r = row from the top of the screen, c = column from the
left, np.int8 shape (rows, cols). Gravity always points down (higher r) until
a tilt: every `tilt_every` plies the board turns 90 degrees clockwise
(`rotate_cw`) and every piece falls in the new direction of gravity (`settle`).

P1 = 1 moves first, P2 = -1, EMPTY = 0. An action is a column 0..cols-1; the
policy and mask vectors have length cols. The rules only know CW: a CCW game
is the same internal game shown mirrored (mirroring lives in M2 and the UI).

Pure functions (`drop`, `rotate_cw`, `settle`, `tilt`, `fours`) never modify
their input; `TiltState.play` returns a new state and leaves the old one alone.
"""

from __future__ import annotations

import numpy as np

P1 = 1
P2 = -1
EMPTY = 0

MIN_SIZE = 4
MAX_SIZE = 9
MAX_INTERVAL = 8
N_PLANES = 4  # encoding planes; the encoding itself comes in M2.


def _check_dim(name, v):
    if isinstance(v, bool) or not isinstance(v, (int, np.integer)):
        raise ValueError(f"{name} must be an int, got {v!r}")
    if not (MIN_SIZE <= v <= MAX_SIZE):
        raise ValueError(f"{name} must be in [{MIN_SIZE}, {MAX_SIZE}], got {v!r}")
    return int(v)


def check_rules(rows, cols, tilt_every):
    """Validate a rules tuple; every failure is a ValueError naming the argument.

    rows and cols are ints in [MIN_SIZE, MAX_SIZE]; tilt_every is 0 (tilt off)
    or an int in [2, MAX_INTERVAL]; tilt on requires a square board.
    """
    rows = _check_dim("rows", rows)
    cols = _check_dim("cols", cols)
    if isinstance(tilt_every, bool) or not isinstance(tilt_every, (int, np.integer)):
        raise ValueError(f"tilt_every must be an int, got {tilt_every!r}")
    if tilt_every != 0 and not (2 <= tilt_every <= MAX_INTERVAL):
        raise ValueError(f"tilt_every must be 0 or in [2, {MAX_INTERVAL}], got {tilt_every!r}")
    if tilt_every != 0 and rows != cols:
        raise ValueError(
            f"tilt_every > 0 requires a square board (rows == cols), got rows={rows}, cols={cols}"
        )


def drop(board, c, player):
    """Place `player`'s piece in the lowest empty cell of column `c`.

    Returns (new_board, row); the input board is never modified. ValueError if
    the column is full (`board[0][c] != 0`) or out of range.
    """
    if isinstance(c, bool) or not isinstance(c, (int, np.integer)):
        raise ValueError(f"column must be an int, got {c!r}")
    c = int(c)
    rows, cols = board.shape
    if not (0 <= c < cols):
        raise ValueError(f"column out of range for cols={cols}: {c!r}")
    if player not in (P1, P2):
        raise ValueError(f"player must be P1 or P2, got {player!r}")
    if board[0, c] != EMPTY:
        raise ValueError(f"column {c} is full")
    new = board.copy()
    for r in range(rows - 1, -1, -1):
        if new[r, c] == EMPTY:
            new[r, c] = player
            return new, r
    raise AssertionError("unreachable: the top cell of column c is empty")


def rotate_cw(board):
    """90 degrees clockwise: new[r][c] = old[rows-1-c][r], i.e. the bottom row
    becomes the left column, read top to bottom. Result shape is (cols, rows).
    """
    return np.rot90(board, k=-1).copy()


def settle(board):
    """Compact every column downward, keeping each column's top-to-bottom order.

    Returns (new_board, moves); moves lists (from_r, from_c, to_r, to_c) only
    for pieces whose row changes, ordered by column ascending, then by from_r
    descending (lowest piece first). `from` is in the grid passed in, `to` in
    the settled grid. Works on any board, floating pieces included; the input
    is never modified.
    """
    rows, cols = board.shape
    new = np.zeros_like(board)
    moves = []
    for c in range(cols):
        target = rows - 1
        for r in range(rows - 1, -1, -1):
            v = board[r, c]
            if v != EMPTY:
                new[target, c] = v
                if target != r:
                    moves.append((r, c, target, c))
                target -= 1
    return new, moves


def tilt(board):
    """One tilt: settle(rotate_cw(board)). Returns (new_board, settle_moves)."""
    return settle(rotate_cw(board))


def fours(board) -> set:
    """The set of players ({} , {P1}, {P2} or {P1, P2}) with 4 or more
    same-colour pieces in a line: horizontal, vertical or diagonal.
    """
    rows, cols = board.shape
    found = set()
    for r in range(rows):
        for c in range(cols):
            p = board[r, c]
            if p == EMPTY:
                continue
            for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
                rr, cc = r + 3 * dr, c + 3 * dc
                if not (0 <= rr < rows and 0 <= cc < cols):
                    continue
                if all(board[r + dr * k, c + dc * k] == p for k in (1, 2, 3)):
                    found.add(int(p))
    return found


class TiltState:
    """One position of a Tilt Four game. Immutable under `play`: it returns a
    new state and leaves this one unchanged.
    """

    def __init__(self, rows: int = 7, cols: int = 7, tilt_every: int = 0):
        check_rules(rows, cols, tilt_every)
        self.rows = int(rows)
        self.cols = int(cols)
        self.tilt_every = int(tilt_every)
        self.board = np.zeros((self.rows, self.cols), dtype=np.int8)
        self.to_move = P1
        self.ply = 0
        self.moves: list[int] = []
        self.outcome = None  # None while the game is on, else P1, P2 or 0 (draw)
        self.last_tilt = None  # None, or the settle-move list of the last tilt

    @classmethod
    def from_board(cls, rows, cols, tilt_every, board):
        """Build a state from a position.

        ValueError unless `board` is 2-D with shape (rows, cols), its values are
        in {-1, 0, 1}, no piece has an empty cell below it, count(P1) - count(P2)
        is 0 or 1, `fours(board)` is empty and the board isn't full. The board
        is copied; `ply` is the piece count and `to_move` follows from it.
        """
        check_rules(rows, cols, tilt_every)
        arr = np.asarray(board)
        if arr.ndim != 2 or arr.shape != (rows, cols):
            raise ValueError(
                f"board must be a 2-D array of shape {(rows, cols)}, got ndim={arr.ndim}, shape={arr.shape}"
            )
        if not np.isin(arr, (P2, EMPTY, P1)).all():
            raise ValueError("board values must be in {-1, 0, 1}")
        board = arr.astype(np.int8)  # copies: the caller's array is never aliased
        n1 = int(np.count_nonzero(board == P1))
        n2 = int(np.count_nonzero(board == P2))
        if np.any((board[:-1] != EMPTY) & (board[1:] == EMPTY)):
            raise ValueError("board has a floating piece")
        if n1 - n2 not in (0, 1):
            raise ValueError(f"count(P1) - count(P2) must be 0 or 1, got {n1 - n2}")
        if fours(board):
            raise ValueError("board already contains a four")
        if n1 + n2 == rows * cols:
            raise ValueError("board is full")
        s = cls(rows, cols, tilt_every)
        s.board = board
        s.ply = n1 + n2
        s.to_move = P1 if s.ply % 2 == 0 else P2
        return s

    @classmethod
    def from_moves(cls, rows, cols, tilt_every, moves):
        """Replay `moves` (columns) from the empty board. ValueError for any
        illegal move, exactly the errors `play` raises.
        """
        check_rules(rows, cols, tilt_every)
        s = cls(rows, cols, tilt_every)
        for c in moves:
            s = s.play(c)
        return s

    def legal_actions(self) -> list[int]:
        """Ascending non-full columns; [] when the game is over."""
        if self.is_terminal():
            return []
        return [c for c in range(self.cols) if self.board[0, c] == EMPTY]

    def play(self, c):
        """Play column `c`; returns a new state (this one is unchanged).

        §2.3 ply order: (1) drop the piece; (2) if the mover has a four, the
        mover wins and no tilt happens, even on a tilt ply; (3) else if this
        ply tilts, tilt and check the settled board: both players -> draw,
        one -> that player (even if it isn't the mover); (4) else a full board
        is a draw; (5) the side to move always flips. ValueError on an illegal
        column or a finished game.
        """
        if self.is_terminal():
            raise ValueError("game is over")
        if isinstance(c, bool) or not isinstance(c, (int, np.integer)):
            raise ValueError(f"column must be an int, got {c!r}")
        c = int(c)
        if not (0 <= c < self.cols):
            raise ValueError(f"column out of range for cols={self.cols}: {c!r}")
        if self.board[0, c] != EMPTY:
            raise ValueError(f"column {c} is full")
        new = self.copy()
        mover = self.to_move
        new.board, _row = drop(self.board, c, mover)
        new.ply += 1
        new.moves.append(c)
        new.last_tilt = None
        if mover in fours(new.board):
            new.outcome = mover
        elif self.tilt_every > 0 and new.ply % self.tilt_every == 0:
            new.board, new.last_tilt = tilt(new.board)
            found = fours(new.board)
            if len(found) == 2:
                new.outcome = 0
            elif found:
                new.outcome = found.pop()
        if new.outcome is None and not new.legal_actions():
            new.outcome = 0
        new.to_move = -mover
        return new

    def plies_until_tilt(self) -> int:
        """1 means the next move triggers a tilt; 0 when tilt is off."""
        if self.tilt_every <= 0:
            return 0
        return self.tilt_every - (self.ply % self.tilt_every)

    def is_terminal(self) -> bool:
        return self.outcome is not None

    def terminal_value(self):
        """From the new side to move's perspective: 0.0 draw, +1.0 if `outcome`
        is the side to move, -1.0 if the player who just moved won; None while
        the game is on.
        """
        if not self.is_terminal():
            return None
        if self.outcome == 0:
            return 0.0
        return 1.0 if self.outcome == self.to_move else -1.0

    def copy(self) -> "TiltState":
        new = TiltState(self.rows, self.cols, self.tilt_every)
        new.board = self.board.copy()
        new.to_move = self.to_move
        new.ply = self.ply
        new.moves = list(self.moves)
        new.outcome = self.outcome
        new.last_tilt = None if self.last_tilt is None else list(self.last_tilt)
        return new

    def key(self):
        """Exact cache key: ply, side to move and tilt phase follow from the board."""
        return (self.rows, self.cols, self.tilt_every, self.board.tobytes())

    def without_tilt(self) -> "TiltState":
        """A copy with tilt off (tilt_every = 0), same board/ply/moves.
        ValueError if the game is over.
        """
        if self.is_terminal():
            raise ValueError("cannot turn tilt off on a finished game")
        new = self.copy()
        new.tilt_every = 0
        return new

    def to_text(self) -> str:
        """One line per row (top first), cells '.', 'X' (P1) and 'O' (P2)
        separated by single spaces.
        """
        glyphs = {EMPTY: ".", P1: "X", P2: "O"}
        return "\n".join(" ".join(glyphs[int(v)] for v in row) for row in self.board)