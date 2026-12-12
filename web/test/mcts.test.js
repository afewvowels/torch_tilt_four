// M7 unit tests (implementer's own; the grader is web/test/M7.test.js).
// These pin the behaviours the grader does not reach: the stub evaluator's
// hand-computed values, terminal-root and zero-sim edges, immediate
// cancellation, the progress call count, selectAction's error cases and
// mulberry32's basic properties.
import assert from "node:assert/strict";
import test from "node:test";

import { TiltState } from "../tilt.js";
import { MCTS, mulberry32, selectAction, stubEvaluate } from "../mcts.js";

test("stubEvaluate matches the Python formulas on hand-computed cases", async () => {
  // Empty 4x4, tilt off: ply 0, w = [1+(0%5), 1+(7%5), 1+(14%5), 1+(21%5)]
  // = [1, 3, 5, 2] over 11; no moves -> value (0 - 4)/4 = -1.
  const empty = await stubEvaluate(new TiltState(4, 4, 0));
  assert.deepEqual(empty.priors, Float64Array.of(1 / 11, 3 / 11, 5 / 11, 2 / 11));
  assert.equal(empty.value, -1);

  // After P1 plays column 2: ply 1, w = [2, 4, 1, 3] over 10; moves [2] ->
  // weighted 1*(2+1) = 3 -> (3 - 4)/4 = -0.25.
  const after = await stubEvaluate(new TiltState(4, 4, 0).play(2));
  assert.deepEqual(after.priors, Float64Array.of(0.2, 0.4, 0.1, 0.3));
  assert.equal(after.value, -0.25);

  // The R2 start built from a board: ply is the piece count (7), moves is
  // empty (a fromBoard start counts moves from there, as in Python).
  // w = [1+(7%5), 1+(14%5), 1+(21%5), 1+(28%5)] = [3, 5, 2, 4] over 14.
  const start = Int8Array.of(
    0, 0, 0, 0,
    -1, 0, 0, 0,
    -1, 1, 0, 0,
    -1, 1, 1, 1,
  );
  const r2 = TiltState.fromBoard(4, 4, 4, start);
  assert.equal(r2.ply, 7);
  assert.equal(r2.toMove, -1); // P2 to move
  const r2Eval = await stubEvaluate(r2);
  assert.deepEqual(r2Eval.priors, Float64Array.of(3 / 14, 5 / 14, 2 / 14, 4 / 14));
  assert.equal(r2Eval.value, -1);
});

test("searching a terminal root throws", async () => {
  const terminal = TiltState.fromMoves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0]);
  assert.equal(terminal.isTerminal(), true);
  const search = new MCTS(stubEvaluate, {});
  await assert.rejects(() => search.search(terminal, 4, {}), /terminal/);
});

test("zero simulations expand the root once and return all zeros", async () => {
  let evaluations = 0;
  const search = new MCTS(async (state) => {
    evaluations += 1;
    return stubEvaluate(state);
  }, {});
  const result = await search.search(new TiltState(4, 4, 0), 0, {});
  assert.equal(evaluations, 1); // the root expansion, nothing else
  assert.ok(result.visits instanceof Float64Array);
  assert.deepEqual(result.visits, new Float64Array(4));
  assert.equal(result.q, 0);
  assert.equal(result.stopped, false);
});

test("shouldStop before the first simulation stops immediately", async () => {
  let evaluations = 0;
  const progress = [];
  const search = new MCTS(async (state) => {
    evaluations += 1;
    return stubEvaluate(state);
  }, {});
  const result = await search.search(new TiltState(4, 4, 0), 5, {
    shouldStop: () => true,
    onProgress: (report) => progress.push(report),
    progressEvery: 1,
  });
  assert.equal(evaluations, 1);
  assert.deepEqual(result.visits, new Float64Array(4));
  assert.equal(result.q, 0);
  assert.equal(result.stopped, true);
  assert.deepEqual(progress, []);
});

test("onProgress fires floor(sims/progressEvery) times with the root snapshot", async () => {
  const progress = [];
  const search = new MCTS(stubEvaluate, {});
  const result = await search.search(new TiltState(4, 4, 0), 3, {
    progressEvery: 2,
    onProgress: ({ visits, q, sims }) =>
      progress.push({ visits: Array.from(visits), q, sims }),
  });
  assert.equal(progress.length, 1); // floor(3/2)
  assert.equal(progress[0].sims, 2);
  assert.equal(progress[0].visits.length, 4);
  // The snapshot at sim 2 holds two root visits; the final result holds three.
  assert.equal(progress[0].visits.reduce((a, b) => a + b, 0), 2);
  assert.equal(result.visits.reduce((a, b) => a + b, 0), 3);
  assert.equal(typeof result.q, "number");
});

test("selectAction rejects negative temperature and visitless vectors", () => {
  const rng = mulberry32(7);
  assert.throws(() => selectAction(Float64Array.of(1, 2), -0.5, rng),
    /temperature > 0/);
  assert.throws(() => selectAction(Float64Array.of(0, 0, 0), 1, rng),
    /at least one visit/);
  // Temperature 0 is argmax even when every visit is 0: the lowest index.
  assert.equal(selectAction(Float64Array.of(0, 0, 0), 0, rng), 0);
});

test("mulberry32 is deterministic, in [0, 1) and seed-dependent", () => {
  const a = mulberry32(42);
  const b = mulberry32(42);
  const c = mulberry32(43);
  for (let i = 0; i < 1000; i++) {
    const x = a();
    const y = b();
    assert.equal(x, y);
    assert.ok(x >= 0 && x < 1, `out of range: ${x}`);
    assert.notEqual(c(), x); // different seeds diverge (overwhelmingly likely)
  }
});

test("full columns carry prior and visit zero through the search", async () => {
  // Four drops in column 0 fill it without a four (alternating colours).
  const state = TiltState.fromMoves(4, 4, 0, [0, 0, 0, 0]);
  const evalResult = await stubEvaluate(state);
  assert.equal(evalResult.priors[0], 0);
  // ply 4, w over columns 1..3: 1+((7+4)%5)=2, 1+((14+4)%5)=4, 1+((21+4)%5)=1.
  assert.deepEqual(evalResult.priors, Float64Array.of(0, 2 / 7, 4 / 7, 1 / 7));
  // moves [0,0,0,0]: weighted 1+2+3+4 = 10 -> (10%9 - 4)/4 = -0.75.
  assert.equal(evalResult.value, -0.75);

  const search = new MCTS(stubEvaluate, {});
  const result = await search.search(state, 4, {});
  assert.equal(result.visits[0], 0);
  assert.equal(result.visits.reduce((total, v) => total + v, 0), 4);
});
test("selectAction never falls through to a trailing zero-weight column (R40)", () => {
  assert.equal(selectAction([1, 3, 11, 0], 1, () => 1 - 2 ** -53), 2);
  assert.equal(selectAction([0, 5, 0, 0], 1, () => 1 - 2 ** -53), 1);
});

test("mulberry32 keeps a 32-bit state and still yields the pinned stream (R41)", () => {
  // Reference: the textbook recurrence with an explicitly wrapped state.
  const ref = (seed) => {
    let a = seed >>> 0;
    return () => {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  };
  const got = mulberry32(1);
  const want = ref(1);
  // Past the 4,917,760-draw point where an unwrapped state used to diverge.
  for (let i = 0; i < 5_000_000; i++) {
    const g = got();
    const w = want();
    if (g !== w) assert.fail(`draw ${i}: ${g} !== ${w}`);
  }
});
