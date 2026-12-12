"""M6b acceptance tests: batched leaf evaluation with virtual loss (`MCTS(leaf_batch > 1)`).

Expected results come from values worked out inside this file:
- root visits and root q are rebuilt from what a recording evaluator saw (each
  evaluated leaf is one simulation; its value, signed by its depth, lands on the
  root edge of its first move), so any virtual loss left behind shows up;
- `reference_batched_search` is an independent re-implementation of the BRIEF M6b
  rules (virtual loss N += 1, W -= 1 on every edge of the path; a selection that
  reaches a leaf node already pending closes the batch; values backed up after the
  call; the last batch shortened so exactly `sims` simulations are backed up). It is
  only used on the empty 7x7 board, where no terminal leaf can be reached, so the
  open question of how a terminal leaf counts against the batch never arises.

The file also holds the test promises due by M6b (`test_promise_*`).
"""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from tiltaz.game import TiltState

ROOT = Path(__file__).resolve().parents[2]
SEARCH_JSON = ROOT / "tests" / "fixtures" / "search.json"
GLYPH = {".": 0, "X": 1, "O": -1}

# SPEC §2.3 reference starts (size, tilt_every, board text, the decisive column).
R_STARTS = {
    "R2": (4, 4, ".... O... OX.. OXXX", 0),
    "R3": (5, 4, "..... ..... O.... O..O. XX.XX", 4),
    "R4": (5, 4, "..... ..... ..... OO.O. XX.XX", 4),
    "R5": (5, 5, "..... ..... XX... OO..O XX.XO", 3),
}


def mcts_api():
    from tiltaz import mcts

    return mcts


def board_state(text, size, tilt_every):
    flat = [GLYPH[ch] for ch in "".join(text.split())]
    assert len(flat) == size * size
    board = np.array(flat, dtype=np.int8).reshape(size, size)
    return TiltState.from_board(size, size, tilt_every, board)


def r_start(name):
    size, interval, text, _ = R_STARTS[name]
    return board_state(text, size, interval)


# --- independent evaluators -----------------------------------------------------------


def stub_eval(state):
    """BRIEF M6a StubEvaluator formula, written out independently."""
    weights = [0.0] * state.cols
    for a in state.legal_actions():
        weights[a] = float(1 + ((a * 7 + state.ply) % 5))
    total = sum(weights)
    value = ((sum((i + 1) * (m + 1) for i, m in enumerate(state.moves)) % 9) - 4) / 4
    return [w / total for w in weights], value


def uniform_eval(state):
    legal = state.legal_actions()
    priors = [0.0] * state.cols
    for a in legal:
        priors[a] = 1.0 / len(legal)
    return priors, 0.0


class Recording:
    """Evaluator that answers with `single(state)` and records every call's states."""

    def __init__(self, single):
        self.single = single
        self.calls = []

    def evaluate(self, states):
        states = list(states)
        self.calls.append(states)
        out = [self.single(s) for s in states]
        priors = np.array([p for p, _ in out], dtype=np.float64)
        values = np.array([v for _, v in out], dtype=np.float64)
        return priors, values


def batched(evaluator, state, sims, leaf_batch=8, c_puct=1.5, **kwargs):
    mcts = mcts_api()
    result = mcts.MCTS(evaluator, c_puct=c_puct, leaf_batch=leaf_batch).search(
        state, sims, **kwargs)
    visits = np.asarray(result.visits)
    assert visits.dtype == np.float64 and visits.shape == (state.cols,)
    return result, visits


# --- independent batched reference ---------------------------------------------------


class Node:
    def __init__(self, state):
        self.state = state
        self.actions = None

    def expand(self, priors):
        self.actions = self.state.legal_actions()
        self.P = [float(priors[a]) for a in self.actions]
        self.N = [0.0] * len(self.actions)
        self.W = [0.0] * len(self.actions)
        self.children = [None] * len(self.actions)


def reference_batched_search(state, sims, evaluate, leaf_batch, c_puct=1.5):
    """Returns (visits, q, calls) where calls lists each evaluator call's `moves` lists
    in order (the root call first). Raises if a terminal leaf is reached."""
    root = Node(state)
    root.expand(evaluate(state)[0])
    calls = [[list(state.moves)]]
    done = 0
    while done < sims:
        pending = []
        for _ in range(min(leaf_batch, sims - done)):
            node, path = root, []
            while node.actions is not None:
                total = sum(node.N)
                best = choice = None
                for i in range(len(node.actions)):
                    n = node.N[i]
                    q = node.W[i] / n if n > 0 else 0.0
                    score = q + c_puct * node.P[i] * math.sqrt(total + 1) / (1 + n)
                    if best is None or score > best:
                        best, choice = score, i
                if node.children[choice] is None:
                    node.children[choice] = Node(node.state.play(node.actions[choice]))
                path.append((node, choice))
                node = node.children[choice]
            if node.state.is_terminal():
                raise AssertionError("reference reached a terminal leaf; pick another case")
            if any(node is leaf for _, leaf in pending):
                break  # same tree node already pending: batch closes, no virtual loss kept
            for parent, i in path:
                parent.N[i] += 1
                parent.W[i] -= 1
            pending.append((path, node))
        calls.append([list(leaf.state.moves) for _, leaf in pending])
        for path, _ in pending:
            for parent, i in path:
                parent.N[i] -= 1
                parent.W[i] += 1
        for path, leaf in pending:
            priors, value = evaluate(leaf.state)
            leaf.expand(priors)
            for parent, i in reversed(path):
                value = -value
                parent.N[i] += 1
                parent.W[i] += value
        done += len(pending)
    visits = [0.0] * state.cols
    for a, n in zip(root.actions, root.N):
        visits[a] = n
    return visits, sum(root.W) / sum(root.N), calls


def root_totals_from_calls(state, calls):
    """Root N and W per column implied by the evaluated leaves alone (no terminal
    leaves): every leaf is one simulation; its value v (leaf side to move) reaches
    the root edge as v * (-1)**depth, from the root mover's view."""
    base = len(state.moves)
    n = [0.0] * state.cols
    w = [0.0] * state.cols
    for call in calls[1:]:
        for leaf in call:
            depth = len(leaf.moves) - base
            assert depth >= 1 and list(leaf.moves[:base]) == list(state.moves)
            _, value = stub_eval(leaf)
            n[leaf.moves[base]] += 1
            w[leaf.moves[base]] += value * (-1) ** depth
    return n, w


# --- acceptance: search.json with leaf_batch=1 ----------------------------------------


def test_search_json_replays_exactly_with_leaf_batch_1():
    mcts = mcts_api()
    cases = json.loads(SEARCH_JSON.read_bytes())
    assert isinstance(cases, list) and len(cases) >= 4
    for case in cases:
        rows, cols, interval = case["rows"], case["cols"], case["tilt_every"]
        if case["start_board"] is None:
            state = TiltState(rows, cols, interval)
        else:
            board = np.array(case["start_board"], dtype=np.int8).reshape(rows, cols)
            state = TiltState.from_board(rows, cols, interval, board)
        for column in case["moves"]:
            state = state.play(column)
        recorder = Recording(stub_eval)
        result = mcts.MCTS(recorder, c_puct=case["c_puct"], leaf_batch=1).search(
            state, case["sims"], add_noise=False)
        assert np.asarray(result.visits).tolist() == case["visits"], case["name"]
        assert abs(result.q - case["q"]) <= 1e-12, case["name"]
        # The serial path: one state per evaluator call.
        assert all(len(call) == 1 for call in recorder.calls), case["name"]


# --- acceptance: recording evaluator on the empty 7x7 board ----------------------------


@pytest.mark.parametrize("tilt_every", [0, 4], ids=["7x7-tilt-off", "7x7-tilt4"])
def test_empty_7x7_batches_are_distinct_bounded_and_leave_no_virtual_loss(tilt_every):
    state = TiltState(7, 7, tilt_every)
    recorder = Recording(stub_eval)
    result, visits = batched(recorder, state, 64, leaf_batch=8)
    calls = recorder.calls
    # Root expansion: one call with the root alone.
    assert len(calls[0]) == 1 and calls[0][0].key() == state.key()
    sizes = [len(call) for call in calls]
    assert max(sizes[1:]) >= 2, sizes
    assert max(sizes) <= 8, sizes
    for call in calls:
        assert len({tuple(s.moves) for s in call}) == len(call), [s.moves for s in call]
        assert not any(s.is_terminal() for s in call)
    # No terminal leaf is reachable this shallow, so each evaluated leaf is one
    # simulation and nothing else is: exactly 64 of them.
    assert sum(sizes[1:]) == 64, sizes
    assert visits.sum() == 64
    # Root edges hold exactly the real backups (no virtual loss left over).
    want_n, want_w = root_totals_from_calls(state, calls)
    assert visits.tolist() == want_n
    assert result.q == pytest.approx(sum(want_w) / 64, abs=1e-12)


def test_first_batch_spreads_over_all_seven_root_columns_by_virtual_loss():
    """Worked by hand: after the root expansion every edge is unvisited (score > 0).
    A pending edge carries N=1, W=-1, so q=-1 and its score
    -1 + 1.5 * p * sqrt(total+1) / 2 is negative (p <= 5/19, total <= 7), while each
    unvisited edge scores > 0. So selections 1..7 take the 7 columns once each, and the
    8th reaches an already-pending child: the batch closes with exactly 7 leaves."""
    state = TiltState(7, 7, 0)
    recorder = Recording(stub_eval)
    batched(recorder, state, 64, leaf_batch=8)
    first = recorder.calls[1]
    assert sorted(s.moves for s in first) == [[c] for c in range(7)]


@pytest.mark.parametrize("tilt_every", [0, 4], ids=["7x7-tilt-off", "7x7-tilt4"])
@pytest.mark.parametrize(("sims", "leaf_batch"), [(64, 8), (61, 8), (50, 3), (300, 8)])
def test_batched_search_matches_independent_reference(tilt_every, sims, leaf_batch):
    """Batches are keyed by tree node, not board: on the tilt-4 board the reference puts
    two transposed nodes with equal boards in one call (checked below), so an
    implementation that de-duplicates by board closes those batches early and fails."""
    state = TiltState(7, 7, tilt_every)
    if tilt_every == 4 and sims == 64:
        calls = reference_batched_search(state, sims, stub_eval, leaf_batch)[2]
        assert any(len({TiltState.from_moves(7, 7, 4, m).key() for m in call}) < len(call)
                   for call in calls)
    want_visits, want_q, want_calls = reference_batched_search(
        state, sims, stub_eval, leaf_batch)
    recorder = Recording(stub_eval)
    result, visits = batched(recorder, state, sims, leaf_batch=leaf_batch)
    assert visits.tolist() == want_visits
    assert visits.sum() == sims  # the last batch is shortened
    assert abs(result.q - want_q) <= 1e-12
    got_calls = [sorted(list(s.moves) for s in call) for call in recorder.calls]
    assert got_calls == [sorted(call) for call in want_calls]


# --- acceptance: still finds wins and the M6a value-sign positions ---------------------


WIN_IN_ONE = [
    pytest.param(TiltState.from_moves(6, 7, 0, [0, 1, 0, 1, 0, 2]), [0], id="6x7-vertical"),
    pytest.param(TiltState.from_moves(6, 7, 0, [1, 1, 2, 2, 3, 6]), [0, 4], id="6x7-open-three"),
    pytest.param(r_start("R2"), [0], id="R2-drop-win"),
]


@pytest.mark.parametrize(("state", "wins"), WIN_IN_ONE)
def test_leaf_batch_8_finds_a_drop_win_in_one(state, wins):
    mcts = mcts_api()
    # The win really is a drop win for the side to move.
    for column in state.legal_actions():
        child = state.play(column)
        is_win = child.outcome == state.to_move and child.last_tilt is None
        assert is_win == (column in wins), column
    result, visits = batched(mcts.UniformEvaluator(), state, 800, leaf_batch=8)
    assert visits.sum() == 800
    assert mcts.select_action(visits, 0, np.random.default_rng(0)) in wins, visits.tolist()
    assert result.q > 0.5


# The M6a literal value-sign positions (4x4; text top row first, tilt_every, best columns).
POSITIONS = [
    ("O X . .  O X . .  X X . O  X O O X", 3, [2]),
    ("O . . .  O X . .  X O X X  O X X O", 3, [1]),
    (".... .... XXX. OOO.", 3, [3]),
    (".... O... O... OXXX", 3, [0]),
    ("O... XO.. OOX. XXX.", 3, [3]),
    (".... X.OX XOOX OOXX", 0, [3]),
    (".... OX.. OXX. OOXX", 0, [0]),
    (".... ..O. XOO. XXOX", 0, [2]),
    (".... OXX. OOO. XXXO", 0, [3]),
    ("..X. .XXO OXOO XXOO", 0, [1, 3]),
]


@pytest.mark.parametrize(("text", "interval", "best"), POSITIONS,
                         ids=[f"t{p[1]}-{i}" for i, p in enumerate(POSITIONS)])
def test_leaf_batch_8_finds_the_forced_move_on_m6a_literal_positions(text, interval, best):
    mcts = mcts_api()
    state = board_state(text, 4, interval)
    result, visits = batched(mcts.UniformEvaluator(), state, 800, leaf_batch=8)
    assert visits.sum() == 800
    top = set(np.flatnonzero(visits == visits.max()).tolist())
    assert top <= set(best), visits.tolist()
    assert mcts.select_action(visits, 0, np.random.default_rng(0)) in best


# --- acceptance: terminal states never reach the evaluator -----------------------------


@pytest.mark.parametrize("sims", [64, 61])
@pytest.mark.parametrize("name", ["R2", "R3", "R4", "R5"])
def test_no_terminal_state_reaches_the_evaluator_with_leaf_batch_8(name, sims):
    state = r_start(name)
    column = R_STARTS[name][3]
    assert state.play(column).is_terminal()
    recorder = Recording(stub_eval)
    result, visits = batched(recorder, state, sims, leaf_batch=8)
    assert recorder.calls and all(recorder.calls)
    for call in recorder.calls:
        assert not any(s.is_terminal() for s in call), [s.moves for s in call]
        assert len(call) <= 8
        assert len({tuple(s.moves) for s in call}) == len(call)
    assert visits.sum() == sims  # terminal leaves count as simulations too
    assert visits[column] >= 1  # the terminal child was reached
    evaluated = sum(len(call) for call in recorder.calls[1:])
    assert evaluated <= sims - visits[column]  # the terminal edge never needs a call
    assert -1.0 <= result.q <= 1.0


class NeverCalled:
    """Evaluator that fails the test if the search ever sends it anything."""

    def evaluate(self, states):
        raise AssertionError(f"evaluator called with {[list(s.moves) for s in states]}")


@pytest.mark.parametrize("name", ["R2", "R5"])
def test_terminal_root_raises_value_error_with_leaf_batch_8(name):
    """SPEC MCTS.search contract: a terminal root raises ValueError, batched path too.

    (May already pass on the M6a serial code; it guards the batched path from skipping it.)
    """
    terminal = r_start(name).play(R_STARTS[name][3])
    assert terminal.is_terminal()
    mcts = mcts_api()
    with pytest.raises(ValueError):
        mcts.MCTS(NeverCalled(), leaf_batch=8).search(terminal, 16)


def root_prior_evaluator(root, prior):
    """The given prior (dict column -> p) at `root`, uniform with value 0 elsewhere."""

    def single(s):
        if s.key() == root.key() and list(s.moves) == list(root.moves):
            priors = [0.0] * s.cols
            for a, p in prior.items():
                priors[a] = p
            return priors, 0.0
        return uniform_eval(s)

    return Recording(single)


@pytest.mark.parametrize("leaf_batch", [1, 8])  # 1: the serial path agrees with the hand math
def test_terminal_loss_is_backed_up_at_once_so_the_next_selection_avoids_it(leaf_batch):
    """R3, root prior 0.8 on column 4 (the tilt that hands the opponent a four: a
    terminal loss for the root mover) and 0.2 on column 2, sims=2, one batch.
    Sim 1 scores col 4 at 1.5*0.8 = 1.2 > 0.3, plays it: terminal, backed up at once,
    so col 4 holds N=1, W=-1. Sim 2: col 2 scores 1.5*0.2*sqrt(2) ~ 0.42, col 4
    -1 + 1.5*0.8*sqrt(2)/2 ~ -0.15, the rest 0: it picks col 2. An implementation
    that delays the terminal backup and puts no virtual loss on it takes col 4 again."""
    state = r_start("R3")
    lost = state.play(4)
    assert lost.is_terminal() and lost.terminal_value() == 1.0  # -1 for the root mover
    recorder = root_prior_evaluator(state, {4: 0.8, 2: 0.2})
    result, visits = batched(recorder, state, 2, leaf_batch=leaf_batch)
    assert visits.tolist() == [0.0, 0.0, 1.0, 0.0, 1.0]
    assert len(recorder.calls) == 2
    assert [list(s.moves) for s in recorder.calls[0]] == [list(state.moves)]
    assert [list(s.moves) for s in recorder.calls[1]] == [list(state.moves) + [2]]
    # Root q: (-1 from the loss, -0 from the evaluated leaf) / 2.
    assert result.q == pytest.approx(-0.5, abs=1e-12)


@pytest.mark.parametrize("leaf_batch", [1, 8])  # 1: the serial path agrees with the hand math
def test_terminal_win_is_backed_up_at_once_and_chosen_again(leaf_batch):
    """R2, root prior 0.6 on column 0 (the drop win) and 0.4 on column 1, sims=2.
    Sim 1 plays col 0 (0.9 > 0.6): terminal, backed up at once as N=1, W=+1. Sim 2:
    col 0 scores 1 + 1.5*0.6*sqrt(2)/2 ~ 1.64 > col 1's 1.5*0.4*sqrt(2) ~ 0.85, so
    it plays the win again and nothing beyond the root is evaluated. An
    implementation that delays the backup and leaves a virtual loss on the terminal
    edge scores it -1 + 0.64 ~ -0.36 and sends col 1 to the evaluator."""
    state = r_start("R2")
    won = state.play(0)
    assert won.is_terminal() and won.terminal_value() == -1.0  # +1 for the root mover
    recorder = root_prior_evaluator(state, {0: 0.6, 1: 0.4})
    result, visits = batched(recorder, state, 2, leaf_batch=leaf_batch)
    assert visits.tolist() == [2.0, 0.0, 0.0, 0.0]
    assert result.q == 1.0
    assert len(recorder.calls) == 1  # the root only


# --- test promises due by M6b ----------------------------------------------------------


def ExactNet(rows, cols, seed):
    """Deterministic policy/value net whose float32 outputs are exact dyadic numbers:
    logits = <x, Wp[a]>, value = <x, Wv> / 256 with small integer weights."""
    import torch

    class _Net(torch.nn.Module):
        def __init__(self):
            super().__init__()
            gen = np.random.default_rng(seed)
            wp = gen.integers(-3, 4, size=(cols, 4, rows, cols)).astype(np.float32)
            wv = gen.integers(-3, 4, size=(4, rows, cols)).astype(np.float32)
            self.wp = torch.nn.Parameter(torch.from_numpy(wp))
            self.wv = torch.nn.Parameter(torch.from_numpy(wv))
            self.np_wp, self.np_wv = wp.astype(np.float64), wv.astype(np.float64)
            self.grad_flags = []
            self.inputs = []

        def forward(self, x):
            self.grad_flags.append(torch.is_grad_enabled())
            self.inputs.append(x.detach().cpu().numpy().copy())
            logits = torch.einsum("bprc,aprc->ba", x, self.wp)
            value = torch.einsum("bprc,prc->b", x, self.wv) / 256
            return logits, value.unsqueeze(1)

    return _Net()


def expected_head_outputs(net, state):
    x = state.encode().astype(np.float64)
    logits = np.einsum("prc,aprc->a", x, net.np_wp)
    value = float(np.einsum("prc,prc->", x, net.np_wv)) / 256
    legal = state.legal_actions()
    priors = np.zeros(state.cols)
    top = max(logits[a] for a in legal)
    for a in legal:
        priors[a] = math.exp(logits[a] - top)
    return priors / priors.sum(), value


NET_STATES = [
    TiltState.from_moves(6, 7, 0, [0, 0, 0, 0, 0, 0, 3, 6, 6]),  # column 0 full, O to move
    TiltState.from_moves(6, 7, 0, [2, 2, 5, 1]),  # X to move
]


def test_promise_net_evaluator_runs_no_grad_masks_illegal_and_normalises():
    """(from the M6a test review)"""
    import torch

    mcts = mcts_api()
    net = ExactNet(6, 7, seed=3)
    evaluator = mcts.NetEvaluator(net)
    assert torch.is_grad_enabled()
    priors, values = evaluator.evaluate(NET_STATES)
    assert torch.is_grad_enabled()  # no leak of the no-grad mode to the caller
    assert net.grad_flags == [False]  # one forward pass, under no-grad
    priors = np.asarray(priors)
    assert priors.shape == (2, 7) and np.asarray(values).shape == (2,)
    assert priors[0, 0] == 0.0  # the full column gets exactly zero
    assert np.all(priors[1] > 0)
    np.testing.assert_allclose(priors.sum(axis=1), [1.0, 1.0], rtol=0, atol=1e-12)


def test_promise_net_evaluator_uses_both_heads_exactly():
    """(from R33 / M6a)"""
    mcts = mcts_api()
    net = ExactNet(6, 7, seed=3)
    want = [expected_head_outputs(net, s) for s in NET_STATES]
    # The fixture really discriminates: distinct non-uniform priors, opposite-sign values.
    assert not np.allclose(want[0][0], want[1][0])
    assert all(np.ptp(p[p > 0]) > 0.01 for p, _ in want)
    assert want[0][1] * want[1][1] < 0 and want[0][1] != -want[1][1]
    priors, values = mcts.NetEvaluator(net).evaluate(NET_STATES)
    assert len(net.inputs) == 1
    batch = net.inputs[0]
    assert batch.dtype == np.float32
    np.testing.assert_array_equal(batch, np.stack([s.encode() for s in NET_STATES]))
    np.testing.assert_allclose(np.asarray(priors), [p for p, _ in want], rtol=0, atol=1e-12)
    assert np.asarray(values, dtype=np.float64).tolist() == [v for _, v in want]
    # Swapping the order swaps the rows.
    priors2, values2 = mcts.NetEvaluator(net).evaluate(NET_STATES[::-1])
    np.testing.assert_allclose(np.asarray(priors2), [want[1][0], want[0][0]], rtol=0, atol=1e-12)
    assert np.asarray(values2, dtype=np.float64).tolist() == [want[1][1], want[0][1]]


@pytest.mark.parametrize("leaf_batch", [1, 8])
def test_promise_root_noise_consumes_the_callers_generator(leaf_batch):
    """(from R34 / M6a) Two searches sharing one rng get two successive Dirichlet draws."""
    mcts = mcts_api()
    state = TiltState.from_moves(6, 7, 0, [0] * 6 + [3, 4])  # column 0 full
    legal = state.legal_actions()
    base = np.array(stub_eval(state)[0])
    search = mcts.MCTS(mcts.StubEvaluator(), c_puct=1.5, dirichlet_alpha=1.0,
                       dirichlet_frac=0.25, leaf_batch=leaf_batch)
    rng = np.random.default_rng(2024)
    first = np.asarray(search.search(state, 16, add_noise=True, rng=rng).priors)
    second = np.asarray(search.search(state, 16, add_noise=True, rng=rng).priors)
    check = np.random.default_rng(2024)
    for got in (first, second):
        eta = check.dirichlet(np.full(len(legal), 1.0))
        want = np.zeros(state.cols)
        want[legal] = 0.75 * base[legal] + 0.25 * eta
        np.testing.assert_allclose(got, want, rtol=0, atol=1e-12)
    assert not np.allclose(first, second)
