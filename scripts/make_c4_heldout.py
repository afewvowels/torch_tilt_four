"""Sample classic 6x7 positions and label them with Pons' solver (held-out format).

    python scripts/make_c4_heldout.py --solver PATH --commit HASH \
        --count 1000 --seed 11 --out tests/fixtures/c4_heldout.json [--batch 50]
"""

import argparse
import json
import random
import re
import sys
import time

from tiltaz import runio
from tiltaz.c4solver import PonsSolver
from tiltaz.game import TiltState, drop, fours

ROWS, COLS, TILT_EVERY = 6, 7, 0
MIN_PLY, MAX_PLY = 8, 30
HEURISTIC_P = 0.8
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


def heuristic_move(state, rng):
    """Lowest immediately winning column; else the lowest column where the
    opponent would win immediately (a block); else a uniform random legal column.
    """
    legal = state.legal_actions()
    if not legal:
        raise ValueError("no legal moves: the game is over")
    mover = state.to_move
    for c in legal:
        if state.play(c).outcome == mover:
            return c
    opponent = -mover
    for c in legal:
        board, _row = drop(state.board, c, opponent)
        if opponent in fours(board):
            return c
    return rng.choice(legal)


def candidates(seed):
    """Endless stream of non-terminal 6x7 (tilt off) states with 8-30 pieces."""
    rng = random.Random(seed)
    while True:
        target = rng.randint(MIN_PLY, MAX_PLY)
        state = TiltState(ROWS, COLS, TILT_EVERY)
        while state.ply < target and not state.is_terminal():
            if rng.random() < HEURISTIC_P:
                c = heuristic_move(state, rng)
            else:
                c = rng.choice(state.legal_actions())
            state = state.play(c)
        if not state.is_terminal():
            yield state


def _as_state(candidate):
    if isinstance(candidate, TiltState):
        return candidate
    return TiltState.from_moves(ROWS, COLS, TILT_EVERY, list(candidate))


def _check_scores(moves, state, scores):
    if not isinstance(scores, (list, tuple)) or len(scores) != COLS:
        raise RuntimeError(f"solver returned {scores!r} for {moves}: expected {COLS} scores")
    legal = set(state.legal_actions())
    for c, s in enumerate(scores):
        if (s is None) == (c in legal):
            raise RuntimeError(
                f"solver scores {scores!r} for {moves}: None must appear exactly on full columns"
            )


def collect(solve_fn, count, seed, batch=50) -> list:
    """The first `count` kept positions of `candidates(seed)`, as
    `{"moves", "scores"}` dicts in stream order.

    A candidate whose board was already seen is dropped before labelling; the
    rest are labelled `batch` at a time with `solve_fn(move_lists)`, and those
    whose legal scores are all equal are dropped.
    """
    if count < 0 or batch < 1:
        raise ValueError(f"need count >= 0 and batch >= 1, got count={count}, batch={batch}")
    kept = []
    seen = set()
    stream = candidates(seed)
    exhausted = False
    while len(kept) < count and not exhausted:
        pending = []
        while len(pending) < batch:
            try:
                state = _as_state(next(stream))
            except StopIteration:
                exhausted = True
                break
            key = state.board.tobytes()
            if key in seen:
                continue
            seen.add(key)
            pending.append(state)
        if not pending:
            break
        move_lists = [list(s.moves) for s in pending]
        labels = solve_fn([list(m) for m in move_lists])
        if len(labels) != len(pending):
            raise RuntimeError(f"solver returned {len(labels)} results for {len(pending)} positions")
        for state, moves, scores in zip(pending, move_lists, labels):
            scores = list(scores)
            _check_scores(moves, state, scores)
            legal_scores = {s for s in scores if s is not None}
            if len(legal_scores) <= 1:
                continue
            kept.append({"moves": moves, "scores": scores})
            if len(kept) == count:
                break
    if len(kept) < count:
        raise RuntimeError(f"candidate stream ended after {len(kept)} of {count} positions")
    return kept


def heldout_document(positions, commit) -> dict:
    """The held-out format: kept position i goes to `select` if i is even, else `gate`."""
    return {
        "rows": ROWS,
        "cols": COLS,
        "tilt_every": TILT_EVERY,
        "source": f"pons@{commit}",
        "select": positions[0::2],
        "gate": positions[1::2],
    }


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--solver", required=True, help="path to Pons' c4solver binary")
    p.add_argument("--commit", required=True, help="the solver's 40-hex git commit")
    p.add_argument("--count", type=int, default=1000)
    p.add_argument("--seed", type=int, default=11)
    p.add_argument("--batch", type=int, default=50)
    p.add_argument("--out", default="tests/fixtures/c4_heldout.json")
    args = p.parse_args(argv)
    if not COMMIT_RE.match(args.commit):
        p.error(f"--commit must be 40 lowercase hex chars, got {args.commit!r}")
    if args.count < 1 or args.batch < 1:
        p.error("--count and --batch must be >= 1")
    return args


def main(argv=None):
    args = parse_args(argv)
    solver = PonsSolver(args.solver)
    start = time.monotonic()
    labelled = kept = 0

    def solve_with_progress(move_lists):
        # One stderr line per batch (stdout stays empty), so a long run can be judged.
        # `kept` mirrors collect's rule (legal scores not all equal), capped at the target.
        nonlocal labelled, kept
        out = solver.analyze_many(move_lists)
        labelled += len(move_lists)
        kept += sum(len({s for s in scores if s is not None}) > 1 for scores in out)
        print(
            f"make_c4_heldout: labelled {labelled}, kept {min(kept, args.count)}/{args.count}, "
            f"{time.monotonic() - start:.1f} s elapsed",
            file=sys.stderr, flush=True,
        )
        return out

    positions = collect(solve_with_progress, args.count, args.seed, batch=args.batch)
    print(f"make_c4_heldout: kept {len(positions)} positions, writing {args.out}", file=sys.stderr, flush=True)
    doc = heldout_document(positions, args.commit)
    data = (json.dumps(doc, sort_keys=True, indent=1) + "\n").encode("utf-8")
    runio.atomic_write_bytes(args.out, data)


if __name__ == "__main__":
    main()
