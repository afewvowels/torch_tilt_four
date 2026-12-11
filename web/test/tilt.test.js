// Unit tests for web/tilt.js (M4b). The fixture-driven acceptance checks live
// in M4b.test.js; these cover the rest of the §2.6 surface: checkRules errors,
// pure-function non-mutation, mirrorMoves re-sorting, encode layout, fromBoard
// rejections and the §2.3 reference cases (hand-checked).
import assert from "node:assert/strict";
import test from "node:test";

import {
  EMPTY,
  MAX_INTERVAL,
  P1,
  P2,
  checkRules,
  fours,
  mirrorAction,
  mirrorBoard,
  mirrorMoves,
  rotateCw,
  settle,
  tilt,
  TiltState,
} from "../tilt.js";

const flat = (...rows) => Int8Array.from(rows.flat());

test("constants and defaults match the rules contract", () => {
  assert.equal(P1, 1);
  assert.equal(P2, -1);
  assert.equal(EMPTY, 0);
  assert.equal(MAX_INTERVAL, 8);
  const s = new TiltState();
  assert.equal(s.rows, 7);
  assert.equal(s.cols, 7);
  assert.equal(s.tiltEvery, 0);
  assert.equal(s.ply, 0);
  assert.equal(s.toMove, P1);
  assert.equal(s.outcome, null);
  assert.equal(s.lastTilt, null);
  assert.equal(s.isTerminal(), false);
  assert.equal(s.terminalValue(), null);
  assert.equal(s.pliesUntilTilt(), 0);
  assert.deepEqual(s.board, new Int8Array(49));
});

test("checkRules accepts the contract and names every failure", () => {
  checkRules(7, 7, 0);
  checkRules(6, 7, 0);
  checkRules(4, 4, 2);
  checkRules(9, 9, MAX_INTERVAL);
  assert.throws(() => checkRules(3, 4, 0), /rows/);
  assert.throws(() => checkRules(10, 4, 0), /rows/);
  assert.throws(() => checkRules(4, 3, 0), /cols/);
  assert.throws(() => checkRules(4, 10, 0), /cols/);
  assert.throws(() => checkRules("7", 7, 0), /rows/);
  assert.throws(() => checkRules(4, 4, 1), /tilt_every/);
  assert.throws(() => checkRules(4, 4, 9), /tilt_every/);
  assert.throws(() => checkRules(4, 4, -2), /tilt_every/);
  assert.throws(() => checkRules(4, 4, 2.5), /tilt_every/);
  assert.throws(() => checkRules(4, 4, true), /tilt_every/);
  // Tilt on requires a square board.
  assert.throws(() => checkRules(6, 7, 4), /square/);
});

test("R1 tilt_cw_basic: rotate, settle and the settle moves", () => {
  const board = flat(
    [0, 0, 0, 0],
    [0, 0, 0, 0],
    [0, 0, 1, 0],
    [-1, 1, -1, 1],
  );
  const rotated = rotateCw(board, 4, 4);
  assert.deepEqual(
    rotated,
    flat([-1, 0, 0, 0], [1, 0, 0, 0], [-1, 1, 0, 0], [1, 0, 0, 0]),
  );
  const result = settle(rotated, 4, 4);
  assert.deepEqual(
    result.board,
    flat([-1, 0, 0, 0], [1, 0, 0, 0], [-1, 0, 0, 0], [1, 1, 0, 0]),
  );
  assert.deepEqual(result.moves, [[2, 1, 3, 1]]);
  // tilt(board) is settle(rotateCw(board)) and leaves the input alone.
  const t = tilt(board, 4, 4);
  assert.deepEqual(t.board, result.board);
  assert.deepEqual(t.moves, result.moves);
  assert.deepEqual(
    board,
    flat([0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 1, 0], [-1, 1, -1, 1]),
  );
});

test("rotateCw on a non-square board swaps the dimensions", () => {
  // 4x5: new shape (cols, rows) = (5, 4); new[r][c] = old[rows-1-c][r].
  const board = flat(
    [1, -1, 1, -1, 1],
    [-1, 1, -1, 1, -1],
    [1, -1, 1, -1, 1],
    [-1, 1, -1, 1, -1],
  );
  const rotated = rotateCw(board, 4, 5);
  assert.equal(rotated.length, 20);
  // new[0][0] = old[3][0] = -1; new[0][3] = old[0][0] = 1; new[4][0] = old[3][4] = -1.
  assert.equal(rotated[0 * 4 + 0], -1);
  assert.equal(rotated[0 * 4 + 3], 1);
  assert.equal(rotated[4 * 4 + 0], -1);
});

test("settle compacts floating pieces and records only moved pieces", () => {
  const board = flat(
    [0, 0, 0, 0],
    [0, 0, 1, 0],
    [0, 0, 0, 0],
    [0, 0, -1, 0],
  );
  const result = settle(board, 4, 4);
  assert.deepEqual(
    result.board,
    flat([0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 1, 0], [0, 0, -1, 0]),
  );
  assert.deepEqual(result.moves, [[1, 2, 2, 2]]);
  // A compacted board produces no moves.
  const compact = flat([0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [1, -1, 1, -1]);
  const again = settle(compact, 4, 4);
  assert.deepEqual(again.moves, []);
  assert.deepEqual(again.board, compact);
});

test("settle move order: column ascending, then from_r descending", () => {
  // Two columns with two falling pieces each; moves must come out
  // column 0 first (lowest piece first), then column 2.
  const board = flat(
    [1, 0, -1, 0],
    [-1, 0, 1, 0],
    [0, 0, 0, 0],
    [0, 0, 0, 0],
  );
  const result = settle(board, 4, 4);
  assert.deepEqual(result.moves, [
    [1, 0, 3, 0],
    [0, 0, 2, 0],
    [1, 2, 3, 2],
    [0, 2, 2, 2],
  ]);
});

test("fours finds horizontal, vertical and both diagonals", () => {
  // Horizontal on the bottom row, vertical and diagonals elsewhere.
  const board = flat(
    [0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0],
    [1, 1, 1, 1, 0],
  );
  assert.deepEqual(fours(board, 4, 5), new Set([P1]));
  // 4x4 with P2 vertical in column 0.
  const tall = flat(
    [-1, 0, 0, 0],
    [-1, 0, 0, 0],
    [-1, 0, 0, 0],
    [-1, 0, 0, 0],
  );
  assert.deepEqual(fours(tall, 4, 4), new Set([P2]));
  const diag = flat([1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]);
  assert.deepEqual(fours(diag, 4, 4), new Set([P1]));
  const antiDiag = flat([0, 0, 0, 1], [0, 0, 1, 0], [0, 1, 0, 0], [1, 0, 0, 0]);
  assert.deepEqual(fours(antiDiag, 4, 4), new Set([P1]));
  const both = flat([1, 1, 1, 1], [-1, -1, -1, -1], [0, 0, 0, 0], [0, 0, 0, 0]);
  assert.deepEqual(fours(both, 4, 4), new Set([P1, P2]));
  assert.deepEqual(fours(new Int8Array(16), 4, 4), new Set());
});

test("mirroring: action involution, board flip and move re-sort", () => {
  for (const cols of [4, 6, 7]) {
    for (let a = 0; a < cols; a += 1) {
      assert.equal(mirrorAction(cols, mirrorAction(cols, a)), a);
    }
  }
  const board = flat([1, 0, -1], [0, 0, 0], [-1, 1, 0]);
  assert.deepEqual(mirrorBoard(board, 3, 3), flat([-1, 0, 1], [0, 0, 0], [0, 1, -1]));
  assert.deepEqual(board, flat([1, 0, -1], [0, 0, 0], [-1, 1, 0])); // input untouched
  // Moves given out of settle order come back re-sorted: column ascending,
  // then from_r descending (lowest piece first).
  const moves = [
    [0, 0, 3, 0],
    [0, 2, 3, 2],
    [1, 0, 2, 0],
  ];
  assert.deepEqual(mirrorMoves(4, moves), [
    [0, 1, 3, 1],
    [1, 3, 2, 3],
    [0, 3, 3, 3],
  ]);
  assert.deepEqual(moves[0], [0, 0, 3, 0]); // input untouched
});

test("R2 drop_win_on_tilt_ply: a win on a tilt ply wins without tilting", () => {
  const start = flat(
    [0, 0, 0, 0],
    [-1, 0, 0, 0],
    [-1, 1, 0, 0],
    [-1, 1, 1, 1],
  );
  const state = TiltState.fromBoard(4, 4, 4, start);
  assert.equal(state.ply, 7);
  assert.equal(state.toMove, P2);
  const next = state.play(0);
  assert.equal(next.ply, 8);
  assert.equal(next.outcome, P2);
  assert.equal(next.lastTilt, null);
  assert.equal(next.toMove, P1);
  assert.equal(next.terminalValue(), -1);
  // The winning piece is at (0, 0) and nothing moved: the board is the start
  // board with one extra O on top of column 0.
  assert.deepEqual(
    next.board,
    Int8Array.from([-1, 0, 0, 0, -1, 0, 0, 0, -1, 1, 0, 0, -1, 1, 1, 1]),
  );
});

test("R3/R4/R5 tilt outcomes through play", () => {
  // R3: the tilt gives P1 (not the mover) a four -> outcome P1, value +1 for
  // the side to move (P1).
  const r3 = TiltState.fromBoard(
    5, 5, 4,
    Int8Array.from([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, -1, 0, 0, 0, 0, -1, 0, 0, -1, 0, 1, 1, 0, 1, 1]),
  );
  const r3next = r3.play(4);
  assert.equal(r3next.outcome, P1);
  assert.equal(r3next.toMove, P1);
  assert.equal(r3next.terminalValue(), 1);
  assert.equal(r3next.lastTilt.length, 4);

  // R4: both players get a four after the tilt -> draw.
  const r4 = TiltState.fromBoard(
    5, 5, 4,
    Int8Array.from([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, -1, -1, 0, -1, 0, 1, 1, 0, 1, 1]),
  );
  const r4next = r4.play(4);
  assert.equal(r4next.outcome, 0);
  assert.equal(r4next.terminalValue(), 0);

  // R5: the mover (P2) wins on the tilt; the value from the new side to move
  // (P1) is -1.
  const r5 = TiltState.fromBoard(
    5, 5, 5,
    Int8Array.from([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, -1, -1, 0, 0, -1, 1, 1, 0, 1, -1]),
  );
  const r5next = r5.play(3);
  assert.equal(r5next.outcome, P2);
  assert.equal(r5next.toMove, P1);
  assert.equal(r5next.terminalValue(), -1);
  assert.equal(r5next.lastTilt.length, 6);
});

test("R6 full_board_draw and terminal masks", () => {
  // The §2.3 R6 board: 15 pieces, no four, column 3 open at the top.
  const state = TiltState.fromBoard(4, 4, 0, Int8Array.from([
    1, -1, 1, 0,
    1, -1, 1, -1,
    -1, 1, -1, 1,
    -1, 1, -1, 1,
  ]));
  assert.equal(state.ply, 15);
  assert.equal(state.toMove, P2);
  assert.equal(state.outcome, null);
  const next = state.play(3);
  assert.equal(next.ply, 16);
  assert.equal(next.outcome, 0);
  assert.equal(next.terminalValue(), 0);
  assert.deepEqual(next.legalMask(), new Uint8Array(4));
  assert.deepEqual(next.legalActions(), []);
});

test("encode layout: relative planes, tilt countdown and interval planes", () => {
  // Tilt off: planes 2-3 are all zero.
  const off = new TiltState(4, 4, 0);
  const s1 = off.play(0); // P1 at (3, 0); toMove is P2 now.
  const enc = s1.encode();
  assert.equal(enc.length, 4 * 16);
  // The piece is P1 at (3, 0) = index 12 and toMove is P2, so plane 0
  // (== toMove) must be 0 there and plane 1 (== -toMove = P1) must be 1.
  assert.equal(enc[0 * 16 + 12], 0);
  assert.equal(enc[1 * 16 + 12], 1);
  for (let i = 0; i < 16; i += 1) {
    assert.equal(enc[2 * 16 + i], 0);
    assert.equal(enc[3 * 16 + i], 0);
  }
  assert.deepEqual(s1.legalMask(), Uint8Array.from([1, 1, 1, 1]));

  // Tilt on at 4x4/2: after one ply, until = 1 and interval = 2.
  const on = new TiltState(4, 4, 2).play(0);
  assert.equal(on.pliesUntilTilt(), 1);
  const enc2 = on.encode();
  for (let i = 0; i < 16; i += 1) {
    assert.equal(enc2[2 * 16 + i], 1 / 8);
    assert.equal(enc2[3 * 16 + i], 2 / 8);
  }
  // pliesUntilTilt counts down: at ply 2 (a tilt ply just played) it resets.
  const tilted = on.play(1);
  assert.equal(tilted.pliesUntilTilt(), 2);
});

test("play preserves the source state, including lastTilt arrays", () => {
  const start = new TiltState(4, 4, 2);
  const first = start.play(0);
  const tilted = first.play(0);
  assert.notEqual(tilted, first);
  assert.notEqual(first, start);
  assert.deepEqual(start.board, new Int8Array(16));
  assert.deepEqual(start.moves, []);
  assert.deepEqual(first.moves, [0]);
  assert.deepEqual(tilted.moves, [0, 0]);
  assert.deepEqual(first.board, Int8Array.from(
    [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0],
  ));
  // Mutating the tilted state's lastTilt leaves the fixture of the copy chain
  // untouched: copy() deep-copies it.
  const copy = tilted.copy();
  copy.lastTilt[0][0] = 9;
  assert.equal(tilted.lastTilt[0][0], 0);
  copy.moves.push(99);
  assert.deepEqual(tilted.moves, [0, 0]);
  copy.board[0] = 1;
  assert.equal(tilted.board[0], 0);
});

test("fromBoard rejects invalid positions", () => {
  const ok = Int8Array.from([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, -1, 0, 0]);
  assert.doesNotThrow(() => TiltState.fromBoard(4, 4, 0, ok));
  // Floating piece.
  assert.throws(
    () => TiltState.fromBoard(4, 4, 0, Int8Array.from([0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, -1, 0, 0, 0])),
    /floating/,
  );
  // A four already on the board (counts stay valid: 4 X, 3 O).
  assert.throws(
    () => TiltState.fromBoard(4, 4, 0, Int8Array.from([
      0, 0, 0, 0,
      0, 0, 0, 0,
      -1, -1, -1, 0,
      1, 1, 1, 1,
    ])),
    /four/,
  );
  // Full board, 8/8 counts, no four anywhere (2x2 blocks).
  assert.throws(
    () => TiltState.fromBoard(4, 4, 0, Int8Array.from([
      1, 1, -1, -1,
      -1, -1, 1, 1,
      1, 1, -1, -1,
      -1, -1, 1, 1,
    ])),
    /full/,
  );
  // Wrong piece count difference.
  assert.throws(
    () => TiltState.fromBoard(4, 4, 0, Int8Array.from([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0])),
    /count\(P1\)/,
  );
  // Bad values and wrong length.
  assert.throws(() => TiltState.fromBoard(4, 4, 0, Int8Array.from([2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])), /values/);
  assert.throws(() => TiltState.fromBoard(4, 4, 0, new Int8Array(15)), /Int8Array/);
  assert.throws(() => TiltState.fromBoard(6, 7, 4, new Int8Array(42)), /square/);
});

test("fromMoves and play raise the same errors", () => {
  assert.throws(() => TiltState.fromMoves(4, 4, 0, [0, 0, 0, 0, 0]), /full/);
  assert.throws(() => TiltState.fromMoves(4, 4, 0, [4]), /out of range/);
  assert.throws(() => TiltState.fromMoves(4, 4, 0, [1.5]), /int/);
  assert.throws(() => TiltState.fromMoves(4, 4, 0, [-1]), /out of range/);
  const done = TiltState.fromMoves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0]);
  assert.equal(done.outcome, P1);
  assert.throws(() => done.play(2), /game is over/);
});

test("the mirror identity: mirror ∘ rotate_cw ∘ mirror = rotate_ccw, settle commutes", () => {
  // §2.3: a CCW game is the internal CW game shown mirrored. The identity is
  // exact on square boards (tilting is only defined there).
  const n = 4;
  const b = flat([1, -1, 0, 0], [0, 1, -1, 0], [-1, 0, 0, 1], [0, 0, 1, -1]);
  const mirrored = mirrorBoard(b, n, n);
  const back = mirrorBoard(rotateCw(mirrored, n, n), n, n);
  // rotate_ccw(b)[r][c] = b[c][n-1-r].
  for (let r = 0; r < n; r += 1) {
    for (let c = 0; c < n; c += 1) {
      assert.equal(back[r * n + c], b[c * n + (n - 1 - r)]);
    }
  }
  // Settling commutes with mirroring, moves included.
  const settled = settle(b, n, n);
  const mirroredSettled = settle(mirrored, n, n);
  assert.deepEqual(mirrorBoard(settled.board, n, n), mirroredSettled.board);
  assert.deepEqual(mirrorMoves(n, settled.moves), mirroredSettled.moves);
});