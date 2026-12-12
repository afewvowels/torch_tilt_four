"""Deterministic rules fixtures for tests/fixtures/ (SPEC M4a).

    python scripts/make_fixtures.py        (from the repo root)

Writes games.json, settle.json and encode.json (sorted keys, indent 1, one
trailing newline) from the reference implementation in tiltaz.game plus
random.Random(1234), and search.json (M6a) from tiltaz.mcts with the
StubEvaluator: running the script twice gives byte-identical files, which
are committed and re-checked independently by tests/milestones/test_M4a.py
and test_M6a.py. Boards are flat row-major lists of length rows*cols.

Output paths resolve from this file's location, so the working directory
does not matter. `tiltaz` must be importable by the running interpreter:
the documented setup provides it (§2.1 editable install); see
_ensure_tiltaz below for the two fallbacks that keep a plain checkout and
the M4a grader's isolated-tree run working without sys.path hacks in the
common case.
"""

from __future__ import annotations

import json
import random
import site
import sys
from pathlib import Path

import numpy as np


def _ensure_tiltaz():
    """Make ``tiltaz`` importable when this script runs directly.

    The plain import works whenever the package is installed (§2.1) or is
    on ``PYTHONPATH``. Only if that import fails:

    * the checkout root next to this script (a plain clone, no install),
      inserted at the front of ``sys.path``;
    * the interpreter's own user site dir (``site.getusersitepackages()``),
      unless user site is switched off by flag, appended AFTER the checkout
      so a stale ``tiltaz`` in ``~/.local`` can never shadow it (R36).
      Venvs never put it on sys.path, and the read-only M4a grader still
      hands this script its package copy through a user base (see STATUS.md
      U16); remove this once that test no longer does.
    """
    try:
        import tiltaz  # noqa: F401
        return
    except ImportError:
        pass
    candidates = []
    checkout = Path(__file__).resolve().parents[1]
    if (checkout / "tiltaz").is_dir():
        candidates.append(str(checkout))
    if not sys.flags.no_user_site:
        candidates.append(site.getusersitepackages())
    for path in candidates:
        if path not in sys.path:
            if path == str(checkout):
                sys.path.insert(0, path)
            else:
                sys.path.append(path)
    import tiltaz  # noqa: F401  (ImportError propagates if still missing)


_ensure_tiltaz()

from tiltaz import runio  # noqa: E402
from tiltaz.mcts import MCTS, StubEvaluator  # noqa: E402
from tiltaz.game import (  # noqa: E402
    TiltState,
    drop,
    mirror_action,
    mirror_board,
    mirror_moves,
    rotate_cw,
    settle,
    tilt,
)

REPO = Path(__file__).resolve().parents[1]

SEED = 1234
GLYPHS = {".": 0, "X": 1, "O": -1}

# SPEC §2.3 reference cases R2-R6, verbatim: name -> (rows, cols, tilt_every,
# start board text top row first, the one prescribed move).
NAMED_GAMES = {
    "drop_win_on_tilt_ply": (4, 4, 4, ".... O... OX.. OXXX", 0),
    "tilt_wins_non_mover": (5, 5, 4, "..... ..... O.... O..O. XX.XX", 4),
    "tilt_double_four_draw": (5, 5, 4, "..... ..... ..... OO.O. XX.XX", 4),
    "tilt_wins_mover": (5, 5, 5, "..... ..... XX... OO..O XX.XO", 3),
    "full_board_draw": (4, 4, 0, "XOX. XOXO OXOX OXOX", 3),
}

# The post-drop boards of R1 (standalone) and of R3, R4 and R5 (their games'
# start plus the prescribed move dropped, before any tilt).
TILT_BOARDS = {
    "tilt_cw_basic": (4, 4, ".... .... ..X. OXOX"),
    "tilt_wins_non_mover": (5, 5, "..... ..... O.... O..OO XX.XX"),
    "tilt_double_four_draw": (5, 5, "..... ..... ..... OO.OO XX.XX"),
    "tilt_wins_mover": (5, 5, "..... ..... XX... OO.OO XX.XO"),
}

RANDOM_GAME_PRESETS = ((4, 4, 2), (6, 7, 0), (7, 7, 3), (7, 7, 4), (7, 7, 5))
RANDOM_GAMES_PER_PRESET = 10
RANDOM_TILTS = 10
SNAP_MIN_PLY, SNAP_MAX_PLY = 6, 24  # mid-game window for random settle boards
MIRROR_RULES = (7, 7, 4)
MIRROR_GAMES = 3


def _literal(text):
    """SPEC board text (top row first, '.' 'X' 'O') -> flat int list."""
    return [GLYPHS[ch] for ch in "".join(text.split())]


def _grid(text, rows, cols):
    flat = _literal(text)
    if len(flat) != rows * cols:
        raise ValueError(f"board text has {len(flat)} cells, expected {rows * cols}")
    return np.array(flat, dtype=np.int8).reshape(rows, cols)


def _flat(board):
    """numpy board -> flat row-major Python ints (JSON-safe)."""
    return [int(v) for row in board.tolist() for v in row]


def _moves_list(moves):
    """settle moves (tuples or None) -> JSON-safe lists or None."""
    return None if moves is None else [[int(x) for x in move] for move in moves]


def make_games():
    """games.json: R2-R6 by name, then seeded random full games per preset."""
    cases = []
    for name, (rows, cols, interval, start_text, action) in NAMED_GAMES.items():
        state = TiltState.from_board(rows, cols, interval, _grid(start_text, rows, cols))
        end = state.play(action)
        if end.outcome is None:
            raise RuntimeError(f"{name}: the reference game does not finish")
        cases.append({
            "name": name,
            "rows": rows,
            "cols": cols,
            "tilt_every": interval,
            "start_board": _literal(start_text),
            "start_ply": state.ply,
            "start_to_move": state.to_move,
            "moves": [action],
            "boards": [_flat(end.board)],
            "outcomes": [end.outcome],
            "tilted": [end.last_tilt is not None],
            "last_tilts": [_moves_list(end.last_tilt)],
            "terminal_value": float(end.outcome * end.to_move),
        })

    rng = random.Random(SEED)
    sequences = {}
    for rows, cols, interval in RANDOM_GAME_PRESETS:
        seen = sequences.setdefault((rows, cols, interval), set())
        for g in range(RANDOM_GAMES_PER_PRESET):
            state = TiltState(rows, cols, interval)
            moves, boards, outcomes, tilted, last_tilts = [], [], [], [], []
            while not state.is_terminal():
                column = rng.choice(state.legal_actions())
                state = state.play(column)
                moves.append(column)
                boards.append(_flat(state.board))
                outcomes.append(state.outcome)
                tilted.append(state.last_tilt is not None)
                last_tilts.append(_moves_list(state.last_tilt))
            sequence = tuple(moves)
            if sequence in seen:
                raise RuntimeError(f"duplicate random game for {(rows, cols, interval)}")
            seen.add(sequence)
            outcome = state.outcome
            if outcome is None:
                raise RuntimeError("random game did not terminate")
            cases.append({
                "name": f"{rows}x{cols}_tilt{interval}_{g + 1:02d}",
                "rows": rows,
                "cols": cols,
                "tilt_every": interval,
                "start_board": None,
                "start_ply": 0,
                "start_to_move": 1,
                "moves": moves,
                "boards": boards,
                "outcomes": outcomes,
                "tilted": tilted,
                "last_tilts": last_tilts,
                "terminal_value": float(outcome * state.to_move),
            })
    return cases


def _post_drop(name):
    """The board just after NAMED_GAMES[name]'s move is dropped (no tilt)."""
    rows, cols, _interval, start_text, action = NAMED_GAMES[name]
    board = _grid(start_text, rows, cols)
    pieces = int(np.count_nonzero(board))
    mover = 1 if pieces % 2 == 0 else -1
    dropped, _row = drop(board, action, mover)
    return dropped


def make_settle():
    """settle.json: R1, the post-drop tilts of R3-R5, stack_settle, randoms."""
    cases = []
    for name, (rows, cols, text) in TILT_BOARDS.items():
        if name in NAMED_GAMES:
            # Tie the fixture to the game: the literal must be the post-drop board.
            if _flat(_post_drop(name)) != _literal(text):
                raise RuntimeError(f"{name}: TILT_BOARDS text is not the post-drop board")
        board = _grid(text, rows, cols)
        rotated = rotate_cw(board)
        settled, moves = tilt(board)
        cases.append({
            "name": name,
            "kind": "tilt",
            "rows": rows,
            "cols": cols,
            "board": _flat(board),
            "rotated": _flat(rotated),
            "settled": _flat(settled),
            "moves": _moves_list(moves),
        })

    # stack_settle: three floating pieces with a gap in one column (6x7).
    stack = np.zeros((6, 7), dtype=np.int8)
    stack[1, 2] = 1
    stack[2, 2] = -1
    stack[4, 2] = 1
    stack[4, 5] = -1
    stack[5, 5] = 1
    occupied = [r for r in range(6) if stack[r, 2]]
    if len(occupied) != 3 or occupied[-1] >= 5 or occupied[-1] - occupied[0] <= 2:
        raise RuntimeError("stack_settle lost its floating-gap pattern")
    settled, moves = settle(stack)
    cases.append({
        "name": "stack_settle",
        "kind": "settle",
        "rows": 6,
        "cols": 7,
        "board": _flat(stack),
        "settled": _flat(settled),
        "moves": _moves_list(moves),
    })

    # Ten seeded random tilts of mid-game 7x7 boards (plain-play snapshots:
    # always compacted and four-free, never full).
    rng = random.Random(SEED)
    chosen, seen = [], set()
    attempts = 0
    while len(chosen) < RANDOM_TILTS:
        attempts += 1
        if attempts > 500:
            raise RuntimeError("could not collect enough distinct random tilt boards")
        state = TiltState(7, 7, 0)
        snapshots = []
        while not state.is_terminal() and state.ply < SNAP_MAX_PLY:
            state = state.play(rng.choice(state.legal_actions()))
            if SNAP_MIN_PLY <= state.ply <= SNAP_MAX_PLY and not state.is_terminal():
                snapshots.append(tuple(_flat(state.board)))
        fresh = [board for board in snapshots if board not in seen]
        if fresh:
            board = rng.choice(fresh)
            seen.add(board)
            chosen.append(board)
    for i, flat in enumerate(chosen):
        board = np.array(flat, dtype=np.int8).reshape(7, 7)
        rotated = rotate_cw(board)
        settled, moves = tilt(board)
        cases.append({
            "name": f"random_tilt_{i + 1:02d}",
            "kind": "tilt",
            "rows": 7,
            "cols": 7,
            "board": _flat(board),
            "rotated": _flat(rotated),
            "settled": _flat(settled),
            "moves": _moves_list(moves),
        })
    return cases


def _encode_entry(name, rows, cols, interval, state):
    planes = state.encode()
    return {
        "name": name,
        "kind": "encode",
        "rows": rows,
        "cols": cols,
        "tilt_every": interval,
        "moves": [int(c) for c in state.moves],
        "to_move": int(state.to_move),
        "plies_until_tilt": state.plies_until_tilt(),
        "planes": [float(v) for plane in planes.tolist() for row in plane for v in row],
        "legal_mask": [int(v) for v in state.legal_mask().tolist()],
    }


def _live_position(rng, rows, cols, interval, target_ply):
    """A live state at exactly `target_ply` plies of seeded random play."""
    for _attempt in range(200):
        state = TiltState(rows, cols, interval)
        while state.ply < target_ply and not state.is_terminal():
            state = state.play(rng.choice(state.legal_actions()))
        if state.ply == target_ply and not state.is_terminal():
            return state
    raise RuntimeError(f"no live position at ply {target_ply}")


def make_encode():
    """encode.json: classic positions, tilt phases on 7x7, and mirror games."""
    rng = random.Random(SEED)
    cases = []

    # 6x7, tilt off: an opening, a full column and a finished game.
    cases.append(_encode_entry("classic_opening", 6, 7, 0,
                               _live_position(rng, 6, 7, 0, 8)))
    full = TiltState.from_moves(6, 7, 0, [0, 0, 0, 0, 0, 0])
    if full.is_terminal() or full.legal_mask()[0] != 0 or not full.legal_mask().any():
        raise RuntimeError("full_column: expected one closed column, game still on")
    cases.append(_encode_entry("full_column", 6, 7, 0, full))
    finish = TiltState.from_moves(6, 7, 0, [0, 1, 0, 1, 0, 1, 0])
    if not finish.is_terminal():
        raise RuntimeError("classic_finish: the vertical four does not finish")
    cases.append(_encode_entry("classic_finish", 6, 7, 0, finish))

    # 7x7 with intervals 3, 4 and 5: one position one ply before a tilt
    # (plies_until_tilt == 1) and one right after it. The two plies differ in
    # parity, so each interval sees both P1 and P2 to move.
    movers = {interval: set() for interval in (3, 4, 5)}
    for interval in (3, 4, 5):
        before = _live_position(rng, 7, 7, interval, interval - 1)
        if before.is_terminal() or before.plies_until_tilt() != 1:
            raise RuntimeError(f"tilt{interval}: the pre-tilt snapshot is wrong")
        cases.append(_encode_entry(f"tilt{interval}_before", 7, 7, interval, before))
        after = _live_position(rng, 7, 7, interval, interval)
        if after.last_tilt is None:
            raise RuntimeError(f"tilt{interval}: ply {interval} did not tilt")
        cases.append(_encode_entry(f"tilt{interval}_after", 7, 7, interval, after))
        movers[interval].add(before.to_move)
        movers[interval].add(after.to_move)
    for interval, side in movers.items():
        if side != {1, -1}:
            raise RuntimeError(f"tilt{interval}: need both players to move")

    # Three seeded games shown mirrored (the CCW view of internal CW games).
    internals, mirrored_fall = set(), False
    attempts = 0
    while len(internals) < MIRROR_GAMES:
        attempts += 1
        if attempts > 500:
            raise RuntimeError("could not generate enough distinct mirror games")
        rows, cols, interval = MIRROR_RULES
        length = rng.randint(5, 12)
        state = TiltState(rows, cols, interval)
        internal = []
        while state.ply < length and not state.is_terminal():
            column = rng.choice(state.legal_actions())
            state = state.play(column)
            internal.append(column)
        if state.ply < 5 or tuple(internal) in internals:
            continue  # ended before the first tilt ply, or a duplicate
        internals.add(tuple(internal))
        replay = TiltState(rows, cols, interval)
        display_boards, display_settle = [], []
        for column in internal:
            replay = replay.play(column)
            display_boards.append(_flat(mirror_board(replay.board)))
            if replay.last_tilt is None:
                display_settle.append(None)
            else:
                mirrored = mirror_moves(cols, replay.last_tilt)
                display_settle.append([[int(x) for x in move] for move in mirrored])
                mirrored_fall = True
        cases.append({
            "name": f"mirror_ccw_{len(internals):02d}",
            "kind": "mirror",
            "rows": rows,
            "cols": cols,
            "tilt_every": interval,
            "display_moves": [mirror_action(cols, c) for c in internal],
            "internal_moves": [mirror_action(cols, mirror_action(cols, c)) for c in internal],
            "display_boards": display_boards,
            "display_settle": display_settle,
        })
    if not mirrored_fall:
        raise RuntimeError("no mirror game contains a tilt")
    return cases


# search.json (M6a): (name, rows, cols, tilt_every, start text or None,
# moves from that start, sims, c_puct). Fixed lists, no RNG: the search with
# StubEvaluator and no noise is deterministic.
SEARCH_CASES = (
    ("4x4_tilt3_empty_s1", 4, 4, 3, None, [], 1, 1.5),
    ("4x4_tilt3_empty_s8", 4, 4, 3, None, [], 8, 1.5),
    ("4x4_tilt3_tilt_next_s64", 4, 4, 3, None, [1, 2], 64, 1.5),
    ("6x7_classic_empty_s8", 6, 7, 0, None, [], 8, 1.5),
    ("6x7_classic_full_column_s64", 6, 7, 0, None, [0, 0, 0, 0, 0, 0, 3], 64, 1.5),
    ("7x7_tilt4_empty_s1", 7, 7, 4, None, [], 1, 1.5),
    ("7x7_tilt4_tilt_next_s64", 7, 7, 4, None, [3, 3, 2], 64, 1.5),
    ("7x7_tilt4_midgame_s64_cpuct3", 7, 7, 4, None, [3, 2, 4, 3, 1, 5, 3], 64, 3.0),
) + tuple(
    (f"{name}_start_s{sims}", rows, cols, interval, text, [], sims, 1.5)
    for name in ("drop_win_on_tilt_ply", "tilt_wins_non_mover",
                 "tilt_double_four_draw", "tilt_wins_mover")
    for (rows, cols, interval, text, _action) in [NAMED_GAMES[name]]
    for sims in (8, 64)
)


def make_search():
    """search.json: serial StubEvaluator searches (no noise, leaf_batch 1) on
    plain starts and on the R2-R5 starts, whose searches reach terminal
    leaves right after a tilt."""
    cases = []
    for name, rows, cols, interval, text, moves, sims, c_puct in SEARCH_CASES:
        if text is None:
            state = TiltState(rows, cols, interval)
        else:
            state = TiltState.from_board(rows, cols, interval, _grid(text, rows, cols))
        for column in moves:
            state = state.play(column)
        if state.is_terminal():
            raise RuntimeError(f"{name}: the search position is terminal")
        result = MCTS(StubEvaluator(), c_puct=c_puct, leaf_batch=1).search(
            state, sims, add_noise=False)
        cases.append({
            "name": name,
            "rows": rows,
            "cols": cols,
            "tilt_every": interval,
            "start_board": None if text is None else _literal(text),
            "moves": list(moves),
            "sims": sims,
            "c_puct": c_puct,
            "visits": [float(v) for v in result.visits.tolist()],
            "q": float(result.q),
        })
    return cases


def _document_bytes(document):
    return (json.dumps(document, sort_keys=True, indent=1) + "\n").encode("utf-8")


MAKERS = (
    ("games.json", make_games),
    ("settle.json", make_settle),
    ("encode.json", make_encode),
    ("search.json", make_search),
)


def main():
    out_dir = REPO / "tests" / "fixtures"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, make in MAKERS:
        document = make()
        path = out_dir / name
        runio.atomic_write_bytes(path, _document_bytes(document))
        print(f"make_fixtures: wrote {path} ({len(document)} cases)", file=sys.stderr)


if __name__ == "__main__":
    main()
