"""Unit tests for tiltaz.arena (M8), complementing the grader
tests/milestones/test_M8.py: the pieces the grader reaches only through a
full match, plus the pickling contract the spawn pool depends on."""

import pickle
import random

import numpy as np
import pytest

from tiltaz import arena
from tiltaz.game import TiltState
from tiltaz.mcts import StubEvaluator

RECORD_KEYS = {"moves", "outcome", "plies", "decided_by_tilt", "tilt_trigger"}
MATCH_KEYS = {"a", "b", "rules", "openings", "games", "a_wins", "b_wins", "draws",
              "a_score", "a_as_p1_score", "a_as_p2_score", "decided_by_tilt",
              "records", "seed", "time"}


def test_player_defaults_and_attributes():
    evaluator = StubEvaluator()
    player = arena.Player("p", evaluator, 5)
    assert player.name == "p"
    assert player.evaluator is evaluator
    assert player.sims == 5
    assert player.temperature == 0.0
    assert player.blind is False
    blind = arena.Player("q", evaluator, 2, temperature=0.5, blind=True)
    assert blind.temperature == 0.5 and blind.blind is True


def test_rollout_value_returns_a_float_and_never_touches_the_state():
    state = TiltState(4, 4, 3)
    before = state.key()
    for seed in range(5):
        value = arena.rollout_value(state, random.Random(seed))
        assert isinstance(value, float) and value in (-1.0, 0.0, 1.0)
    assert state.key() == before and not state.is_terminal()


def test_rollout_value_is_seeded():
    state = TiltState.from_moves(4, 4, 3, [0, 1, 2, 0])
    assert (arena.rollout_value(state, random.Random(7))
            == arena.rollout_value(state, random.Random(7)))


def test_rollout_evaluator_stream_follows_its_rng():
    states = [TiltState.from_moves(4, 4, 3, [0, 1, 0, 1]),
              TiltState.from_moves(4, 4, 0, [2, 2, 3, 3, 0, 1])]
    evaluator = arena.RolloutEvaluator(3)
    _, values = evaluator.evaluate(states)
    rng = random.Random(3)
    assert list(values) == [arena.rollout_value(s, rng) for s in states]
    evaluator.reseed(9)
    assert isinstance(evaluator.rng, random.Random)
    _, values2 = evaluator.evaluate(states)
    rng = random.Random(9)
    assert list(values2) == [arena.rollout_value(s, rng) for s in states]


def test_make_openings_returns_distinct_int_lists_of_the_right_length():
    openings = arena.make_openings(5, 6, 2, plies=3)
    assert len(openings) == 6 and len({tuple(o) for o in openings}) == 6
    for o in openings:
        assert isinstance(o, list) and len(o) == 3
        assert all(isinstance(c, int) and 0 <= c < 5 for c in o)


def test_play_match_game_record_has_exactly_the_brief_keys():
    record = arena.play_match_game(arena.Player("a", StubEvaluator(), 4),
                                   arena.Player("b", StubEvaluator(), 4),
                                   (4, 4, 3), [0, 1], np.random.default_rng(0))
    assert set(record) == RECORD_KEYS
    assert isinstance(record["moves"], list)
    assert record["plies"] == len(record["moves"])


def test_the_spawn_task_function_and_players_survive_a_pickle_round_trip():
    """A spawn worker unpickles the task function and the Player copies, so
    everything they carry must be importable by name, not just callable."""
    a = arena.Player("a", arena.RolloutEvaluator(1), 4)
    b = arena.Player("b", arena.RolloutEvaluator(2), 4)
    a2, b2 = pickle.loads(pickle.dumps(a)), pickle.loads(pickle.dumps(b))
    assert a2.name == "a" and b2.name == "b"
    assert a2.evaluator is not a.evaluator  # copies, not aliases
    task = pickle.loads(pickle.dumps(arena._play_one_game))
    assert task is arena._play_one_game
    record = task(a2, b2, (4, 4, 0), [0, 1], 11, 11, 500_011, 1)
    assert set(record) == RECORD_KEYS | {"select_seed", "a_eval_seed",
                                         "b_eval_seed", "a_seat"}


def test_run_match_rejects_a_shared_evaluator_before_pooling():
    shared = arena.RolloutEvaluator(0)
    a = arena.Player("a", shared, 4)
    b = arena.Player("b", shared, 4)
    with pytest.raises(ValueError):
        arena.run_match(a, b, (4, 4, 3), [[0, 1]], 0, jobs=2)


def test_run_match_reports_every_key_and_a_positive_time():
    a = arena.Player("alpha", arena.RolloutEvaluator(1), 2, temperature=1.0)
    b = arena.Player("beta", StubEvaluator(), 2)
    result = arena.run_match(a, b, (4, 4, 3), [[0, 1], [2, 2]], 1)
    assert set(result) == MATCH_KEYS
    assert result["a"] == "alpha" and result["b"] == "beta"
    assert result["games"] == 4 == len(result["records"])
    assert isinstance(result["time"], float) and result["time"] >= 0.0
    assert result["a_wins"] + result["b_wins"] + result["draws"] == 4
    assert tuple(result["rules"]) == (4, 4, 3)
    assert result["openings"] == [[0, 1], [2, 2]]


def test_run_match_with_no_openings_is_empty_but_valid():
    a = arena.Player("a", StubEvaluator(), 2)
    b = arena.Player("b", StubEvaluator(), 2)
    result = arena.run_match(a, b, (4, 4, 0), [], 0, jobs=2)
    assert result["games"] == 0 and result["records"] == []
    assert result["a_score"] == 0.0 and result["a_as_p1_score"] == 0.0


class CountingEvaluator:
    """Stateful and not reseedable: call n puts all prior mass on
    legal[n % len(legal)], value 0 (the grader's CountingEvaluator shape).
    An evaluator whose state carries from game to game plays different
    moves from a fresh one, so this catches shared-player leaks."""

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


def _counting_pair():
    return (arena.Player("count-a", CountingEvaluator(), 4, temperature=0.0),
            arena.Player("count-b", CountingEvaluator(), 4, temperature=0.0))


def test_run_match_gives_every_game_fresh_player_copies_in_both_modes():
    """R51 regression: a stateful evaluator without `reseed` must not carry
    state across games. 4x4 tilt 3, make_openings(4, 8, 0) -> 16 games,
    match seed 5: every record equals a lone play_match_game with
    brand-new players on its recorded seeds, the two job counts give equal
    results, and the parent's evaluators are never touched."""
    rules = (4, 4, 3)
    ops = [[int(c) for c in o] for o in arena.make_openings(4, 8, 0)]
    seed = 5
    results = {}
    for jobs in (1, 2):
        a, b = _counting_pair()
        result = arena.run_match(a, b, rules, ops, seed, jobs=jobs)
        assert a.evaluator.count == 0 and b.evaluator.count == 0
        assert result["games"] == len(result["records"]) == 16
        for g, record in enumerate(result["records"]):
            assert record["select_seed"] == seed * 1_000_003 + g
            fa, fb = _counting_pair()
            p1, p2 = (fa, fb) if g % 2 == 0 else (fb, fa)
            alone = arena.play_match_game(
                p1, p2, rules, ops[g // 2],
                np.random.default_rng(record["select_seed"]))
            assert {k: record[k] for k in RECORD_KEYS} == alone, (jobs, g)
        results[jobs] = result
    one = dict(results[1])
    two = dict(results[2])
    one.pop("time")
    two.pop("time")
    assert one == two