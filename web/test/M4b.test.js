import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  mirrorAction,
  mirrorBoard,
  mirrorMoves,
  rotateCw,
  settle,
  tilt,
  TiltState,
} from "../tilt.js";

function readCases(filename) {
  const url = new URL(`../../tests/fixtures/${filename}`, import.meta.url);
  const cases = JSON.parse(readFileSync(url, "utf8"));
  assert.ok(Array.isArray(cases) && cases.length > 0, filename);
  return cases;
}

test("every game fixture replays with the recorded starting state and ply results", () => {
  for (const fixture of readCases("games.json")) {
    const { name, rows, cols, tilt_every: interval, start_board: start, moves } = fixture;
    let state = start === null
      ? new TiltState(rows, cols, interval)
      : TiltState.fromBoard(rows, cols, interval, Int8Array.from(start));
    assert.equal(state.ply, fixture.start_ply, `${name} starting ply`);
    assert.equal(state.toMove, fixture.start_to_move, `${name} starting player`);
    assert.deepEqual(state.board, Int8Array.from(start ?? Array(rows * cols).fill(0)), name);

    for (const [index, action] of moves.entries()) {
      const ply = fixture.start_ply + index + 1;
      const label = `${name}, ply ${ply}`;
      const toMove = ply % 2 === 0 ? 1 : -1;
      const outcome = fixture.outcomes[index];
      state = state.play(action);

      assert.equal(state.ply, ply, label);
      assert.equal(state.toMove, toMove, label);
      assert.deepEqual(state.board, Int8Array.from(fixture.boards[index]), label);
      assert.equal(state.outcome, outcome, label);
      assert.deepEqual(state.lastTilt, fixture.last_tilts[index], label);
      assert.equal(state.lastTilt !== null, fixture.tilted[index], label);
      assert.equal(state.isTerminal(), outcome !== null, label);
      const value = outcome === null || outcome === 0 ? outcome : outcome * toMove;
      assert.equal(state.terminalValue(), value, label);
    }
    assert.equal(state.terminalValue(), fixture.terminal_value, name);
  }
});

test("every settle and encode fixture matches its recorded rotation, falls, planes, mask, or mirror", () => {
  for (const fixture of readCases("settle.json")) {
    const { name, kind, rows, cols, board, rotated, settled, moves } = fixture;
    const expectedBoard = Int8Array.from(settled);
    const settleInput = kind === "tilt" ? rotated : board;
    assert.equal(kind === "tilt" || kind === "settle", true, name);
    if (kind === "tilt") {
      assert.deepEqual(rotateCw(Int8Array.from(board), rows, cols), Int8Array.from(rotated), name);
      const result = tilt(Int8Array.from(board), rows, cols);
      assert.deepEqual(result.board, expectedBoard, `${name} tilt board`);
      assert.deepEqual(result.moves, moves, `${name} tilt moves`);
    }
    const result = settle(Int8Array.from(settleInput), rows, cols);
    assert.deepEqual(result.board, expectedBoard, `${name} settled board`);
    assert.deepEqual(result.moves, moves, `${name} settle moves`);
  }

  for (const fixture of readCases("encode.json")) {
    const { name, kind, rows, cols, tilt_every: interval } = fixture;
    switch (kind) {
      case "encode": {
        const state = TiltState.fromMoves(rows, cols, interval, fixture.moves);
        assert.equal(state.toMove, fixture.to_move, name);
        assert.equal(state.pliesUntilTilt(), fixture.plies_until_tilt, name);
        assert.deepEqual(state.encode(), Float32Array.from(fixture.planes), `${name} planes`);
        assert.deepEqual(state.legalMask(), Uint8Array.from(fixture.legal_mask), `${name} mask`);
        break;
      }
      case "mirror": {
        assert.deepEqual(
          fixture.display_moves.map((action) => mirrorAction(cols, action)),
          fixture.internal_moves,
          name,
        );

        let state = new TiltState(rows, cols, interval);
        for (const [index, action] of fixture.internal_moves.entries()) {
          const label = `${name}, ply ${index + 1}`;
          state = state.play(action);
          assert.deepEqual(
            mirrorBoard(state.board, rows, cols),
            Int8Array.from(fixture.display_boards[index]),
            label,
          );
          const displayFalls = state.lastTilt === null ? null : mirrorMoves(cols, state.lastTilt);
          assert.deepEqual(displayFalls, fixture.display_settle[index], label);
        }
        break;
      }
      default:
        assert.fail(`${name}: unknown encode fixture kind ${kind}`);
    }
  }
});

test("play rejects full columns and finished games, preserves its source, and fromBoard rejects floating pieces", () => {
  const fullColumn = TiltState.fromMoves(4, 4, 0, [0, 0, 0, 0]);
  assert.throws(() => fullColumn.play(0), Error);

  // P1 has a vertical four in column 0. Column 2 is empty.
  const finished = TiltState.fromMoves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0]);
  assert.throws(() => finished.play(2), Error);

  const start = new TiltState(4, 4, 2);
  const first = start.play(0);
  const tilted = first.play(0);
  const next = tilted.play(2);

  assert.deepEqual(start.board, new Int8Array(16));
  assert.deepEqual(start.moves, []);
  assert.equal(start.ply, 0);
  assert.equal(start.toMove, 1);

  const firstBoard = new Int8Array(16);
  firstBoard[12] = 1;
  assert.deepEqual(first.board, firstBoard);
  assert.deepEqual(first.moves, [0]);
  assert.equal(first.ply, 1);
  assert.equal(first.toMove, -1);
  assert.equal(first.lastTilt, null);

  const tiltedBoard = Int8Array.from([
    0, 0, 0, 0,
    0, 0, 0, 0,
    0, 0, 0, 0,
    1, -1, 0, 0,
  ]);
  assert.deepEqual(tilted.board, tiltedBoard);
  assert.deepEqual(tilted.moves, [0, 0]);
  assert.equal(tilted.ply, 2);
  assert.equal(tilted.toMove, 1);
  assert.equal(tilted.outcome, null);
  assert.deepEqual(tilted.lastTilt, [[0, 0, 3, 0], [0, 1, 3, 1]]);
  tiltedBoard[14] = 1;
  assert.deepEqual(next.board, tiltedBoard);
  assert.deepEqual(next.moves, [0, 0, 2]);
  assert.equal(next.lastTilt, null);

  // The colours and counts are valid, but the top piece has a gap below it.
  const floating = Int8Array.from([
    0, 0, 0, 0,
    1, 0, 0, 0,
    0, 0, 0, 0,
    -1, 0, 0, 0,
  ]);
  assert.throws(() => TiltState.fromBoard(4, 4, 0, floating), Error);
});
