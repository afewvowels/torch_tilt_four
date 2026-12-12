import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

import { P1, TiltState } from "../tilt.js";

test("serial JS search matches every committed Python search fixture", async () => {
  const { MCTS, stubEvaluate } = await import("../mcts.js");
  const url = new URL("../../tests/fixtures/search.json", import.meta.url);
  const cases = JSON.parse(readFileSync(url, "utf8"));
  assert.ok(Array.isArray(cases) && cases.length > 0);

  for (const fixture of cases) {
    const { name, rows, cols, tilt_every: interval, start_board: start, moves } = fixture;
    let state = start === null
      ? new TiltState(rows, cols, interval)
      : TiltState.fromBoard(rows, cols, interval, Int8Array.from(start));
    for (const column of moves) state = state.play(column);

    const search = new MCTS(async (leaf) => {
      assert.equal(leaf.isTerminal(), false, name);
      return stubEvaluate(leaf);
    }, { cPuct: fixture.c_puct });
    const result = await search.search(state, fixture.sims, {});
    assert.deepEqual(result.visits, Float64Array.from(fixture.visits), name);
    assert.ok(Math.abs(result.q - fixture.q) <= 1e-12,
      `${name}: expected q ${fixture.q}, got ${result.q}`);
    assert.equal(result.stopped, false, name);
  }
});

test("search checks cancellation before simulation six and reports each progress interval", async () => {
  const { MCTS } = await import("../mcts.js");
  // Uniform priors and zero values cycle through the four columns in order.
  for (const stopAfterFive of [true, false]) {
    let checks = 0;
    let evaluations = 0;
    let timerRan = false;
    const progress = [];
    const search = new MCTS(async () => {
      if (evaluations++ === 0) setTimeout(() => { timerRan = true; }, 0);
      return { priors: new Float64Array(4).fill(0.25), value: 0 };
    }, {});
    const result = await search.search(new TiltState(4, 4, 0), 9, {
      progressEvery: 2,
      yieldEvery: 2,
      shouldStop: () => checks++ === 5 && stopAfterFive,
      onProgress: ({ visits, q, sims }) => {
        progress.push({ visits: Array.from(visits), q, sims });
        if (sims === 4) assert.equal(timerRan, true, "search should yield to a timer");
      },
    });

    const expected = [
      { visits: [1, 1, 0, 0], q: 0, sims: 2 },
      { visits: [1, 1, 1, 1], q: 0, sims: 4 },
      { visits: [2, 2, 1, 1], q: 0, sims: 6 },
      { visits: [2, 2, 2, 2], q: 0, sims: 8 },
    ];
    assert.deepEqual(progress, stopAfterFive ? expected.slice(0, 2) : expected);
    assert.deepEqual(result.visits, Float64Array.from(stopAfterFive
      ? [2, 1, 1, 1]
      : [3, 2, 2, 2]));
    assert.equal(result.q, 0);
    assert.equal(result.stopped, stopAfterFive);
    assert.equal(checks, stopAfterFive ? 6 : 9);
    assert.equal(evaluations, stopAfterFive ? 6 : 10);
  }
});

test("action selection breaks argmax ties by index and samples only positive visit weights", async () => {
  const { selectAction, mulberry32 } = await import("../mcts.js");
  const rng = mulberry32(1);
  assert.deepEqual([rng(), rng(), rng()], [
    0.6270739405881613, 0.002735721180215478, 0.5274470399599522,
  ]);
  for (const [visits, expected] of [
    [[0, 5, 5, 1], 1],
    [[5, 5, 0], 0],
    [[0, 3, 0, 7], 3],
  ]) {
    assert.equal(selectAction(Float64Array.from(visits), 0, rng), expected);
  }

  for (const [temperature, fractions] of [
    [1, [0, 0.25, 0, 0.75, 0]],
    [0.5, [0, 0.1, 0, 0.9, 0]],
  ]) {
    const seeded = mulberry32(12345);
    const visits = Float64Array.of(0, 1, 0, 3, 0);
    const counts = [0, 0, 0, 0, 0];
    for (let i = 0; i < 4096; i++) {
      const action = selectAction(visits, temperature, seeded);
      assert.ok(action === 1 || action === 3, `sampled column ${action}`);
      counts[action]++;
    }
    for (const action of [1, 3]) {
      assert.ok(Math.abs(counts[action] / 4096 - fractions[action]) < 0.03,
        `temperature ${temperature}: counts ${counts}`);
    }
  }

  assert.equal(selectAction(Float64Array.of(0, 1, 0, 3, 0), 1, () => 0), 1);
});

test("terminal states have no legal actions even with open columns", () => {
  const terminal = TiltState.fromMoves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0]);
  assert.deepEqual(terminal.legalActions(), []);
});

test("copy preserves the R3 terminal win for the non-mover", () => {
  const board = Int8Array.of(
    0, 0, 0, 0, 0,
    0, 0, 0, 0, 0,
    -1, 0, 0, 0, 0,
    -1, 0, 0, -1, 0,
    1, 1, 0, 1, 1,
  );
  const copy = TiltState.fromBoard(5, 5, 4, board).play(4).copy();
  assert.equal(copy.outcome, P1);
  assert.equal(copy.isTerminal(), true);
  assert.equal(copy.terminalValue(), 1);
});

test("fromBoard keeps its own board when the caller mutates the input", () => {
  const original = Int8Array.of(
    0, 0, 0, 0,
    0, 0, 0, 0,
    0, 0, 0, 0,
    1, -1, 0, 0,
  );
  const input = original.slice();
  const state = TiltState.fromBoard(4, 4, 0, input);
  input[12] = 0;
  input[14] = 1;
  assert.deepEqual(state.board, original);
});

const execFileAsync = promisify(execFile);

function runPython(source) {
  const root = new URL("../../", import.meta.url);
  const venvPython = new URL(".venv/bin/python", root);
  const python = existsSync(venvPython) ? fileURLToPath(venvPython) : "python3";
  return execFileAsync(python, ["-c", source], {
    cwd: root,
    encoding: "utf8",
    timeout: 20_000,
  });
}

test("NetEvaluator batches encodings and uses both heads with masked priors and no gradients", () => {
  return runPython(`
import math

import numpy as np
import torch

from tiltaz.game import TiltState
from tiltaz.mcts import NetEvaluator

states = [
    TiltState.from_moves(4, 5, 0, [1, 1, 1, 1]),
    TiltState.from_moves(4, 5, 0, [3, 3, 3, 3, 0]),
]
logits = [[0.0, 9.0, 1.0, 2.0, -1.0], [2.0, -1.0, 0.0, 9.0, 1.0]]
values = [[0.5], [-0.75]]
encoded = np.stack([state.encode() for state in states])

class FixedNet(torch.nn.Module):
    def forward(self, batch):
        assert not torch.is_grad_enabled()
        np.testing.assert_allclose(batch.cpu().numpy(), encoded, rtol=0, atol=0, strict=True)
        return (
            torch.tensor(logits, device=batch.device),
            torch.tensor(values, device=batch.device),
        )

device = "cuda" if torch.cuda.is_available() else "cpu"
with torch.enable_grad():
    priors, actual_values = NetEvaluator(FixedNet(), device=device).evaluate(states)

expected = []
for row, illegal in zip(logits, [1, 3]):
    weights = [0.0 if col == illegal else math.exp(logit) for col, logit in enumerate(row)]
    expected.append([weight / sum(weights) for weight in weights])
assert priors.shape == (2, 5)
assert priors[0, 1] == priors[1, 3] == 0.0
np.testing.assert_allclose([sum(row) for row in priors], [1.0, 1.0], rtol=0, atol=1e-12)
np.testing.assert_allclose(priors, expected, rtol=0, atol=1e-12)
assert actual_values.shape == (2,)
np.testing.assert_allclose(actual_values, [0.5, -0.75], rtol=0, atol=0)
`);
});

test("Python root noise uses successive Dirichlet draws from the caller's generator", () => {
  return runPython(`
import numpy as np

from tiltaz.game import TiltState
from tiltaz.mcts import MCTS, UniformEvaluator

state = TiltState.from_moves(4, 5, 0, [1, 1, 1, 1])
fraction = 0.4
search = MCTS(UniformEvaluator(), dirichlet_alpha=0.7, dirichlet_frac=fraction)
caller = np.random.default_rng(742)
reference = np.random.default_rng(742)

for _ in range(2):
    draw = reference.dirichlet([0.7] * 4)
    expected = [0.0] * 5
    for column, noise in zip([0, 2, 3, 4], draw):
        expected[column] = (1.0 - fraction) / 4 + fraction * noise
    result = search.search(state, 1, add_noise=True, rng=caller)
    assert result.priors[1] == 0.0
    np.testing.assert_allclose(result.priors, expected, rtol=0, atol=1e-12)
`);
});
