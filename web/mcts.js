// PUCT Monte Carlo tree search (SPEC M7). The JS port of tiltaz/mcts.py:
// it mirrors the Python search line for line in behaviour — same selection
// formula evaluated in the same order, same tie rule (first maximum in
// ascending column order), same backup (negate at every ply, tilting plies
// included), same terminal handling, same evaluator interface. The search is
// serial (leaf_batch = 1) and has no Dirichlet noise, so the Python
// leaf_batch = 1 search and this port are bit-identical on the shared
// fixtures (tests/fixtures/search.json).
//
// Evaluator interface: `evaluate(state)` is async and returns
// {priors: Float64Array (column order, length cols), value} — the value is
// from the state's side to move, in [-1, 1]. Illegal columns carry prior 0.
//
// Pure JS: no DOM, no Node APIs (setTimeout is a browser global).

// The standard 32-bit mulberry32 PRNG: rng() returns [0, 1).
export function mulberry32(seed) {
  let a = seed | 0;
  return function () {
    a = (a + 0x6d2b79f5) | 0; // keep the state 32-bit (R41)
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Deterministic test evaluator, mirroring tiltaz.mcts.StubEvaluator for one
// state: w[a] = 1 + ((a*7 + ply) % 5) over legal columns, priors w / sum(w);
// value = ((sum((j+1) * (m+1) for j, m in enumerate(moves)) % 9) - 4) / 4.
// `moves` counts from this state's start (a fromBoard state's moves start
// empty, exactly as in Python). Async like every evaluator the search
// accepts.
export async function stubEvaluate(state) {
  const weights = new Float64Array(state.cols);
  let total = 0;
  for (const a of state.legalActions()) {
    weights[a] = 1 + ((a * 7 + state.ply) % 5);
    total += weights[a];
  }
  const priors = new Float64Array(state.cols);
  for (let a = 0; a < state.cols; a++) {
    priors[a] = weights[a] / total;
  }
  let weighted = 0;
  for (let j = 0; j < state.moves.length; j++) {
    weighted += (j + 1) * (state.moves[j] + 1);
  }
  const value = ((weighted % 9) - 4) / 4;
  return { priors, value };
}

// One tree node. Mirrors tiltaz.mcts._Node: per-edge arrays over the
// ascending legal columns, N/W from the perspective of the player who made
// the move into the edge.
class _Node {
  constructor(state) {
    this.state = state;
    this.expanded = false;
    this.actions = null; // legal columns, ascending
    this.P = null;
    this.N = null;
    this.W = null;
    this.children = null;
  }

  expand(priors) {
    const acts = this.state.legalActions();
    const k = acts.length;
    this.actions = acts;
    this.P = new Float64Array(k);
    this.N = new Float64Array(k);
    this.W = new Float64Array(k);
    for (let i = 0; i < k; i++) {
      this.P[i] = priors[acts[i]];
    }
    this.children = new Array(k).fill(null);
    this.expanded = true;
  }

  // Index (into this.actions) of the best edge: the first maximum of
  // q + cPuct * P * sqrt(total + 1) / (1 + N), evaluated left to right in
  // that exact order (np.argmax keeps the first maximum). q = W/N, 0 if N=0.
  select(cPuct) {
    let total = 0;
    for (let i = 0; i < this.N.length; i++) {
      total += this.N[i];
    }
    const sqrtTotal = Math.sqrt(total + 1);
    let best = 0;
    let bestScore = -Infinity;
    for (let i = 0; i < this.N.length; i++) {
      const n = this.N[i];
      const q = n > 0 ? this.W[i] / n : 0;
      const score = q + cPuct * this.P[i] * sqrtTotal / (1 + n);
      if (score > bestScore) {
        best = i;
        bestScore = score;
      }
    }
    return best;
  }
}

export class MCTS {
  // `evaluate` is the async evaluator; see the module header.
  constructor(evaluate, { cPuct = 1.5 } = {}) {
    this.evaluate = evaluate;
    this.cPuct = cPuct;
  }

  // Serial PUCT search. Returns {visits, q, stopped}:
  // - visits: Float64Array [cols], root child N per column (0 for full
  //   columns);
  // - q: sum(W)/sum(N) over the root children, sequential left-to-right sums
  //   (the spec formula's order), from the root side to move's perspective
  //   (0 if no simulation ran);
  // - stopped: true when shouldStop() ended the search early.
  //
  // The root is expanded by one evaluator call that is not a simulation; a
  // terminal root throws. shouldStop() is checked before each simulation.
  // onProgress({visits, q, sims}) fires every progressEvery completed
  // simulations. Every yieldEvery simulations the search awaits a macrotask,
  // so the worker's message loop can deliver a cancel/search/load between
  // simulations. A terminal leaf is valued by terminalValue() with no
  // evaluator call and still counts as a simulation.
  async search(state, sims, options = {}) {
    const {
      onProgress,
      shouldStop,
      progressEvery = 16,
      yieldEvery = 16,
    } = options;
    if (state.isTerminal()) {
      throw new Error("cannot search a terminal state");
    }
    const cols = state.cols;
    const total = Math.trunc(sims); // Python: range(int(sims))
    const root = new _Node(state);
    const rootEval = await this.evaluate(state);
    root.expand(rootEval.priors);

    let stopped = false;
    for (let done = 0; done < total; done++) {
      if (shouldStop !== undefined && shouldStop()) {
        stopped = true;
        break;
      }
      // Descend: pick the best edge at every expanded node, creating child
      // nodes on the way (mirrors MCTS._descend).
      const path = [];
      let node = root;
      while (node.expanded) {
        const i = node.select(this.cPuct);
        let child = node.children[i];
        if (child === null) {
          child = new _Node(node.state.play(node.actions[i]));
          node.children[i] = child;
        }
        path.push([node, i]);
        node = child;
      }
      // Leaf value: a terminal leaf (a drop win, or a tilt that ends the
      // game) needs no evaluator call.
      let v;
      if (node.state.isTerminal()) {
        v = node.state.terminalValue();
      } else {
        const leafEval = await this.evaluate(node.state);
        node.expand(leafEval.priors);
        v = leafEval.value;
      }
      // Backup: negate at every ply, starting at the edge into the leaf
      // (mirrors MCTS._backup; tilting plies are ordinary plies).
      for (let k = path.length - 1; k >= 0; k--) {
        const [nd, i] = path[k];
        v = -v;
        nd.N[i] += 1;
        nd.W[i] += v;
      }
      const completed = done + 1;
      if (onProgress !== undefined && completed % progressEvery === 0) {
        onProgress({
          visits: rootVisits(root, cols),
          q: rootQ(root),
          sims: completed,
        });
      }
      if (completed % yieldEvery === 0) {
        await new Promise((resolve) => setTimeout(resolve, 0));
      }
    }
    return { visits: rootVisits(root, cols), q: rootQ(root), stopped };
  }
}

// Root visits per column and root q, shared by the result and the progress
// reports.
function rootVisits(root, cols) {
  const visits = new Float64Array(cols);
  for (let i = 0; i < root.actions.length; i++) {
    visits[root.actions[i]] = root.N[i];
  }
  return visits;
}

function rootQ(root) {
  let total = 0;
  let wSum = 0;
  for (let i = 0; i < root.N.length; i++) {
    total += root.N[i];
    wSum += root.W[i];
  }
  return total > 0 ? wSum / total : 0;
}

// Temperature 0: argmax (lowest index on ties). Otherwise sample with
// probability proportional to visits ** (1/temperature) using `rng` (which
// returns [0, 1)). Mirrors tiltaz.mcts.select_action: the visits are scaled
// by the maximum first (avoids overflow for small temperatures), and the
// draw never lands on a zero-visit column.
export function selectAction(visits, temperature, rng) {
  const len = visits.length;
  if (temperature === 0) {
    let best = 0;
    let bestV = visits[0];
    for (let i = 1; i < len; i++) {
      if (visits[i] > bestV) {
        best = i;
        bestV = visits[i];
      }
    }
    return best;
  }
  let maxV = 0;
  for (let i = 0; i < len; i++) {
    if (visits[i] > maxV) {
      maxV = visits[i];
    }
  }
  if (temperature < 0 || !(maxV > 0)) {
    throw new Error("sampling needs temperature > 0 and at least one visit");
  }
  const expo = 1 / temperature;
  const weights = new Float64Array(len);
  let total = 0;
  for (let i = 0; i < len; i++) {
    const w = Math.pow(visits[i] / maxV, expo);
    weights[i] = w;
    total += w;
  }
  let x = rng() * total;
  let lastPositive = 0;
  for (let i = 0; i < len; i++) {
    if (weights[i] > 0) {
      lastPositive = i;
    }
    x -= weights[i];
    if (x < 0) {
      return i;
    }
  }
  // Rounding fallback (R40): never a zero-weight column.
  return lastPositive;
}