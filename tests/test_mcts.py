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


# --- R42/R46/R47: virtual loss never touches the real N/W -------------------------------


class _TreeSpy(MCTS):
    """Keeps the root and logs every real backup and evaluator call, in order."""

    def __init__(self, evaluator, **kw):
        self.events = []  # ("eval", [state ids]) | ("backup", leaf state id, path, v)
        outer = self

        class _Logged:
            def evaluate(self, states):
                states = list(states)
                outer.events.append(("eval", [id(s) for s in states]))
                return evaluator.evaluate(states)

        super().__init__(_Logged(), **kw)

    def _run_batched(self, root, sims):
        self.root = root
        super()._run_batched(root, sims)

    def _run_serial(self, root, sims):
        self.root = root
        super()._run_serial(root, sims)

    def _backup(self, path, v):
        node, i = path[-1]
        self.events.append(("backup", id(node.children[i].state), list(path), v))
        MCTS._backup(path, v)


def _ledger(events):
    """Per-edge (count, sum) of the real backups, summed in backup order."""
    led = {}
    for ev in events:
        if ev[0] != "backup":
            continue
        _, _, path, v = ev
        for node, i in reversed(path):
            v = -v
            n, w = led.get((id(node), i), (0, 0.0))
            led[(id(node), i)] = (n + 1, w + v)
    return led


def _edges(root):
    stack = [root]
    while stack:
        node = stack.pop()
        if not node.expanded:
            continue
        for i, child in enumerate(node.children):
            yield node, i
            if child is not None:
                stack.append(child)


def _assert_tree_matches_ledger(spy):
    led = _ledger(spy.events)
    seen = 0
    for node, i in _edges(spy.root):
        n, w = led.get((id(node), i), (0, 0.0))
        assert node.N[i] == n and node.W[i] == w, (node.state.moves, i, node.N[i], n, node.W[i], w)
        assert node.VL[i] == 0
        seen += n > 0
    assert seen == len(led)


class _Col0DepthOne:
    """R42 fixture: all prior on column 0; value -0.1 one ply deep, 0 elsewhere."""

    def evaluate(self, states):
        states = list(states)
        pri = np.zeros((len(states), states[0].cols))
        pri[:, 0] = 1.0
        return pri, np.array([-0.1 if len(s.moves) == 1 else 0.0 for s in states])


def test_r42_virtual_loss_leaves_no_float_residue_on_the_root_edge():
    """Batch 2 selects through the root edge holding W = 0.1; the old in-place
    W -= 1 / W += 1 gave 0.09999999999999998 there."""
    out = {}
    for lb in (1, 2):
        spy = _TreeSpy(_Col0DepthOne(), c_puct=10, leaf_batch=lb)
        result = spy.search(TiltState(4, 4, 0), 2)
        assert result.visits.tolist() == [2.0, 0.0, 0.0, 0.0]
        out[lb] = (spy.root.N[0], spy.root.W[0], result.q)
        _assert_tree_matches_ledger(spy)
    assert out[2][1] == 0.1
    assert out[2] == out[1]


@pytest.mark.parametrize("lb,sims", [(2, 30), (8, 64), (8, 61), (5, 97)])
def test_batched_edges_equal_the_real_backup_ledger_with_non_dyadic_values(lb, sims):
    class NonDyadic:
        def evaluate(self, states):
            states = list(states)
            pri, _ = StubEvaluator().evaluate(states)
            return pri, np.array([0.1 * (len(s.moves) % 7) - 0.3 for s in states])

    spy = _TreeSpy(NonDyadic(), leaf_batch=lb)
    result = spy.search(TiltState(5, 5, 3), sims)
    assert result.visits.sum() == sims
    _assert_tree_matches_ledger(spy)


def test_batched_backups_follow_selection_order():
    """After each evaluator call, its leaves are backed up in the call's order."""
    spy = _TreeSpy(StubEvaluator(), leaf_batch=8)
    spy.search(TiltState(7, 7, 4), 64)
    multi = 0
    ev = spy.events
    for k, e in enumerate(ev):
        if e[0] != "eval" or k == 0:
            continue
        backed = [b[1] for b in ev[k + 1 : k + 1 + len(e[1])]]
        assert all(b[0] == "backup" for b in ev[k + 1 : k + 1 + len(e[1])])
        assert backed == e[1]
        multi += len(e[1]) >= 2
    assert multi >= 1


def test_r43_terminal_selection_takes_no_batch_slot():
    """R2 start, root priors {1: .36, 0: .33, 2: .31}, c_puct 4, leaf_batch 2,
    3 sims: one call with move histories [1] then [2]; the column-0 drop win is
    selected and backed up in between; one visit per column 0-2; q = 1/3."""
    calls = []

    class RootPrior:
        def evaluate(self, states):
            states = list(states)
            calls.append([list(s.moves) for s in states])
            pri = np.zeros((len(states), states[0].cols))
            for k, s in enumerate(states):
                if not s.moves:
                    pri[k, [1, 0, 2]] = [0.36, 0.33, 0.31]
                else:
                    legal = s.legal_actions()
                    pri[k, legal] = 1.0 / len(legal)
            return pri, np.zeros(len(states))

    board = np.array([[0, 0, 0, 0], [-1, 0, 0, 0], [-1, 1, 0, 0], [-1, 1, 1, 1]], dtype=np.int8)
    state = TiltState.from_board(4, 4, 4, board)
    spy = _TreeSpy(RootPrior(), c_puct=4, leaf_batch=2)
    result = spy.search(state, 3)
    assert calls == [[[]], [[1], [2]]]
    assert result.visits.tolist() == [1.0, 1.0, 1.0, 0.0]
    assert result.q == pytest.approx(1 / 3)
    backups = [e for e in spy.events if e[0] == "backup"]
    assert [len(b[2]) for b in backups] == [1, 1, 1]
    assert [b[2][0][1] for b in backups] == [0, 1, 2]  # terminal first (selection 2), then [1], [2]
    _assert_tree_matches_ledger(spy)
