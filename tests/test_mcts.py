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


def test_leaf_batch_above_one_is_not_implemented_yet():
    for batch in (2, 8):
        with pytest.raises(NotImplementedError):
            MCTS(UniformEvaluator(), leaf_batch=batch)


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
