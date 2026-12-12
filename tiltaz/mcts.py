"""PUCT Monte Carlo tree search (SPEC M6a; port of Hex M5's serial rules).

The JS port (M7) copies these rules.

Evaluator interface: an object with `evaluate(states: list[TiltState]) ->
(priors, values)`, where `priors` is np.float64 [B, cols] (masked to the
legal columns and normalised) and `values` is np.float64 [B], each from that
state's side to move. Actions are columns; there are no canonical maps.

Search rules (all exact):
- The root is expanded with one evaluator call that is not a simulation. A
  terminal root raises ValueError. With `add_noise`, root priors become
  (1-frac)*P + frac*Dirichlet(alpha) over the legal columns (ascending),
  drawn from the numpy Generator `rng`.
- Each edge stores N, W (from the perspective of the player who made the
  move) and P. Score = q + c_puct * p * sqrt(total + 1) / (1 + n), q = W/N
  (0 if N == 0), total = sum of the children's N; actions are scanned in
  ascending column order and the first strict maximum wins (np.argmax
  returns the first maximum).
- A leaf is a node not yet expanded. A terminal leaf (a drop win, or a tilt
  that ends the game) has value terminal_value() and needs no evaluator
  call; it is a simulation.
- Backup: v = leaf value from the leaf's side to move; the edge into the leaf
  gets W += -v, the edge above it W += v, and so on (tilting plies are
  ordinary plies: the side to move always alternates).
- leaf_batch == 1 is the serial path above. leaf_batch > 1 (M6b) batches
  up to leaf_batch leaves per evaluator call using virtual loss; see
  MCTS._run_batched for the exact rules.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from tiltaz.game import TiltState


@dataclass
class SearchResult:
    """visits: root child N per column (float64 [cols], 0 for full columns);
    q: sum(W)/sum(N) over the root children (root side to move's view);
    priors: root priors after noise (float64 [cols])."""

    visits: np.ndarray
    q: float
    priors: np.ndarray


# --- evaluators ----------------------------------------------------------------


class StubEvaluator:
    """Deterministic test evaluator, mirrored in JS (`stubEvaluate`).

    w[a] = 1 + ((a*7 + ply) % 5) over legal columns, priors w / sum(w);
    value = ((sum((i+1)*(m+1) for i, m in enumerate(moves)) % 9) - 4) / 4.
    """

    def evaluate(self, states):
        states = list(states)
        cols = states[0].cols if states else 0
        priors = np.zeros((len(states), cols), dtype=np.float64)
        values = np.zeros(len(states), dtype=np.float64)
        for i, s in enumerate(states):
            w = np.zeros(s.cols, dtype=np.float64)
            for a in s.legal_actions():
                w[a] = 1 + ((a * 7 + s.ply) % 5)
            priors[i] = w / w.sum()
            values[i] = ((sum((j + 1) * (m + 1) for j, m in enumerate(s.moves)) % 9) - 4) / 4
        return priors, values


class UniformEvaluator:
    """Uniform priors over the legal columns, value 0."""

    def evaluate(self, states):
        states = list(states)
        cols = states[0].cols if states else 0
        priors = np.zeros((len(states), cols), dtype=np.float64)
        for i, s in enumerate(states):
            legal = s.legal_actions()
            priors[i, legal] = 1.0 / len(legal)
        return priors, np.zeros(len(states), dtype=np.float64)


class NetEvaluator:
    """Wraps a policy/value net: `net(x) -> (logits [B, cols], value [B, 1] or [B])`.

    Stacks `encode()` into one float32 batch, runs one forward pass under
    torch.no_grad(), sets illegal logits to -inf and softmaxes (in float64).
    The caller's net is moved to `device` and left in eval mode (inference
    only), so pass a net nothing else needs — a trainer sharing it would
    find it moved and switched (Hex does the same; R35). Pick `device` with
    torch.cuda.is_available() at the call site; the default is CPU.
    """

    def __init__(self, net, device="cpu"):
        import torch

        self.device = torch.device(device)
        self.net = net.to(self.device)
        self.net.eval()

    def evaluate(self, states):
        import torch

        states = list(states)
        x = torch.from_numpy(np.stack([s.encode() for s in states])).to(self.device)
        masks = torch.from_numpy(np.stack([s.legal_mask() for s in states]).astype(bool)).to(self.device)
        with torch.no_grad():
            logits, values = self.net(x)
            logits = logits.to(torch.float64).masked_fill(~masks, float("-inf"))
            probs = torch.softmax(logits, dim=1)
        priors = probs.cpu().numpy().astype(np.float64)
        values = values.reshape(len(states)).to(torch.float64).cpu().numpy()
        return priors, np.asarray(values, dtype=np.float64)


# --- tree ----------------------------------------------------------------------


class _Node:
    __slots__ = ("state", "expanded", "actions", "P", "N", "W", "VL", "children")

    def __init__(self, state: TiltState):
        self.state = state
        self.expanded = False
        self.actions = None  # np.int64 legal columns, ascending
        self.P = self.N = self.W = self.VL = None
        self.children = None

    def expand(self, priors):
        acts = self.state.legal_actions()
        self.actions = np.array(acts, dtype=np.int64)
        self.P = np.asarray(priors, dtype=np.float64)[self.actions].copy()
        k = len(acts)
        self.N = np.zeros(k, dtype=np.float64)
        self.W = np.zeros(k, dtype=np.float64)
        # Pending (virtual-loss) visits, kept apart from the real N/W (R42):
        # selection sees N + VL visits and W - VL value; only _backup touches N/W.
        self.VL = np.zeros(k, dtype=np.float64)
        self.children = [None] * k
        self.expanded = True

    def select(self, c_puct: float) -> int:
        """Index (into self.actions) of the best edge: first strict maximum.

        Virtual loss counts as VL extra visits worth -1 each. VL is all zero on
        the serial path, so N + 0 and W - 0 are exactly the M6a values."""
        n = self.N + self.VL
        w = self.W - self.VL
        q = np.zeros_like(n)
        np.divide(w, n, out=q, where=n > 0)
        total = float(n.sum())  # sums of small integers: exact
        score = q + c_puct * self.P * math.sqrt(total + 1) / (1 + n)
        return int(np.argmax(score))


class MCTS:
    def __init__(self, evaluator, c_puct=1.5, dirichlet_alpha=1.0, dirichlet_frac=0.25, leaf_batch=1):
        if isinstance(leaf_batch, bool) or int(leaf_batch) != leaf_batch or leaf_batch < 1:
            raise ValueError(f"leaf_batch must be an int >= 1, got {leaf_batch!r}")
        self.evaluator = evaluator
        self.c_puct = float(c_puct)
        self.dirichlet_alpha = float(dirichlet_alpha)
        self.dirichlet_frac = float(dirichlet_frac)
        self.leaf_batch = int(leaf_batch)

    def _descend(self, root):
        """One selection from the root: (path of (node, edge index), leaf)."""
        node = root
        path = []
        while node.expanded:
            i = node.select(self.c_puct)
            child = node.children[i]
            if child is None:
                child = _Node(node.state.play(int(node.actions[i])))
                node.children[i] = child
            path.append((node, i))
            node = child
        return path, node

    @staticmethod
    def _backup(path, v):
        for node, i in reversed(path):
            v = -v
            node.N[i] += 1
            node.W[i] += v

    def _run_serial(self, root, sims):
        """M6a: one selection, one evaluator call (or terminal value), one backup."""
        for _ in range(sims):
            path, leaf = self._descend(root)
            if leaf.state.is_terminal():
                value = float(leaf.state.terminal_value())
            else:
                priors, values = self.evaluator.evaluate([leaf.state])
                leaf.expand(priors[0])
                value = float(values[0])
            self._backup(path, value)

    def _run_batched(self, root, sims):
        """M6b: up to leaf_batch pending leaves per evaluator call, kept apart by
        virtual loss: VL += 1 on every edge of a pending path, which selection
        reads as N += 1, W -= 1 from that edge's mover's view. Real N/W change
        only through _backup, so undoing virtual loss leaves no float residue
        (R42), and a terminal backup sharing an edge with a pending path stays
        exact.

        - A terminal leaf is backed up at once (no virtual loss), counts as a
          simulation and takes no slot in the call.
        - A selection reaching a leaf node already pending in this batch (same
          tree node; transposed nodes are distinct) closes the batch early.
        - Pending + done never exceeds `sims`, so exactly `sims` simulations
          are backed up (the last batch is shortened).
        - After the call all virtual losses are undone, then the real values
          are expanded and backed up in selection order.
        """
        done = 0
        while done < sims:
            pending = []  # (path, leaf) in selection order
            while len(pending) < self.leaf_batch and done + len(pending) < sims:
                path, leaf = self._descend(root)
                if leaf.state.is_terminal():
                    self._backup(path, float(leaf.state.terminal_value()))
                    done += 1
                    continue
                if any(leaf is other for _, other in pending):
                    break  # duplicate node: no virtual loss was applied; close the batch
                for node, i in path:
                    node.VL[i] += 1
                pending.append((path, leaf))
            if not pending:
                continue
            priors, values = self.evaluator.evaluate([leaf.state for _, leaf in pending])
            for path, _ in pending:
                for node, i in path:
                    node.VL[i] -= 1
            for k, (path, leaf) in enumerate(pending):
                leaf.expand(priors[k])
                self._backup(path, float(values[k]))
            done += len(pending)

    def search(self, state: TiltState, sims: int, add_noise: bool = False, rng=None) -> SearchResult:
        if state.is_terminal():
            raise ValueError("cannot search a terminal state")
        cols = state.cols
        root = _Node(state)
        pri, _ = self.evaluator.evaluate([state])
        root.expand(pri[0])
        if add_noise:
            if rng is None:
                rng = np.random.default_rng()
            eta = rng.dirichlet(np.full(len(root.actions), self.dirichlet_alpha))
            frac = self.dirichlet_frac
            root.P = (1 - frac) * root.P + frac * eta

        if self.leaf_batch == 1:
            self._run_serial(root, int(sims))
        else:
            self._run_batched(root, int(sims))

        visits = np.zeros(cols, dtype=np.float64)
        visits[root.actions] = root.N
        # Sequential Python sums (exact for N; left-to-right for W, as the spec's formula).
        total_n = sum(root.N.tolist())
        q = float(sum(root.W.tolist()) / total_n) if total_n > 0 else 0.0
        priors_out = np.zeros(cols, dtype=np.float64)
        priors_out[root.actions] = root.P
        return SearchResult(visits=visits, q=q, priors=priors_out)


def select_action(visits, temperature, rng) -> int:
    """Temperature 0: argmax (lowest index on ties). Otherwise sample with
    probability proportional to visits ** (1/temperature) from numpy `rng`."""
    v = np.asarray(visits, dtype=np.float64)
    if temperature == 0:
        return int(np.argmax(v))
    if temperature < 0 or not v.max() > 0:
        raise ValueError("sampling needs temperature > 0 and at least one visit")
    scaled = v / v.max()  # avoids overflow for small temperatures
    p = scaled ** (1.0 / float(temperature))
    p = p / p.sum()
    return int(rng.choice(len(v), p=p))
