"""Unit tests for tiltaz.mcts beyond the M6a grader: NetEvaluator, argument
checks, select_action errors and the search.json generator."""

import json
from pathlib import Path

import numpy as np
import pytest
import torch

from scripts.make_fixtures import _document_bytes, make_search
from tiltaz.game import TiltState
from tiltaz.mcts import MCTS, NetEvaluator, StubEvaluator, UniformEvaluator, select_action

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


class TinyNet(torch.nn.Module):
    """logits [B, cols] and value [B, 1]; records whether grad was enabled."""

    def __init__(self, rows, cols):
        super().__init__()
        self.policy = torch.nn.Linear(4 * rows * cols, cols)
        self.value = torch.nn.Linear(4 * rows * cols, 1)
        self.grad_seen = []

    def forward(self, x):
        self.grad_seen.append(torch.is_grad_enabled())
        flat = x.flatten(1)
        return self.policy(flat), torch.tanh(self.value(flat))


def test_net_evaluator_masks_normalises_and_runs_without_grad():
    torch.manual_seed(0)
    net = TinyNet(6, 7)
    states = [TiltState.from_moves(6, 7, 0, [0] * 6 + [3]), TiltState(6, 7, 0)]
    priors, values = NetEvaluator(net).evaluate(states)
    assert net.grad_seen == [False]
    assert not net.training
    assert priors.dtype == values.dtype == np.float64
    assert priors.shape == (2, 7) and values.shape == (2,)
    assert priors[0, 0] == 0.0 and np.all(priors[1] > 0)
    np.testing.assert_allclose(priors.sum(axis=1), 1.0, rtol=0, atol=1e-12)
    assert np.all(np.abs(values) <= 1)


def test_net_evaluator_drives_a_search():
    torch.manual_seed(1)
    state = TiltState.from_moves(4, 4, 3, [1, 2])
    result = MCTS(NetEvaluator(TinyNet(4, 4))).search(state, 32)
    assert result.visits.sum() == 32 and -1 <= result.q <= 1


@pytest.mark.parametrize("bad", [0, -1, True, 1.5])
def test_leaf_batch_must_be_a_positive_int(bad):
    with pytest.raises(ValueError):
        MCTS(UniformEvaluator(), leaf_batch=bad)


class _Recorder:
    """Wraps an evaluator and records the size of every call."""

    def __init__(self, inner):
        self.inner = inner
        self.sizes = []

    def evaluate(self, states):
        states = list(states)
        self.sizes.append(len(states))
        return self.inner.evaluate(states)


@pytest.mark.parametrize("batch", [2, 8, 100])
def test_leaf_batch_above_one_searches_exactly_sims(batch):
    """M6b replaced M6a's NotImplementedError: any int >= 1 is accepted."""
    rec = _Recorder(StubEvaluator())
    result = MCTS(rec, leaf_batch=batch).search(TiltState(5, 5, 3), 37)
    assert result.visits.sum() == 37
    assert rec.sizes[0] == 1 and max(rec.sizes) <= batch and min(rec.sizes) >= 1
    assert sum(rec.sizes[1:]) <= 37


def test_batched_zero_sims_makes_only_the_root_call():
    rec = _Recorder(StubEvaluator())
    result = MCTS(rec, leaf_batch=8).search(TiltState(4, 4, 0), 0)
    assert rec.sizes == [1] and result.visits.sum() == 0 and result.q == 0.0


def test_batched_terminal_only_selections_make_no_empty_call():
    """R2 (4x4, tilt 4): column 0 is a drop win. With a prior of 1 on it every
    selection after the first reaches the same terminal child, so after the
    root no evaluator call is needed at all (and none may be empty)."""

    class WinPrior:
        def __init__(self):
            self.sizes = []

        def evaluate(self, states):
            states = list(states)
            self.sizes.append(len(states))
            pri = np.zeros((len(states), states[0].cols))
            pri[:, 0] = 1.0
            return pri, np.zeros(len(states))

    board = np.array([[0, 0, 0, 0], [-1, 0, 0, 0], [-1, 1, 0, 0], [-1, 1, 1, 1]], dtype=np.int8)
    state = TiltState.from_board(4, 4, 4, board)
    assert state.play(0).is_terminal()
    ev = WinPrior()
    result = MCTS(ev, leaf_batch=8).search(state, 20)
    assert ev.sizes == [1]
    assert result.visits.tolist() == [20.0, 0.0, 0.0, 0.0] and result.q == 1.0


def test_net_evaluator_drives_a_batched_search_in_one_forward_per_batch():
    torch.manual_seed(2)
    net = TinyNet(5, 5)
    state = TiltState(5, 5, 3)
    result = MCTS(NetEvaluator(net), leaf_batch=8).search(state, 40)
    assert result.visits.sum() == 40 and -1 <= result.q <= 1
    assert len(net.grad_seen) < 41  # fewer forwards than root + 40 serial calls


def test_zero_sims_returns_root_priors_and_no_visits():
    state = TiltState(4, 4, 3)
    result = MCTS(StubEvaluator()).search(state, 0)
    assert result.visits.tolist() == [0.0] * 4 and result.q == 0.0
    np.testing.assert_allclose(result.priors.sum(), 1.0)


def test_select_action_rejects_negative_temperature_and_no_visits():
    rng = np.random.default_rng(0)
    with pytest.raises(ValueError):
        select_action(np.array([1.0, 2.0]), -1.0, rng)
    with pytest.raises(ValueError):
        select_action(np.zeros(3), 1.0, rng)


def test_select_action_small_temperature_does_not_overflow():
    rng = np.random.default_rng(0)
    visits = np.array([400.0, 399.0, 0.0])
    assert select_action(visits, 0.01, rng) in (0, 1)


def test_search_fixture_is_deterministic_and_committed():
    first, second = make_search(), make_search()
    assert _document_bytes(first) == _document_bytes(second)
    assert (FIXTURES / "search.json").read_bytes() == _document_bytes(first)
    names = [case["name"] for case in first]
    assert len(names) == len(set(names))
    assert json.loads(_document_bytes(first)) == first
