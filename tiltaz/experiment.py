"""Interval experiment tool (SPEC M9).

Network-free experiments on the tilt rules, built on the M8 arena:

- `sweep(size, intervals, sims, openings, seed, jobs=1)`: rollout player vs
  itself per tilt interval — interval 0 always first, as the reference — and
  one summary dict per interval: win rates, mean plies and the split of the
  tilt-decided games (won by the player who triggered the tilt, won by the
  other player, double-four draws). Rates are fractions of all games.
- `aware_vs_blind(size, interval, sims, openings, seed, jobs=1)`: an aware
  rollout player (searches the real state) vs a blind one (searches
  `state.without_tilt()`) at the same sims; the aware player is `a`, so it is
  P1 on even games, and draws count as half a point.
- `play_cli(size, interval, direction="cw", sims=400, human=1, seed=0,
  input_fn=input, print_fn=print)`: a text game against a rollout MCTS. The
  internal game is always CW; for `ccw` the displayed board is
  `mirror_board(state.board)` and a displayed column `d` (1..size) plays the
  internal column `size - d`. Before each human move it prints the displayed
  board, a header of displayed column numbers and `Tilt in k moves` /
  `Tilt after this move`; a ply that tilts prints `TILT!`, the board right
  after the drop, then the settled board. Returns the outcome, or None when
  the human quits with `q`.
- CLI: `python -m tiltaz.experiment sweep|blind|play ...`. `sweep` and
  `blind` print a markdown table and write the JSON atomically (through
  `runio`).

Board format convention (fixed here, for the M10 tests to pin): a board line
is exactly `size` cells from `.`, `X` (P1) and `O` (P2), separated by single
spaces; the column header line holds the displayed numbers 1..size.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from tiltaz import runio
from tiltaz.arena import Player, RolloutEvaluator, make_openings, run_match
from tiltaz.game import (
    EMPTY,
    MAX_INTERVAL,
    P1,
    P2,
    TiltState,
    drop,
    mirror_action,
    mirror_board,
)
from tiltaz.mcts import MCTS, select_action

_GLYPHS = {EMPTY: ".", P1: "X", P2: "O"}
_PLAYER_NAME = {P1: "P1 (X)", P2: "P2 (O)"}


# --- sweep -------------------------------------------------------------------------


def sweep(size, intervals, sims, openings, seed, jobs=1) -> list[dict]:
    """Rollout self-play per tilt interval; one summary dict per interval.

    Interval 0 is always included first (the reference); then each given
    interval, duplicates collapsed. Each interval plays `run_match` of a
    rollout player against itself — two players, each with its own
    `RolloutEvaluator(0)` — on `(size, size, interval)` with
    `make_openings(size, openings, seed)` and the given match `seed`.

    Each row is `{"interval", "games", "p1_win", "p2_win", "draw",
    "mean_plies", "decided_by_tilt", "tilt_win_trigger", "tilt_win_other",
    "tilt_draw"}`. The rates are fractions of all games (`games` = 2 x
    openings); the last three split the tilt-decided games (`decided_by_tilt`
    counts them): won by the player who triggered the tilt, won by the other
    player, and double-four draws. `p1_win + p2_win + draw == 1` and the tilt
    split adds up to `decided_by_tilt`.
    """
    ordered = [0] + [i for i in dict.fromkeys(intervals) if i != 0]
    rows = []
    for interval in ordered:
        result = run_match(
            Player("aware_a", RolloutEvaluator(0), sims),
            Player("aware_b", RolloutEvaluator(0), sims),
            (size, size, interval),
            make_openings(size, openings, seed),
            seed,
            jobs=jobs,
        )
        rows.append(_sweep_row(interval, result["records"]))
    return rows


def _sweep_row(interval, records) -> dict:
    games = len(records)  # >= 1: make_openings rejects count < 1
    outcomes = [r["outcome"] for r in records]
    decided = [r for r in records if r["decided_by_tilt"]]
    return {
        "interval": interval,
        "games": games,
        "p1_win": outcomes.count(P1) / games,
        "p2_win": outcomes.count(P2) / games,
        "draw": outcomes.count(0) / games,
        "mean_plies": sum(len(r["moves"]) for r in records) / games,
        "decided_by_tilt": len(decided) / games,
        "tilt_win_trigger": sum(r["outcome"] == r["tilt_trigger"] for r in decided) / games,
        "tilt_win_other": sum(r["outcome"] == -r["tilt_trigger"] for r in decided) / games,
        "tilt_draw": sum(r["outcome"] == 0 for r in decided) / games,
    }


# --- aware vs blind ------------------------------------------------------------------


def aware_vs_blind(size, interval, sims, openings, seed, jobs=1) -> dict:
    """An aware rollout player vs a blind one, same sims, both seats.

    `a` is the aware player and `b` the blind one (`run_match` seats `a` as
    P1 on even games), so `games` = 2 x openings and each seat is played
    `openings` times. Returns `{"interval", "games", "aware_score",
    "aware_as_p1_score", "aware_as_p2_score"}`: the aware player's points per
    game (1.0 win, 0.5 draw, 0.0 loss) over all games and over each seat.
    """
    result = run_match(
        Player("aware_a", RolloutEvaluator(0), sims),
        Player("blind_b", RolloutEvaluator(0), sims, blind=True),
        (size, size, interval),
        make_openings(size, openings, seed),
        seed,
        jobs=jobs,
    )
    records = result["records"]
    games = len(records)
    points = []
    for g, record in enumerate(records):
        seat = P1 if g % 2 == 0 else P2
        if record["outcome"] == 0:
            points.append(0.5)
        elif record["outcome"] == seat:
            points.append(1.0)
        else:
            points.append(0.0)
    as_p1 = points[::2]
    as_p2 = points[1::2]
    return {
        "interval": interval,
        "games": games,
        "aware_score": sum(points) / games,
        "aware_as_p1_score": sum(as_p1) / len(as_p1),
        "aware_as_p2_score": sum(as_p2) / len(as_p2),
    }


# --- text game ------------------------------------------------------------------------


def play_cli(size, interval, direction="cw", sims=400, human=1, seed=0,
             input_fn=input, print_fn=print):
    """A text game against a rollout MCTS; returns the outcome (None on quit).

    The internal game is the CW one; `direction="ccw"` only changes the
    display: the printed board is `mirror_board` of the internal board and a
    displayed column `d` (1..size) plays the internal column `size - d`
    (`mirror_action(size, d - 1)`). `human` is the seat the input drives
    (1 = P1 moves first, 2 = P2).

    Before each human move: the displayed board (each row `size` cells from
    `. X O`, space separated), a header line with the displayed column
    numbers 1..size, and `Tilt in k moves` (or `Tilt after this move` when
    the next ply tilts; `Tilt off` when tilt is off). Input is a displayed
    column number; bad input (not an integer, out of range or a full column)
    re-prompts, `q` quits (prints `Quit.` and returns None). After any ply
    that tilts: `TILT!`, the board right after the drop, then the settled
    board (displayed orientation). At the end the result is printed.
    """
    if direction not in ("cw", "ccw"):
        raise ValueError(f"direction must be 'cw' or 'ccw', got {direction!r}")
    if human not in (1, 2):
        raise ValueError(f"human must be 1 or 2, got {human!r}")
    state = TiltState(size, size, interval)  # validates size and interval
    human_seat = P1 if human == 1 else P2
    mirror = direction == "ccw"
    mcts = MCTS(RolloutEvaluator(seed), leaf_batch=1)

    def shown_rows(board):
        shown = mirror_board(board) if mirror else board
        return [" ".join(_GLYPHS[int(v)] for v in row) for row in shown]

    def shown_column(col):  # internal column -> displayed number (1-based)
        return size - col if mirror else col + 1

    tilt_txt = "tilt off" if interval == 0 else f"tilt every {interval}"
    seat_txt = "you are P1 (X)" if human == 1 else "you are P2 (O)"
    print_fn(f"Tilt Four text game: {size}x{size}, {tilt_txt}; {seat_txt}, direction {direction}.")

    while not state.is_terminal():
        mover = state.to_move
        if mover == human_seat:
            print_fn(" ".join(str(c) for c in range(1, size + 1)))
            for row in shown_rows(state.board):
                print_fn(row)
            until = state.plies_until_tilt()
            if until == 0:
                print_fn("Tilt off")
            elif until == 1:
                print_fn("Tilt after this move")
            else:
                print_fn(f"Tilt in {until} moves")
            while True:
                text = str(input_fn(f"column 1-{size} (q quits): ")).strip()
                if text.lower() in ("q", "quit"):
                    print_fn("Quit.")
                    return None
                try:
                    shown = int(text)
                except ValueError:
                    print_fn(f"'{text}' is not a number; type a column 1-{size}, or q to quit.")
                    continue
                if not 1 <= shown <= size:
                    print_fn(f"{shown} is out of range; type a column 1-{size}, or q to quit.")
                    continue
                col = mirror_action(size, shown - 1) if mirror else shown - 1
                if state.board[0, col] != EMPTY:
                    print_fn(f"Column {shown} is full; type another column 1-{size}, or q to quit.")
                    continue
                break
        else:
            result = mcts.search(state, sims)
            col = select_action(result.visits, 0.0, None)  # temperature 0: argmax
            print_fn(f"AI played column {shown_column(col)}.")
        dropped, _row = drop(state.board, col, mover)
        state = state.play(col)
        if state.last_tilt is not None:
            print_fn("TILT!")
            print_fn("after drop:")
            for row in shown_rows(dropped):
                print_fn(row)
            print_fn("after tilt:")
            for row in shown_rows(state.board):
                print_fn(row)

    outcome = state.outcome
    assert outcome is not None  # the loop only ends on a terminal state
    if outcome == 0:
        print_fn("Result: draw")
    elif outcome == human_seat:
        print_fn(f"Result: you win ({_PLAYER_NAME[outcome]})")
    else:
        print_fn(f"Result: the AI wins ({_PLAYER_NAME[outcome]})")
    return outcome


# --- CLI ------------------------------------------------------------------------------


def _intervals_arg(text):
    """argparse type for --intervals: comma-separated ints, each 0 or 2..8."""
    try:
        values = [int(part.strip()) for part in text.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"--intervals must be comma-separated ints, got {text!r}")
    if not values:
        raise argparse.ArgumentTypeError("--intervals must not be empty")
    for v in values:
        if v != 0 and not (2 <= v <= MAX_INTERVAL):
            raise argparse.ArgumentTypeError(
                f"each interval must be 0 or in [2, {MAX_INTERVAL}], got {v}")
    return values


def _markdown_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(out)


_SWEEP_HEADERS = ["interval", "games", "p1_win", "p2_win", "draw", "mean_plies",
                  "decided_by_tilt", "tilt_win_trigger", "tilt_win_other", "tilt_draw"]
_BLIND_HEADERS = ["interval", "games", "aware_score", "aware_as_p1_score", "aware_as_p2_score"]


def _write_out(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    runio.atomic_write_json(path, rows)
    print(f"experiment: wrote {path}")


def _cmd_sweep(args):
    rows = sweep(args.size, args.intervals, args.sims, args.openings, args.seed,
                 jobs=args.jobs)
    body = [[r["interval"], r["games"],
             f"{r['p1_win']:.3f}", f"{r['p2_win']:.3f}", f"{r['draw']:.3f}",
             f"{r['mean_plies']:.2f}", f"{r['decided_by_tilt']:.3f}",
             f"{r['tilt_win_trigger']:.3f}", f"{r['tilt_win_other']:.3f}",
             f"{r['tilt_draw']:.3f}"] for r in rows]
    print(_markdown_table(_SWEEP_HEADERS, body))
    _write_out(args.out, rows)


def _cmd_blind(args):
    rows = [aware_vs_blind(args.size, interval, args.sims, args.openings,
                           args.seed, jobs=args.jobs)
            for interval in args.intervals]
    body = [[r["interval"], r["games"], f"{r['aware_score']:.3f}",
             f"{r['aware_as_p1_score']:.3f}", f"{r['aware_as_p2_score']:.3f}"]
            for r in rows]
    print(_markdown_table(_BLIND_HEADERS, body))
    _write_out(args.out, rows)


def _cmd_play(args):
    play_cli(args.size, args.interval, direction=args.dir, sims=args.sims,
             human=args.human, seed=args.seed)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m tiltaz.experiment",
        description="Interval experiment tool (SPEC M9): rollout sweeps, "
                    "aware-vs-blind and a text game.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("sweep", help="rollout self-play per interval; markdown table + JSON")
    p.add_argument("--size", type=int, required=True)
    p.add_argument("--intervals", type=_intervals_arg, required=True)
    p.add_argument("--sims", type=int, default=200)
    p.add_argument("--openings", type=int, default=24)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--out", default="docs/experiment_sweep.json")

    p = sub.add_parser("blind", help="aware vs blind rollout players per interval")
    p.add_argument("--size", type=int, required=True)
    p.add_argument("--intervals", type=_intervals_arg, required=True)
    p.add_argument("--sims", type=int, default=200)
    p.add_argument("--openings", type=int, default=24)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--out", default="docs/experiment_blind.json")

    p = sub.add_parser("play", help="text game against a rollout MCTS")
    p.add_argument("--size", type=int, required=True)
    p.add_argument("--interval", type=int, required=True)
    p.add_argument("--dir", choices=("cw", "ccw"), default="cw")
    p.add_argument("--sims", type=int, default=400)
    p.add_argument("--human", type=int, choices=(1, 2), default=1)
    p.add_argument("--seed", type=int, default=0)

    args = parser.parse_args(argv)
    try:
        {"sweep": _cmd_sweep, "blind": _cmd_blind, "play": _cmd_play}[args.command](args)
    except ValueError as e:
        parser.error(str(e))  # exits 2 with a clean message
    return 0


if __name__ == "__main__":
    raise SystemExit(main())