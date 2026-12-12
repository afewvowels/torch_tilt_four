"""Generate a held-out set from the exact solver (M14).

    python scripts/make_heldout.py --rows 4 --cols 4 --tilt 0 \
        --count 200 --seed 7 --out tests/fixtures/heldout_4x4_t0.json

One deterministic stream (`random.Random(seed)`) of positions from uniformly
random play: each candidate draws a target piece count uniformly from 4 to
rows*cols - 4 (inclusive) and is stopped there; a candidate whose game ends
first is discarded. A candidate whose board was already seen is dropped
before solving; the rest are kept when they are non-terminal and their legal
`move_values` are not all equal. The stream stops at exactly `count` kept
positions, so the `--count 100` output is exactly the first 100 kept
positions of the `--count 200` output for the same seed.

The document is the M5a held-out format with "source": "tiltaz.solver": kept
position i goes to `select` when i is even, else to `gate`, and `scores` is
`move_values` (null for full columns). Boards are at most MAX_CELLS cells,
the exact solver's limit.
"""

import argparse
import json
import random
import sys

from tiltaz import runio
from tiltaz.game import TiltState, check_rules
from tiltaz.solver import MAX_CELLS, move_values

SOURCE = "tiltaz.solver"
MIN_PLY = 4
# The candidate stream is endless, but the board space is finite: once no new
# board has been seen for this many candidates in a row, every remaining
# candidate is a duplicate and no larger count is reachable.
_STALL_LIMIT = 100_000


def candidates(rows, cols, tilt, seed):
    """Endless deterministic stream of non-terminal states from random play.

    Each candidate: a fresh game, a target piece count drawn uniformly from
    [MIN_PLY, rows*cols - 4] (both ends inclusive), then uniformly random
    legal moves until the target is reached or the game ends. Only
    non-terminal states are yielded; the draws per candidate are exactly the
    BRIEF M14 stream, so the kept sequence does not depend on `count`.
    """
    check_rules(rows, cols, tilt)
    if rows * cols > MAX_CELLS:
        raise ValueError(
            f"the exact solver supports boards of at most {MAX_CELLS} cells, "
            f"got {rows}x{cols} = {rows * cols}"
        )
    rng = random.Random(seed)
    while True:
        state = TiltState(rows, cols, tilt)
        target = rng.randint(MIN_PLY, rows * cols - 4)
        for _ in range(target):
            if state.is_terminal():
                break
            state = state.play(rng.choice(state.legal_actions()))
        if not state.is_terminal():
            yield state


def collect(rows, cols, tilt, count, seed) -> list:
    """The first `count` kept positions, as {"moves", "scores"} dicts.

    A candidate whose board was already seen is dropped before solving (its
    board counts as seen even when its scores are all equal and it is not
    kept); the rest are kept when non-terminal and their legal `move_values`
    are not all equal. ValueError for a bad rules/count; RuntimeError when
    the board space is exhausted before `count` positions are kept.
    """
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise ValueError(f"count must be an int >= 1, got {count!r}")
    stream = candidates(rows, cols, tilt, seed)
    kept = []
    seen = set()
    stale = 0
    while len(kept) < count:
        state = next(stream)
        key = state.key()
        if key in seen:
            stale += 1
            if stale >= _STALL_LIMIT:
                raise RuntimeError(
                    f"the candidate stream is exhausted: {len(seen)} distinct boards "
                    f"seen, kept {len(kept)} of {count}"
                )
            continue
        seen.add(key)
        stale = 0
        scores = move_values(state)
        if len({score for score in scores if score is not None}) > 1:
            kept.append({"moves": list(state.moves), "scores": scores})
    return kept


def heldout_document(positions, rows, cols, tilt) -> dict:
    """The M5a held-out document: kept position i goes to `select` if i is
    even, else to `gate`."""
    return {
        "rows": rows,
        "cols": cols,
        "tilt_every": tilt,
        "source": SOURCE,
        "select": positions[0::2],
        "gate": positions[1::2],
    }


def document_bytes(doc) -> bytes:
    """The committed-file form: sorted keys, indent 1, trailing newline."""
    return (json.dumps(doc, sort_keys=True, indent=1) + "\n").encode("utf-8")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--rows", type=int, required=True)
    p.add_argument("--cols", type=int, required=True)
    p.add_argument("--tilt", type=int, required=True, help="tilt_every: 0 or 2..8")
    p.add_argument("--count", type=int, required=True, help="kept positions; the stream stops here")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--out", required=True, help="output JSON path")
    args = p.parse_args(argv)
    try:
        check_rules(args.rows, args.cols, args.tilt)
    except ValueError as exc:
        p.error(str(exc))
    if args.count < 1:
        p.error("--count must be >= 1")
    if args.rows * args.cols > MAX_CELLS:
        p.error(f"the exact solver supports at most {MAX_CELLS} cells, got {args.rows}x{args.cols}")
    return args


def main(argv=None):
    args = parse_args(argv)
    positions = collect(args.rows, args.cols, args.tilt, args.count, args.seed)
    doc = heldout_document(positions, args.rows, args.cols, args.tilt)
    runio.atomic_write_bytes(args.out, document_bytes(doc))
    print(f"make_heldout: kept {len(positions)} positions, writing {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()