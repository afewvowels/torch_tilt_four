"""M8 acceptance tests: rollouts, openings and matches (`tiltaz.arena`, first part).

Expected values come from methods written here, not from the implementation:
- `exact_rollout_mean` enumerates every uniformly random continuation, giving the exact
  mean of `rollout_value` (checked against many seeded rollouts).
- `reference_game` is an independent copy of BRIEF M8's `play_match_game` loop (opening,
  then `MCTS(evaluator, leaf_batch=1).search(root, sims)` with no noise, `root` =
  `without_tilt()` for a blind player, `select_action(visits, temperature, rng)`).
- Seeds follow the BRIEF formula: select = seed*1_000_003 + g, evaluator = that
  + 500_000 * (0 for a, 1 for b).
"""

import itertools
import os
import random
import sys

import numpy as np
import pytest

from tiltaz import solver
from tiltaz.game import P1, P2, TiltState, fours
from tiltaz.mcts import MCTS, StubEvaluator, select_action

GLYPH = {".": 0, "X": 1, "O": -1}
GAME_KEYS = {"moves", "outcome", "plies", "decided_by_tilt", "tilt_trigger"}
SEED_KEYS = {"select_seed", "a_eval_seed", "b_eval_seed", "a_seat"}
MATCH_KEYS = {"a", "b", "rules", "openings", "games", "a_wins", "b_wins", "draws", "a_score",
              "a_as_p1_score", "a_as_p2_score", "decided_by_tilt", "records", "seed", "time"}
RULES = (4, 4, 3)


def arena():
    from tiltaz import arena as module

    return module


def board_state(text, size, tilt_every):
    flat = [GLYPH[ch] for ch in "".join(text.split())]
    assert len(flat) == size * size
    board = np.array(flat, dtype=np.int8).reshape(size, size)
    return TiltState.from_board(size, size, tilt_every, board)


def check_a_seats(records):
    """SPEC only says `a_seat` is added, not how it is written. Play order fixes the seat
    (even g: a is P1, odd g: a is P2), so check one value for every even game, another for
    every odd game, and that the two differ."""
    even = {repr(r["a_seat"]) for r in records[0::2]}
    odd = {repr(r["a_seat"]) for r in records[1::2]}
    assert len(even) == 1 and len(odd) == 1 and even != odd, (even, odd)


def without_time(result):
    out = dict(result)
    out.pop("time")
    return out


# --- independent references ---------------------------------------------------------


def exact_rollout_mean(state, memo=None):
    """E[rollout_value(state)] under uniformly random legal columns, from state's side to
    move: terminal -> terminal_value(); else mean over columns of -(child's mean)."""
    memo = {} if memo is None else memo
    if state.is_terminal():
        return state.terminal_value()
    key = state.key()
    if key not in memo:
        legal = state.legal_actions()
        memo[key] = sum(-exact_rollout_mean(state.play(c), memo) for c in legal) / len(legal)
    return memo[key]


def fixed_policy_value(state, pick):
    """Value for state's side to move when both sides always play `pick(legal)`."""
    start = state.to_move
    while not state.is_terminal():
        state = state.play(pick(state.legal_actions()))
    if state.outcome == 0:
        return 0.0
    return 1.0 if state.outcome == start else -1.0


def reference_game(p1, p2, rules, opening, rng, evaluators=None):
    """BRIEF M8 play_match_game, written out. `p1`/`p2` are (evaluator, sims, temperature,
    blind). Returns (record, list of (mover, real state) at each searched move)."""
    state = TiltState(*rules)
    for column in opening:
        state = state.play(column)
    searched = []
    while not state.is_terminal():
        evaluator, sims, temperature, blind = p1 if state.to_move == P1 else p2
        searched.append((state.to_move, state))
        root = state.without_tilt() if blind else state
        visits = MCTS(evaluator, leaf_batch=1).search(root, sims).visits
        state = state.play(select_action(visits, temperature, rng))
    last_tilted = state.last_tilt is not None
    record = {"moves": list(state.moves), "outcome": state.outcome, "plies": len(state.moves),
              "final_tilted": last_tilted, "tilt_four": bool(fours(state.board)),
              "last_mover": P1 if len(state.moves) % 2 == 1 else P2}
    return record, searched


def check_game_record(record, rules, opening, reference=None):
    """A play_match_game record against a replay of its own moves (and the reference)."""
    assert GAME_KEYS <= set(record)
    moves = [int(c) for c in record["moves"]]
    assert moves[:len(opening)] == list(opening)
    state = TiltState(*rules)
    for column in moves:
        state = state.play(column)
    assert state.is_terminal()
    assert record["outcome"] == state.outcome
    assert record["plies"] == len(moves)
    mover = P1 if len(moves) % 2 == 1 else P2
    if state.last_tilt is None:
        assert not record["decided_by_tilt"] and record["tilt_trigger"] == 0
    elif fours(state.board):  # the final tilt produced the result
        assert record["decided_by_tilt"] and record["tilt_trigger"] == mover
    # (a final tilt that leaves no four and fills the board: either reading is allowed)
    if not record["decided_by_tilt"]:
        assert record["tilt_trigger"] == 0
    if reference is not None:
        assert moves == reference["moves"]
        assert record["outcome"] == reference["outcome"]


class RecordingEvaluator:
    """Uniform priors, value 0; remembers every state it is asked about."""

    def __init__(self):
        self.seen = []

    def evaluate(self, states):
        states = list(states)
        self.seen.extend(s.copy() for s in states)
        priors = np.zeros((len(states), states[0].cols), dtype=np.float64)
        for i, s in enumerate(states):
            legal = s.legal_actions()
            priors[i, legal] = 1.0 / len(legal)
        return priors, np.zeros(len(states), dtype=np.float64)


# Set (by monkeypatch) in the parent only. A spawned worker re-imports this module and
# sees None; a forked worker inherits the parent's patched value.
_PARENT_MARK = None


class ChildOnlyEvaluator:
    """Uniform priors, value 0, but refuses to run in the process that built it, so a
    match only succeeds if its games really run in worker processes; also refuses to run
    where `_PARENT_MARK` is set, so a forked worker fails too. Module level so a spawned
    child can import it when unpickling."""

    def __init__(self):
        self.parent_pid = os.getpid()

    def evaluate(self, states):
        if os.getpid() == self.parent_pid:
            raise RuntimeError("evaluated in the parent process")
        if _PARENT_MARK is not None:
            raise RuntimeError(f"worker inherited the parent's state (pid {_PARENT_MARK}): "
                               "not a spawn pool")
        states = list(states)
        priors = np.zeros((len(states), states[0].cols), dtype=np.float64)
        for i, s in enumerate(states):
            legal = s.legal_actions()
            priors[i, legal] = 1.0 / len(legal)
        return priors, np.zeros(len(states), dtype=np.float64)


class CountingEvaluator:
    """Stateful and not reseedable: call n puts all prior mass on legal[n % len(legal)],
    value 0. A worker that reuses an evaluator across games (instead of a fresh pickled
    copy per task) plays different moves from a fresh replay."""

    def __init__(self):
        self.count = 0

    def evaluate(self, states):
        states = list(states)
        priors = np.zeros((len(states), states[0].cols), dtype=np.float64)
        for i, s in enumerate(states):
            legal = s.legal_actions()
            priors[i, legal[self.count % len(legal)]] = 1.0
            self.count += 1
        return priors, np.zeros(len(states), dtype=np.float64)


class ExactEvaluator:
    """Priors spread evenly over solver.best_actions(state), value solver.solve(state)."""

    def evaluate(self, states):
        states = list(states)
        priors = np.zeros((len(states), states[0].cols), dtype=np.float64)
        values = np.zeros(len(states), dtype=np.float64)
        for i, s in enumerate(states):
            best = solver.best_actions(s)
            priors[i, best] = 1.0 / len(best)
            values[i] = float(solver.solve(s))
        return priors, values


# --- rollout_value -----------------------------------------------------------------

R2_START = (".... O... OX.. OXXX", 4, 4, 0)  # (text, size, tilt_every, column)
R3_START = ("..... ..... O.... O..O. XX.XX", 5, 4, 4)
R4_START = ("..... ..... ..... OO.O. XX.XX", 5, 4, 4)
R6_START = ("XOX. XOXO OXOX OXOX", 4, 0, 3)
# O to move (ply 15); only column 3 is open and O's drop at (0,3) makes a vertical four.
# X has 8 pieces with no four: cols 0-2 each hold an O, rows 1-3 end in O, the main
# diagonal ends in O at (3,3). With tilt_every 4 ply 16 is a tilt ply, but the drop win
# comes first.
ONLY_WIN = "XXO. XOXO OXXO XXOO"


@pytest.mark.parametrize(
    ("start", "expected"),
    [pytest.param(R2_START, -1.0, id="R2-mover-won"),
     pytest.param(R3_START, 1.0, id="R3-tilt-gave-non-mover-four"),
     pytest.param(R4_START, 0.0, id="R4-double-four-draw")],
)
def test_rollout_value_of_terminal_state_is_its_terminal_value(start, expected):
    text, size, interval, column = start
    over = board_state(text, size, interval).play(column)
    assert over.is_terminal() and over.terminal_value() == expected
    for seed in range(5):
        assert arena().rollout_value(over, random.Random(seed)) == expected


@pytest.mark.parametrize("interval", [0, 4])
def test_rollout_value_is_plus_one_when_the_only_column_wins_for_the_side_to_move(interval):
    state = board_state(ONLY_WIN, 4, interval)
    assert not state.is_terminal() and state.to_move == P2 and state.legal_actions() == [3]
    child = state.play(3)
    assert child.outcome == P2 and child.last_tilt is None
    before = state.key()
    for seed in range(20):
        value = arena().rollout_value(state, random.Random(seed))
        assert value == 1.0 and isinstance(value, float)
    assert state.key() == before and not state.is_terminal()


def test_rollout_value_is_zero_on_r6_where_the_only_column_draws():
    text, size, interval, column = R6_START
    state = board_state(text, size, interval)
    assert state.legal_actions() == [column] and state.play(column).outcome == 0
    for seed in range(20):
        assert arena().rollout_value(state, random.Random(seed)) == 0.0


def rollout_positions():
    """Seeded mid-game positions (4x4, tilt 3 and tilt off) whose exact random-rollout mean
    is not -1/0/1 and differs from both 'always lowest' and 'always highest' column play;
    two with P1 to move and two with P2 to move."""
    found = {P1: [], P2: []}
    for seed in range(2000):
        rng = random.Random(1000 + seed)
        interval = (3, 0)[seed % 2]
        state = TiltState(4, 4, interval)
        target = rng.randint(9, 11)
        while state.ply < target and not state.is_terminal():
            state = state.play(rng.choice(state.legal_actions()))
        if state.is_terminal() or len(found[state.to_move]) == 2:
            continue
        mean = exact_rollout_mean(state)
        if min(abs(mean - v) for v in (-1.0, 0.0, 1.0)) < 0.15:
            continue
        if min(abs(mean - fixed_policy_value(state, pick)) for pick in (min, max)) < 0.3:
            continue
        found[state.to_move].append((state, mean))
        if all(len(v) == 2 for v in found.values()):
            return found[P1] + found[P2]
    raise AssertionError(f"not enough positions: {found}")


def test_rollout_value_is_uniform_random_play_to_the_end():
    """The mean of seeded rollouts matches the exact enumerated mean (sign from the side to
    move); a fixed-column, wrong-sign or non-random rollout misses it."""
    n = 1500
    for state, mean in rollout_positions():
        before = state.key()
        rng = random.Random(42)
        values = [arena().rollout_value(state, rng) for _ in range(n)]
        assert set(values) <= {-1.0, 0.0, 1.0} and len(set(values)) >= 2
        # sd <= 1, so the standard error is <= 0.026; 0.12 is > 4.5 standard errors.
        assert abs(sum(values) / n - mean) < 0.12, (state.to_text(), sum(values) / n, mean)
        assert state.key() == before
        # Seeded: the same seed gives the same rollouts.
        again = random.Random(42)
        assert [arena().rollout_value(state, again) for _ in range(50)] == values[:50]


def test_rollout_evaluator_gives_uniform_priors_and_rollout_values_and_reseeds():
    mod = arena()
    batches = [
        [TiltState.from_moves(4, 4, 3, [0, 1, 0, 1, 2]),
         TiltState.from_moves(4, 4, 0, [1, 2, 1, 2, 0, 0, 3, 3])],
        [TiltState.from_moves(6, 7, 0, [0] * 6 + [3]),  # column 0 full
         TiltState.from_moves(6, 7, 0, [6] * 6 + [2, 2, 1])],  # column 6 full
    ]
    for seed in (0, 17):
        for states in batches:
            evaluator = mod.RolloutEvaluator(seed)
            for _ in range(2):  # second round: after reseed, the same draws again
                priors, values = evaluator.evaluate(states)
                priors = np.asarray(priors, dtype=np.float64)
                values = np.asarray(values, dtype=np.float64).tolist()
                assert priors.shape == (2, states[0].cols)
                for row, s in zip(priors, states):
                    legal = s.legal_actions()
                    want = np.zeros(s.cols)
                    want[legal] = 1.0 / len(legal)
                    np.testing.assert_allclose(row, want, rtol=0, atol=1e-6)
                    for c in range(s.cols):
                        if c not in legal:
                            assert row[c] == 0, (c, row)
                    assert abs(row.sum() - 1.0) <= 1e-6
                rng = random.Random(seed)
                assert values == [mod.rollout_value(s, rng) for s in states]
                evaluator.reseed(seed)
                assert isinstance(evaluator.rng, random.Random)
    # Different seeds give different rollout streams.
    many = [batches[0][1]] * 40
    a = np.asarray(mod.RolloutEvaluator(1).evaluate(many)[1]).tolist()
    b = np.asarray(mod.RolloutEvaluator(2).evaluate(many)[1]).tolist()
    assert a != b


# --- make_openings -----------------------------------------------------------------


def test_make_openings_rejects_impossible_counts():
    mod = arena()
    for cols, count, plies in ((7, 50, 2), (7, 0, 2), (7, -1, 2), (4, 17, 2), (3, 28, 3)):
        with pytest.raises(ValueError):
            mod.make_openings(cols, count, 0, plies=plies)


def as_lists(openings):
    return [[int(c) for c in o] for o in openings]


def test_make_openings_gives_distinct_legal_seeded_move_lists():
    mod = arena()
    first = as_lists(mod.make_openings(7, 10, 0))
    assert len(first) == 10 and len({tuple(o) for o in first}) == 10
    assert all(len(o) == 2 and all(0 <= c < 7 for c in o) for o in first)
    for rules in ((6, 7, 0), (7, 7, 4)):
        for o in first:
            assert TiltState.from_moves(*rules, o).ply == 2
    assert as_lists(mod.make_openings(7, 10, 0)) == first
    assert as_lists(mod.make_openings(7, 10, 1)) != first  # the seed is used
    assert first != [list(p) for p in itertools.product(range(7), repeat=2)][:10]  # drawn
    # Exactly cols ** plies is allowed: every list once.
    every = as_lists(mod.make_openings(4, 16, 3))
    assert sorted(every) == [list(p) for p in itertools.product(range(4), repeat=2)]
    three = as_lists(mod.make_openings(3, 27, 5, plies=3))
    assert sorted(three) == [list(p) for p in itertools.product(range(3), repeat=3)]
    one = as_lists(mod.make_openings(5, 4, 9, plies=1))
    assert len(one) == 4 and len({o[0] for o in one}) == 4 and all(len(o) == 1 for o in one)


# --- play_match_game ---------------------------------------------------------------


def test_play_match_game_follows_the_brief_loop_exactly():
    """Deterministic evaluator, both temperatures: the record equals the reference loop."""
    mod = arena()
    for rules, opening, temps, blinds in (((4, 4, 3), [1, 2], (0.0, 0.0), (False, False)),
                                          ((5, 5, 4), [2, 2], (1.0, 0.5), (False, True)),
                                          ((6, 7, 0), [3, 3], (1.0, 0.0), (False, False))):
        p1 = mod.Player("one", StubEvaluator(), 12, temperature=temps[0], blind=blinds[0])
        p2 = mod.Player("two", StubEvaluator(), 7, temperature=temps[1], blind=blinds[1])
        record = mod.play_match_game(p1, p2, rules, list(opening), np.random.default_rng(5))
        assert set(record) == GAME_KEYS
        want, _ = reference_game((StubEvaluator(), 12, temps[0], blinds[0]),
                                 (StubEvaluator(), 7, temps[1], blinds[1]),
                                 rules, opening, np.random.default_rng(5))
        check_game_record(record, rules, opening, want)


_ENDINGS = {}


def tilt_ending(kind):
    """A full seeded random move list (from the empty board) whose last ply ends the game:
    a = tilt, only the non-mover has a four (non-mover wins);
    b = tilt gives the mover a four its drop didn't (mover wins);
    c = tilt gives both players a four (draw);
    d = drop win on a tilt ply (no tilt happens)."""
    if kind in _ENDINGS:
        return _ENDINGS[kind]
    for rules in ((4, 4, 3), (5, 5, 4)):
        for seed in range(50_000):
            rng = random.Random(seed)
            state = TiltState(*rules)
            while not state.is_terminal():
                before = state
                state = state.play(rng.choice(state.legal_actions()))
            mover = P1 if state.ply % 2 == 1 else P2
            found = fours(state.board)
            if state.last_tilt is not None:
                # play() checks the drop first, so the mover's drop made no four.
                if state.outcome == -mover and found == {-mover}:
                    got = "a"
                elif state.outcome == mover and found == {mover}:
                    got = "b"
                elif state.outcome == 0 and found == {P1, P2}:
                    got = "c"
                else:
                    continue
            elif state.ply % rules[2] == 0 and state.outcome == mover:
                assert not before.is_terminal() and found and mover in found
                got = "d"
            else:
                continue
            _ENDINGS.setdefault(got, (rules, list(state.moves), mover, state.outcome))
            if kind in _ENDINGS:
                return _ENDINGS[kind]
    raise AssertionError(f"no ending of kind {kind}")


@pytest.mark.parametrize("kind", ["a", "b", "c", "d"],
                         ids=["tilt-non-mover-wins", "tilt-mover-wins", "tilt-double-four-draw",
                              "drop-win-on-tilt-ply"])
def test_play_match_game_attributes_the_deciding_tilt_to_the_last_mover(kind):
    """A finished game passed as the opening: no search runs, and the record says whether
    the last ply's tilt decided it and who made that ply (not who won)."""
    mod = arena()
    rules, moves, mover, outcome = tilt_ending(kind)
    p1 = mod.Player("one", StubEvaluator(), 4)
    p2 = mod.Player("two", StubEvaluator(), 4)
    record = mod.play_match_game(p1, p2, rules, list(moves), np.random.default_rng(0))
    assert [int(c) for c in record["moves"]] == moves
    assert record["outcome"] == outcome and record["plies"] == len(moves)
    if kind == "d":
        assert not record["decided_by_tilt"]
        assert record["tilt_trigger"] == 0
    else:
        assert record["decided_by_tilt"]
        assert record["tilt_trigger"] == mover
    if kind == "a":
        assert record["tilt_trigger"] != record["outcome"]
    check_game_record(record, rules, moves)


# --- run_match ---------------------------------------------------------------------


def rollout_players(name_a="alpha-roll", name_b="beta-roll"):
    mod = arena()
    a = mod.Player(name_a, mod.RolloutEvaluator(123), 8, temperature=1.0)
    b = mod.Player(name_b, mod.RolloutEvaluator(456), 8, temperature=0.0)
    return a, b


OPENING_SEED = 7
MATCH_SEED = 3


def openings():
    return as_lists(arena().make_openings(4, 3, OPENING_SEED))


_MATCHES = {}


def match(jobs, tag="fresh"):
    """Cached self-match results (fresh rollout players per tag)."""
    if (jobs, tag) not in _MATCHES:
        a, b = rollout_players()
        _MATCHES[(jobs, tag)] = arena().run_match(a, b, RULES, openings(), MATCH_SEED, jobs=jobs)
    return _MATCHES[(jobs, tag)]


def a_seat_of(g):
    """a's seat in game g (play order): P1 for even g, P2 for odd g."""
    return P1 if g % 2 == 0 else P2


def a_points(record, g):
    """a's score in game g: 1 win, 0.5 draw, 0 loss."""
    if record["outcome"] == 0:
        return 0.5
    return 1.0 if record["outcome"] == a_seat_of(g) else 0.0


def test_run_match_plays_each_opening_in_both_seats_and_counts_add_up():
    result = match(1)
    ops = openings()
    assert set(result) == MATCH_KEYS
    records = result["records"]
    assert result["games"] == 2 * len(ops) == len(records) == 6
    # Play order: opening k is games 2k (a as P1) and 2k+1 (a as P2).
    for g, r in enumerate(records):
        assert [int(c) for c in r["moves"][:2]] == ops[g // 2], g
    check_a_seats(records)
    assert "alpha-roll" in str(result["a"]) and "beta-roll" in str(result["b"])
    for r in records:
        assert set(r) == GAME_KEYS | SEED_KEYS
        check_game_record(r, RULES, [int(c) for c in r["moves"][:2]])
    points = [a_points(r, g) for g, r in enumerate(records)]
    assert result["a_wins"] == points.count(1.0)
    assert result["b_wins"] == points.count(0.0)
    assert result["draws"] == points.count(0.5)
    assert result["a_wins"] + result["b_wins"] + result["draws"] == result["games"]
    assert result["a_score"] == pytest.approx(sum(points) / 6, abs=1e-12)
    as_p1 = points[0::2]
    as_p2 = points[1::2]
    assert result["a_as_p1_score"] == pytest.approx(sum(as_p1) / 3, abs=1e-12)
    assert result["a_as_p2_score"] == pytest.approx(sum(as_p2) / 3, abs=1e-12)
    assert result["decided_by_tilt"] == sum(1 for r in records if r["decided_by_tilt"])
    assert result["seed"] == MATCH_SEED
    assert as_lists(result["openings"]) == ops
    assert tuple(result["rules"]) == RULES


def test_run_match_with_a_non_reseedable_opponent_counts_add_up():
    mod = arena()
    a = mod.Player("roll", mod.RolloutEvaluator(0), 6, temperature=1.0)
    b = mod.Player("stub", StubEvaluator(), 6)
    ops = [[0, 1], [3, 3]]
    result = mod.run_match(a, b, (5, 5, 4), ops, 11)
    assert result["games"] == len(result["records"]) == 4
    assert result["a_wins"] + result["b_wins"] + result["draws"] == 4
    points = [a_points(r, g) for g, r in enumerate(result["records"])]
    assert result["a_score"] == pytest.approx(sum(points) / 4, abs=1e-12)
    check_a_seats(result["records"])
    for g, r in enumerate(result["records"]):
        assert [int(c) for c in r["moves"][:2]] == ops[g // 2], g
        assert r["select_seed"] == 11 * 1_000_003 + g
        check_game_record(r, (5, 5, 4), [int(c) for c in r["moves"][:2]])


def test_run_match_is_deterministic_for_a_seed_and_reused_players():
    mod = arena()
    first = without_time(match(1))
    assert without_time(match(1, tag="again")) == first
    # The same Player objects again: their evaluators are reseeded before every game, so
    # the state left by the earlier run does not matter.
    a, b = rollout_players()
    one = without_time(mod.run_match(a, b, RULES, openings(), MATCH_SEED))
    two = without_time(mod.run_match(a, b, RULES, openings(), MATCH_SEED))
    assert one == two == first


def test_run_match_jobs_2_equals_jobs_1():
    assert without_time(match(2)) == without_time(match(1))


def test_run_match_jobs_2_runs_games_in_spawned_worker_processes(monkeypatch):
    """jobs=2 must really play in a spawn pool: these evaluators raise in the parent, and
    in any worker that inherited the parent's module state (a fork pool)."""
    monkeypatch.setattr(sys.modules[__name__], "_PARENT_MARK", os.getpid())
    mod = arena()
    a = mod.Player("alpha-child", ChildOnlyEvaluator(), 4)
    b = mod.Player("beta-child", ChildOnlyEvaluator(), 4)
    result = mod.run_match(a, b, RULES, [[0, 1]], 0, jobs=2)
    assert result["games"] == 2 and len(result["records"]) == 2
    for r in result["records"]:
        check_game_record(r, RULES, [0, 1])
    # Sanity: the same match in-process hits the parent-pid guard.
    with pytest.raises(RuntimeError):
        mod.run_match(a, b, RULES, [[0, 1]], 0, jobs=1)


def counting_players():
    mod = arena()
    return (mod.Player("count-a", CountingEvaluator(), 4, temperature=0.0),
            mod.Player("count-b", CountingEvaluator(), 4, temperature=0.0))


def test_run_match_jobs_2_gives_each_game_fresh_copies_of_the_players():
    """No evaluator state is shared between games or with the parent: each record equals a
    lone game with brand-new players, and the parent's evaluators are never called."""
    mod = arena()
    ops = [[0, 1], [2, 3]]
    a, b = counting_players()
    result = mod.run_match(a, b, RULES, ops, 5, jobs=2)
    assert result["games"] == len(result["records"]) == 4
    assert a.evaluator.count == 0 and b.evaluator.count == 0
    fresh = []
    for g, record in enumerate(result["records"]):
        assert record["select_seed"] == 5 * 1_000_003 + g
        fa, fb = counting_players()
        p1, p2 = (fa, fb) if a_seat_of(g) == P1 else (fb, fa)
        alone = mod.play_match_game(p1, p2, RULES, ops[g // 2],
                                    np.random.default_rng(record["select_seed"]))
        fresh.append(alone)
        assert {k: record[k] for k in GAME_KEYS} == alone, g
    # Teeth: carrying the counters over from game to game changes at least one game, so a
    # worker that reused its evaluators would be caught above.
    assert counting_games_differ_when_carried(ops, 5)


def counting_games_differ_when_carried(ops, seed):
    """Reference loop: fresh CountingEvaluators per game vs one pair carried through."""
    shared = (CountingEvaluator(), CountingEvaluator())
    fresh_moves, carried_moves = [], []
    for g in range(2 * len(ops)):
        for out, (ea, eb) in ((fresh_moves, (CountingEvaluator(), CountingEvaluator())),
                              (carried_moves, shared)):
            a_spec, b_spec = (ea, 4, 0.0, False), (eb, 4, 0.0, False)
            specs = (a_spec, b_spec) if a_seat_of(g) == P1 else (b_spec, a_spec)
            record, _ = reference_game(*specs, RULES, ops[g // 2],
                                       np.random.default_rng(seed * 1_000_003 + g))
            out.append(record["moves"])
    return fresh_moves != carried_moves


def test_run_match_rejects_one_evaluator_shared_by_both_players():
    mod = arena()
    shared = mod.RolloutEvaluator(0)
    a = mod.Player("a", shared, 4)
    b = mod.Player("b", shared, 4)
    with pytest.raises(ValueError):
        mod.run_match(a, b, RULES, [[0, 1]], 0)


def test_self_match_records_carry_the_formula_seeds_and_replay_alone():
    mod = arena()
    result = match(1)
    ops = openings()
    for g, record in enumerate(result["records"]):
        select = MATCH_SEED * 1_000_003 + g
        assert record["select_seed"] == select
        assert record["a_eval_seed"] == select
        assert record["b_eval_seed"] == select + 500_000
        opening = [int(c) for c in record["moves"][:2]]
        assert opening in ops
        a_first = a_seat_of(g) == P1
        # (1) play_match_game alone, with reseeded players.
        a, b = rollout_players()
        a.evaluator.reseed(record["a_eval_seed"])
        b.evaluator.reseed(record["b_eval_seed"])
        p1, p2 = (a, b) if a_first else (b, a)
        alone = mod.play_match_game(p1, p2, RULES, opening, np.random.default_rng(select))
        assert {k: record[k] for k in GAME_KEYS} == alone, g
        # (2) the independent reference loop with fresh evaluators on those seeds.
        a_spec = (mod.RolloutEvaluator(record["a_eval_seed"]), 8, 1.0, False)
        b_spec = (mod.RolloutEvaluator(record["b_eval_seed"]), 8, 0.0, False)
        want, _ = reference_game(*((a_spec, b_spec) if a_first else (b_spec, a_spec)),
                                 RULES, opening, np.random.default_rng(select))
        check_game_record(record, RULES, opening, want)


def test_self_match_jobs_1_and_jobs_2_records_are_equal():
    one, two = match(1), match(2)
    assert one["records"] == two["records"]
    for key in ("a_wins", "b_wins", "draws", "a_score", "a_as_p1_score", "a_as_p2_score"):
        assert one[key] == two[key], key


# --- blind player ------------------------------------------------------------------


@pytest.mark.parametrize("blind_first", [True, False], ids=["blind-P1", "blind-P2"])
def test_blind_player_searches_tilt_off_copies_of_the_real_board(blind_first):
    mod = arena()
    blind_eval, normal_eval = RecordingEvaluator(), RecordingEvaluator()
    blind = mod.Player("blind", blind_eval, 24, blind=True)
    normal = mod.Player("normal", normal_eval, 24)
    p1, p2 = (blind, normal) if blind_first else (normal, blind)
    opening = [1, 2]
    record = mod.play_match_game(p1, p2, RULES, opening, np.random.default_rng(0))
    blind_spec = (RecordingEvaluator(), 24, 0.0, True)
    normal_spec = (RecordingEvaluator(), 24, 0.0, False)
    want, searched = reference_game(*((blind_spec, normal_spec) if blind_first
                                      else (normal_spec, blind_spec)),
                                    RULES, opening, np.random.default_rng(0))
    check_game_record(record, RULES, opening, want)
    blind_side = P1 if blind_first else P2
    blind_roots = [s for mover, s in searched if mover == blind_side]
    # The game itself tilts, and the blind player moved after a real tilt.
    assert all(s.tilt_every == 3 for _, s in searched)
    assert any(s.ply >= 3 for s in blind_roots)
    assert blind_eval.seen and normal_eval.seen
    assert all(s.tilt_every == 0 for s in blind_eval.seen)
    assert all(s.tilt_every == 3 for s in normal_eval.seen)
    # Each blind root is the real (post-tilt) board, not a tilt-free replay of the moves.
    seen = {(s.board.tobytes(), s.ply) for s in blind_eval.seen}
    for s in blind_roots:
        assert (s.board.tobytes(), s.ply) in seen, s.to_text()


# --- exact-evaluator move choice -----------------------------------------------------


def exact_positions():
    rng = random.Random(8)
    out = []
    while len(out) < 30:
        state = TiltState(4, 4, 3)
        target = rng.randint(2, 12)
        while state.ply < target and not state.is_terminal():
            state = state.play(rng.choice(state.legal_actions()))
        if not state.is_terminal():
            out.append(state)
    return out


def test_exact_evaluator_with_one_simulation_always_picks_a_solver_best_move():
    solver.clear_cache()
    rng = np.random.default_rng(0)
    positions = exact_positions()
    assert len({s.key() for s in positions}) >= 20
    for state in positions:
        best = solver.best_actions(state)
        visits = MCTS(ExactEvaluator(), leaf_batch=1).search(state, 1).visits
        assert select_action(visits, 0, rng) in best, state.to_text()
    # The same evaluator in a whole arena game: every searched move is a best move.
    mod = arena()
    exact = mod.Player("exact", ExactEvaluator(), 1)
    other = mod.Player("exact2", ExactEvaluator(), 1)
    for opening in ([0, 1], [2, 2], [3, 0]):
        record = mod.play_match_game(exact, other, RULES, opening, np.random.default_rng(1))
        check_game_record(record, RULES, opening)
        state = TiltState(*RULES)
        for column in record["moves"]:
            if state.ply >= len(opening):
                assert column in solver.best_actions(state), (record["moves"], state.ply)
            state = state.play(column)


def test_diagnostic_exact_player_vs_rollout_player_score():
    """Diagnostic only: printed, never asserted beyond the game count."""
    mod = arena()
    a = mod.Player("exact", ExactEvaluator(), 8)
    b = mod.Player("rollout", mod.RolloutEvaluator(0), 8)
    result = mod.run_match(a, b, RULES, mod.make_openings(4, 8, 0), 0)
    assert result["games"] == 16
    print(f"\nM8 diagnostic: exact (8 sims) vs rollout (8 sims), 4x4 tilt 3, "
          f"8 openings x 2 seats: a_score = {result['a_score']:.3f}")
