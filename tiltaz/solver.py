"""Exact solver for tiny boards (M3, SPEC §2.2 / BRIEF M3).

Ground truth for training: `solve(state)` is the game-theoretic value for the
side to move under perfect play (1 win, 0 draw, -1 loss), by memoised negamax
over `TiltState.play`. Only boards of at most MAX_CELLS cells are supported
(plain Python search; bigger boards are the Pons solver's job, M5a/M5b).

The memo is a module-level dict keyed by `state.key()` -- exact, because ply,
side to move and tilt phase all follow from the board -- and holds
non-terminal states only. `clear_cache()` empties it. Nothing here mutates a
state: every transition goes through `TiltState.play`, which returns a new
state.
"""

from __future__ import annotations

MAX_CELLS = 20

# state.key() -> value for the side to move; non-terminal states only.
_CACHE: dict = {}


def _check_cells(state) -> None:
    """ValueError unless the board has at most MAX_CELLS cells."""
    cells = state.rows * state.cols
    if cells > MAX_CELLS:
        raise ValueError(
            f"exact solver supports boards of at most {MAX_CELLS} cells, "
            f"got {state.rows}x{state.cols} = {cells}"
        )


def _child_value(child) -> int:
    """Value for the side to move of `child`, computed from `child` itself."""
    if child.is_terminal():
        return int(child.terminal_value())
    return solve(child)


def solve(state) -> int:
    """Value for the side to move under perfect play: 1 win, 0 draw, -1 loss.

    Negamax over the legal columns: the value of a move is the negation of the
    child's value, a terminal child giving its `terminal_value()` directly.
    Returns the maximum and stops early on a 1. Memoised in a module-level
    dict keyed by `state.key()` (non-terminal states only); a terminal state
    returns `int(terminal_value())` without being cached. ValueError if the
    board has more than MAX_CELLS cells.
    """
    _check_cells(state)
    if state.is_terminal():
        return int(state.terminal_value())
    key = state.key()
    if key in _CACHE:
        return _CACHE[key]
    best = None
    for c in state.legal_actions():
        value = -_child_value(state.play(c))
        if best is None or value > best:
            best = value
        if best == 1:
            break
    if best is None:  # unreachable: a non-terminal state always has a legal column
        raise AssertionError("unreachable: non-terminal state with no legal column")
    _CACHE[key] = best
    return best


def move_values(state) -> list:
    """One entry per column: the value for the side to move, None if full.

    Length `cols`; entry `c` is the value of playing column `c` for the side
    to move (the negation of the child's value), or None when column `c` is
    full (every entry is None for a finished game). Fills the same memo as
    `solve`. ValueError if the board has more than MAX_CELLS cells.
    """
    _check_cells(state)
    values: list = [None] * state.cols
    for c in state.legal_actions():
        values[c] = -_child_value(state.play(c))
    return values


def best_actions(state) -> list[int]:
    """The columns with the maximum value, ascending ([] if the game is over).

    The maximum is `solve(state)` for a finished game excluded; every entry
    of `move_values(state)` that attains it is included, in ascending column
    order. ValueError if the board has more than MAX_CELLS cells.
    """
    _check_cells(state)
    values = move_values(state)
    best = None
    for v in values:
        if v is not None and (best is None or v > best):
            best = v
    if best is None:
        return []
    return [c for c, v in enumerate(values) if v == best]


def clear_cache() -> None:
    """Empty the memoisation dict."""
    _CACHE.clear()