"""Rollouts, openings and matches (SPEC M8, first part).

- `rollout_value(state, rng)`: the value of a position under uniformly random
  legal play to the end, from `state`'s side to move (+1.0 / 0.0 / -1.0).
- `RolloutEvaluator(seed)`: that rollout as an evaluator — uniform priors over
  the legal columns, values from `rollout_value`; `reseed(seed)` replaces its
  `random.Random`.
- `Player(name, evaluator, sims, temperature=0.0, blind=False)`: one side of a
  match. A blind player searches `state.without_tilt()` at every root: it sees
  the real board but simulates as if tilt were off.
- `make_openings(cols, count, seed, plies=2)`: `count` distinct seeded move
  lists of length `plies`.
- `play_match_game(p1, p2, rules, opening, rng)`: one game — the opening, then
  `MCTS(player.evaluator, leaf_batch=1).search(root, player.sims)` (no noise)
  plus `select_action(visits, player.temperature, rng)` with a numpy Generator.
- `run_match(a, b, rules, openings, seed, jobs=1)`: each opening twice, `a` as
  P1 then as P2; game `g` uses `np.random.default_rng(seed * 1_000_003 + g)`
  for move selection and reseeds each player's evaluator (when it has a
  `reseed` method) with `select_seed + 500_000 * (0 for a, 1 for b)` before
  the game, so any single game is reproducible on its own. Both modes give
  every game its own pickled copy of the two players (the pool with
  `chunksize=1`, the serial path by copying before each game), so no
  evaluator state is shared between games or with the parent. The two players
  must not share one evaluator object (`ValueError`).

Everything except `time` is deterministic for a seed.

M14 adds the held-out names of §2.2: `load_heldout`, `score_choice`,
`heldout_accuracy` and `GATE_SIMS`. The player factory, `append_result` and
the CLI come with M20, and `BASELINE_SIMS` with it too.
"""

from __future__ import annotations

import multiprocessing
import pickle
import random
import time

import numpy as np

from tiltaz import runio
from tiltaz.game import P1, P2, EMPTY, TiltState, check_rules, fours
from tiltaz.mcts import MCTS, select_action


# --- rollouts ---------------------------------------------------------------------


def rollout_value(state: TiltState, rng: random.Random) -> float:
    """The value of `state` under uniformly random legal play to the end, from
    `state`'s side to move: +1.0 win, 0.0 draw, -1.0 loss.

    A terminal state returns its own `terminal_value()`. Otherwise the game is
    played out with `rng.choice` over the legal columns; the sign comes from
    `state`'s side to move (the terminal state's `terminal_value()` is from the
    *other* side's view, because the side to move flips every ply). `state` is
    never modified; `rng` is a `random.Random` and is consumed one draw per
    played ply.
    """
    if state.is_terminal():
        return float(state.terminal_value())
    s = state
    while not s.is_terminal():
        s = s.play(rng.choice(s.legal_actions()))
    if s.outcome == 0:
        return 0.0
    return 1.0 if s.outcome == state.to_move else -1.0


class RolloutEvaluator:
    """Uniform priors over the legal columns; values are random rollouts.

    `evaluate` consumes `self.rng` once per state, in batch order, so
    `reseed(seed)` (which replaces `self.rng = random.Random(seed)`) makes the
    evaluator's stream restart exactly like a fresh `RolloutEvaluator(seed)`.
    """

    def __init__(self, seed):
        self.seed = seed
        self.rng = random.Random(seed)

    def reseed(self, seed):
        self.rng = random.Random(seed)

    def evaluate(self, states):
        states = list(states)
        cols = states[0].cols if states else 0
        priors = np.zeros((len(states), cols), dtype=np.float64)
        values = np.zeros(len(states), dtype=np.float64)
        for i, s in enumerate(states):
            legal = s.legal_actions()
            if legal:  # a terminal state would have no priors at all
                priors[i, legal] = 1.0 / len(legal)
            values[i] = rollout_value(s, self.rng)
        return priors, values


# --- players and openings ----------------------------------------------------------


class Player:
    """One side of a match: an evaluator, a simulation count, a temperature and
    a blind flag. Picklable, so the spawn pool can ship copies of it."""

    def __init__(self, name, evaluator, sims, temperature=0.0, blind=False):
        self.name = str(name)
        self.evaluator = evaluator
        self.sims = int(sims)
        self.temperature = float(temperature)
        self.blind = bool(blind)

    def __repr__(self):
        return (f"Player({self.name!r}, sims={self.sims}, "
                f"temperature={self.temperature}, blind={self.blind})")


def make_openings(cols, count, seed, plies=2):
    """`count` distinct move lists of length `plies` (each column `0..cols-1`),
    drawn with `random.Random(seed)`. ValueError if `count < 1` or
    `count > cols ** plies`; with `count == cols ** plies` every list appears
    exactly once, in random order."""
    total = cols ** plies
    if count < 1 or count > total:
        raise ValueError(
            f"count must be in [1, {total}] for cols={cols}, plies={plies}, got {count}"
        )
    rng = random.Random(seed)
    picks = rng.sample(range(total), count)
    openings = []
    for idx in picks:
        moves = [0] * plies
        for p in range(plies - 1, -1, -1):
            moves[p] = idx % cols
            idx //= cols
        openings.append(moves)
    return openings


# --- one game ------------------------------------------------------------------------


def play_match_game(p1, p2, rules, opening, rng):
    """Play one game and return its record.

    `rules` is `(rows, cols, tilt_every)`; `opening` is the move list played
    from the empty board before the search takes over; `rng` is a numpy
    Generator used by `select_action` for move selection. The loop is exactly
    the BRIEF M8 one: at every non-terminal ply, the side to move's player
    searches with `MCTS(player.evaluator, leaf_batch=1)` — no noise — at the
    real state, or at `state.without_tilt()` for a blind player, and plays
    `select_action(visits, player.temperature, rng)`.

    The record is `{"moves", "outcome", "plies", "decided_by_tilt",
    "tilt_trigger"}`. `decided_by_tilt` says the last ply tilted and produced
    the outcome (a tilt that leaves no four and only fills the board counts as
    not decided by it); `tilt_trigger` is the player who made that ply, else 0
    — not necessarily the winner (a tilt can hand the win to the non-mover).
    """
    rows, cols, tilt_every = rules
    state = TiltState(rows, cols, tilt_every)
    for column in opening:
        state = state.play(int(column))
    while not state.is_terminal():
        player = p1 if state.to_move == P1 else p2
        root = state.without_tilt() if player.blind else state
        result = MCTS(player.evaluator, leaf_batch=1).search(root, player.sims)
        state = state.play(select_action(result.visits, player.temperature, rng))
    last_mover = P1 if len(state.moves) % 2 == 1 else P2
    decided = state.last_tilt is not None and bool(fours(state.board))
    return {
        "moves": list(state.moves),
        "outcome": state.outcome,
        "plies": len(state.moves),
        "decided_by_tilt": decided,
        "tilt_trigger": last_mover if decided else 0,
    }


def _play_one_game(a, b, rules, opening, select_seed, a_eval_seed, b_eval_seed, a_seat):
    """Play one game in this process and add its seed record. Module level so
    a spawn worker can import it by name. `run_match` gives every game — pool
    task or serial game — its own pickled copy of the two players, so no
    evaluator state is ever shared with the parent or with another game; the
    reseeds below still run, because a copied evaluator must restart its
    stream and a task replayed on its own must reproduce its record from the
    seeds alone. Evaluators without a `reseed` method are left alone."""
    for player, eval_seed in ((a, a_eval_seed), (b, b_eval_seed)):
        if hasattr(player.evaluator, "reseed"):
            player.evaluator.reseed(eval_seed)
    p1, p2 = (a, b) if a_seat == P1 else (b, a)
    record = play_match_game(p1, p2, rules, opening, np.random.default_rng(select_seed))
    record["select_seed"] = select_seed
    record["a_eval_seed"] = a_eval_seed
    record["b_eval_seed"] = b_eval_seed
    record["a_seat"] = a_seat
    return record


# --- the match ------------------------------------------------------------------------


def run_match(a, b, rules, openings, seed, jobs=1):
    """Play every opening twice (`a` as P1, then as P2) and return the summary.

    Game `g` (0-based, play order) uses `np.random.default_rng(seed *
    1_000_003 + g)` for move selection, and each player's evaluator — when it
    has a `reseed` method — is reseeded with `select_seed + 500_000 * (0 for
    a, 1 for b)` before the game, so any single game is reproducible on its
    own from the seeds in its record. `ValueError` if both players share one
    evaluator object (the second reseed would overwrite the first). Both modes
    give every game its own pickled copy of the two players: with `jobs > 1`
    the games run in a `multiprocessing` pool with the spawn context and
    `chunksize=1`, so each task is pickled on its own; serially, each game
    plays on `pickle.loads(pickle.dumps((a, b)))` copies made just before it.
    The parent's evaluators are never touched.

    Returns the BRIEF M8 dict: `"a"`, `"b"` (the player names), `"rules"`,
    `"openings"`, `"games"`, `"a_wins"`, `"b_wins"`, `"draws"`, `"a_score"`
    (wins + 0.5 * draws, over games), `"a_as_p1_score"`, `"a_as_p2_score"`,
    `"decided_by_tilt"`, `"records"` (the per-game dicts in play order, each
    with its seeds and `"a_seat"`), `"seed"` and `"time"`. Everything except
    `"time"` is deterministic for a seed.
    """
    if a.evaluator is b.evaluator:
        raise ValueError(
            "a and b must not share one evaluator object: the second player's "
            "reseed would overwrite the first player's"
        )
    rules = tuple(rules)
    opening_lists = [[int(c) for c in o] for o in openings]
    tasks = []
    for g in range(2 * len(opening_lists)):
        select_seed = seed * 1_000_003 + g
        tasks.append((a, b, rules, opening_lists[g // 2], select_seed,
                      select_seed, select_seed + 500_000,
                      P1 if g % 2 == 0 else P2))
    start = time.perf_counter()
    if jobs > 1 and tasks:
        ctx = multiprocessing.get_context("spawn")
        with ctx.Pool(processes=min(int(jobs), len(tasks))) as pool:
            # chunksize=1: every task is pickled on its own, so no two games
            # in a chunk share one unpickled pair of players.
            records = pool.starmap(_play_one_game, tasks, chunksize=1)
    else:
        records = []
        for task in tasks:
            # Serial games get their own pickled copy of the players too, so
            # jobs=1 equals jobs=2 for any picklable evaluator; the parent's
            # evaluators are never touched (the copies run in the parent).
            a_copy, b_copy = pickle.loads(pickle.dumps((task[0], task[1])))
            records.append(_play_one_game(a_copy, b_copy, *task[2:]))
    elapsed = time.perf_counter() - start

    points = []  # a's points per game, in play order: 1.0 win, 0.5 draw, 0.0 loss
    for g, record in enumerate(records):
        seat = P1 if g % 2 == 0 else P2
        if record["outcome"] == 0:
            points.append(0.5)
        elif record["outcome"] == seat:
            points.append(1.0)
        else:
            points.append(0.0)
    games = len(records)
    a_wins = points.count(1.0)
    b_wins = points.count(0.0)
    draws = points.count(0.5)
    as_p1 = points[0::2]
    as_p2 = points[1::2]
    return {
        "a": a.name,
        "b": b.name,
        "rules": rules,
        "openings": opening_lists,
        "games": games,
        "a_wins": a_wins,
        "b_wins": b_wins,
        "draws": draws,
        "a_score": sum(points) / games if games else 0.0,
        "a_as_p1_score": sum(as_p1) / len(as_p1) if as_p1 else 0.0,
        "a_as_p2_score": sum(as_p2) / len(as_p2) if as_p2 else 0.0,
        "decided_by_tilt": sum(1 for r in records if r["decided_by_tilt"]),
        "records": records,
        "seed": seed,
        "time": elapsed,
    }


# --- held-out sets and accuracy (M14, SPEC §2.2) -----------------------------------

GATE_SIMS = 200

_HELDOUT_KEYS = frozenset({"rows", "cols", "tilt_every", "source", "select", "gate"})
_POSITION_KEYS = frozenset({"moves", "scores"})
# Sentinel for runio.read_json: a missing held-out file is a FileNotFoundError;
# a present one whose content is not an object is a ValueError.
_MISSING = object()


def load_heldout(path) -> dict:
    """Parse a held-out file and validate it; returns the document unchanged.

    The M5a format: keys exactly rows, cols, tilt_every, source, select,
    gate; `rows`/`cols`/`tilt_every` pass `check_rules`; every position is a
    {"moves", "scores"} dict whose `scores` has length `cols` and whose
    `null` entries sit exactly on the full columns -- the columns whose top
    cell is occupied after replaying `moves` from the empty board.
    """
    doc = runio.read_json(path, _MISSING)
    if doc is _MISSING:
        raise FileNotFoundError(f"held-out file not found: {path}")
    if not isinstance(doc, dict):
        raise ValueError(f"held-out document must be an object, got {type(doc).__name__}")
    keys = set(doc)
    if keys != _HELDOUT_KEYS:
        missing = sorted(_HELDOUT_KEYS - keys)
        extra = sorted(map(str, keys - _HELDOUT_KEYS))
        raise ValueError(f"held-out keys: missing {missing}, unexpected {extra}")
    rows, cols, tilt = doc["rows"], doc["cols"], doc["tilt_every"]
    check_rules(rows, cols, tilt)  # ValueError naming the offending argument
    for split in ("select", "gate"):
        positions = doc[split]
        if not isinstance(positions, list):
            raise ValueError(f"held-out {split!r} must be a list, got {type(positions).__name__}")
        for i, position in enumerate(positions):
            _check_position(position, rows, cols, tilt, split, i)
    return doc


def _check_position(position, rows, cols, tilt, split, i):
    """ValueError unless `position` is a valid {"moves", "scores"} entry."""
    where = f"held-out {split}[{i}]"
    if not isinstance(position, dict) or set(position) != _POSITION_KEYS:
        raise ValueError(f"{where}: must be an object with exactly the keys moves and scores")
    moves, scores = position["moves"], position["scores"]
    if not isinstance(moves, list):
        raise ValueError(f"{where}: moves must be a list, got {type(moves).__name__}")
    if not isinstance(scores, list) or len(scores) != cols:
        raise ValueError(f"{where}: scores must be a list of length cols={cols}, got {scores!r}")
    # Replay first: any illegal move (or a move after the game is over) is a
    # ValueError from play, and the settled board decides which columns are
    # full (a column is full exactly when its top cell is occupied).
    board = TiltState.from_moves(rows, cols, tilt, moves).board
    for c in range(cols):
        full = board[0, c] != EMPTY
        if (scores[c] is None) != full:
            state = "full" if full else "open"
            raise ValueError(
                f"{where}: column {c} is {state} but its score is {scores[c]!r}; "
                f"a null score belongs exactly on full columns"
            )


def _sign(x):
    """The outcome sign of a solver score: +1 win, 0 draw, -1 loss."""
    return (x > 0) - (x < 0)


def score_choice(scores, action) -> tuple[bool, bool]:
    """(best, sign) for choosing column `action` under the solver's `scores`.

    `m` is the maximum over the legal (non-null) scores. `best` is True when
    `scores[action] == m`, so any of several tied best columns counts; `sign`
    is True when `scores[action]` and `m` share an outcome sign (a slower loss
    than the best still has the right sign). ValueError when `action` is
    illegal -- a null score -- or when every column is full.
    """
    if scores[action] is None:
        raise ValueError(f"column {action} is full (null score): an illegal action cannot be scored")
    legal = [s for s in scores if s is not None]
    if not legal:
        raise ValueError("no legal scores: every column is full")
    m = max(legal)
    chosen = scores[action]
    return chosen == m, _sign(chosen) == _sign(m)


def heldout_accuracy(evaluator, heldout, split, sims) -> dict:
    """Score `evaluator`'s search against one split of a held-out set.

    For each position of `heldout[split]`: rebuild the state from its moves,
    run `MCTS(evaluator, leaf_batch=1).search(state, sims)`, take
    `select_action(visits, 0, None)` (temperature 0: argmax visits, no rng
    needed) and score the column with `score_choice`. Returns
    {"best", "sign", "count", "sims", "split"}: `best`/`sign` are the
    fractions of positions whose choice was optimal / had the right outcome
    sign. An empty split scores 0.0 on both. ValueError for an unknown split
    or a sims below 1.
    """
    if split not in ("select", "gate"):
        raise ValueError(f"split must be 'select' or 'gate', got {split!r}")
    if isinstance(sims, bool) or not isinstance(sims, int) or sims < 1:
        raise ValueError(f"sims must be an int >= 1, got {sims!r}")
    positions = heldout[split]
    best = sign = 0
    for position in positions:
        state = TiltState.from_moves(
            heldout["rows"], heldout["cols"], heldout["tilt_every"], position["moves"]
        )
        result = MCTS(evaluator, leaf_batch=1).search(state, sims)
        action = select_action(result.visits, 0, None)
        is_best, is_sign = score_choice(position["scores"], action)
        best += is_best
        sign += is_sign
    count = len(positions)
    return {
        "best": best / count if count else 0.0,
        "sign": sign / count if count else 0.0,
        "count": count,
        "sims": sims,
        "split": split,
    }