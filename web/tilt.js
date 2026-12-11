// Tilt Four rules (SPEC §2.3 / §2.6). The Python reference is tiltaz/game.py;
// this file mirrors it exactly: same ply order, same settle-move order, same
// errors (thrown as Error). Boards are Int8Array(rows * cols), row-major:
// board[r * cols + c], r = row from the top, c = column from the left.
// Gravity always points down (higher r) until a tilt: every `tiltEvery` plies
// the board turns 90 degrees clockwise (rotateCw) and every piece falls in the
// new direction of gravity (settle). P1 = 1 moves first, P2 = -1, EMPTY = 0.
//
// Pure module: no DOM, no Node APIs, no mutation of any input.

export const P1 = 1;
export const P2 = -1;
export const EMPTY = 0;
export const MAX_INTERVAL = 8;

const MIN_SIZE = 4;
const MAX_SIZE = 9;
const N_PLANES = 4; // encoding planes; `encode` builds them (M2).

function checkDim(name, v) {
  if (!Number.isInteger(v)) {
    throw new Error(`${name} must be an int, got ${JSON.stringify(v)}`);
  }
  if (v < MIN_SIZE || v > MAX_SIZE) {
    throw new Error(`${name} must be in [${MIN_SIZE}, ${MAX_SIZE}], got ${JSON.stringify(v)}`);
  }
  return v;
}

export function checkRules(rows, cols, tiltEvery) {
  // Validate a rules tuple; every failure is an Error naming the argument.
  // rows and cols are ints in [MIN_SIZE, MAX_SIZE]; tiltEvery is 0 (tilt off)
  // or an int in [2, MAX_INTERVAL]; tilt on requires a square board.
  checkDim("rows", rows);
  checkDim("cols", cols);
  if (!Number.isInteger(tiltEvery)) {
    throw new Error(`tilt_every must be an int, got ${JSON.stringify(tiltEvery)}`);
  }
  if (tiltEvery !== 0 && (tiltEvery < 2 || tiltEvery > MAX_INTERVAL)) {
    throw new Error(
      `tilt_every must be 0 or in [2, ${MAX_INTERVAL}], got ${JSON.stringify(tiltEvery)}`,
    );
  }
  if (tiltEvery !== 0 && rows !== cols) {
    throw new Error(
      `tilt_every > 0 requires a square board (rows == cols), got rows=${rows}, cols=${cols}`,
    );
  }
}

export function rotateCw(board, rows, cols) {
  // 90 degrees clockwise: new[r][c] = old[rows-1-c][r], i.e. the bottom row
  // becomes the left column, read top to bottom. Result shape is (cols, rows).
  if (!(board instanceof Int8Array) || board.length !== rows * cols) {
    throw new Error(`board must be an Int8Array of length ${rows * cols}`);
  }
  const out = new Int8Array(cols * rows);
  for (let r = 0; r < cols; r += 1) {
    for (let c = 0; c < rows; c += 1) {
      out[r * rows + c] = board[(rows - 1 - c) * cols + r];
    }
  }
  return out;
}

export function settle(board, rows, cols) {
  // Compact every column downward, keeping each column's top-to-bottom order.
  // Returns {board, moves}; moves lists [from_r, from_c, to_r, to_c] only for
  // pieces whose row changes, ordered by column ascending, then by from_r
  // descending (lowest piece first). `from` is in the grid passed in, `to` in
  // the settled grid. Works on any board, floating pieces included; the input
  // is never modified.
  if (!(board instanceof Int8Array) || board.length !== rows * cols) {
    throw new Error(`board must be an Int8Array of length ${rows * cols}`);
  }
  const out = new Int8Array(rows * cols);
  const moves = [];
  for (let c = 0; c < cols; c += 1) {
    let target = rows - 1;
    for (let r = rows - 1; r >= 0; r -= 1) {
      const v = board[r * cols + c];
      if (v !== EMPTY) {
        out[target * cols + c] = v;
        if (target !== r) {
          moves.push([r, c, target, c]);
        }
        target -= 1;
      }
    }
  }
  return { board: out, moves };
}

export function tilt(board, rows, cols) {
  // One tilt: settle(rotateCw(board)). Returns {board, settle moves}.
  const rotated = rotateCw(board, rows, cols);
  return settle(rotated, cols, rows);
}

export function fours(board, rows, cols) {
  // The Set of players ({}, {P1}, {P2} or {P1, P2}) with 4 or more
  // same-colour pieces in a line: horizontal, vertical or diagonal.
  if (!(board instanceof Int8Array) || board.length !== rows * cols) {
    throw new Error(`board must be an Int8Array of length ${rows * cols}`);
  }
  const found = new Set();
  for (let r = 0; r < rows; r += 1) {
    for (let c = 0; c < cols; c += 1) {
      const p = board[r * cols + c];
      if (p === EMPTY) continue;
      for (const [dr, dc] of [[0, 1], [1, 0], [1, 1], [1, -1]]) {
        const rr = r + 3 * dr;
        const cc = c + 3 * dc;
        if (rr < 0 || rr >= rows || cc < 0 || cc >= cols) continue;
        let ok = true;
        for (const k of [1, 2, 3]) {
          if (board[(r + dr * k) * cols + (c + dc * k)] !== p) {
            ok = false;
            break;
          }
        }
        if (ok) found.add(p);
      }
    }
  }
  return found;
}

export function mirrorBoard(board, rows, cols) {
  // The display mirror of `board`: columns reversed, `board[:, ::-1]`.
  // The rules only know CW; a CCW game is the same internal game shown
  // mirrored. Pure: the input is never modified.
  if (!(board instanceof Int8Array) || board.length !== rows * cols) {
    throw new Error(`board must be an Int8Array of length ${rows * cols}`);
  }
  const out = new Int8Array(rows * cols);
  for (let r = 0; r < rows; r += 1) {
    for (let c = 0; c < cols; c += 1) {
      out[r * cols + c] = board[r * cols + (cols - 1 - c)];
    }
  }
  return out;
}

export function mirrorAction(cols, a) {
  // Displayed column `a` -> internal column `cols - 1 - a`. The mirror is an
  // involution: mirrorAction(cols, mirrorAction(cols, a)) == a.
  return cols - 1 - a;
}

export function mirrorMoves(cols, moves) {
  // Mirror settle moves for the display and re-sort them into the §2.3 order:
  // column ascending, then from_r descending (lowest piece first). Each move
  // [from_r, from_c, to_r, to_c] becomes [from_r, cols-1-from_c, to_r,
  // cols-1-to_c]. Returns a new list of arrays; the input is never modified.
  const mirrored = moves.map(([fr, fc, tr, tc]) => [fr, cols - 1 - fc, tr, cols - 1 - tc]);
  mirrored.sort((a, b) => (a[1] - b[1]) || (b[0] - a[0]));
  return mirrored;
}

function drop(board, rows, cols, c, player) {
  // Place `player`'s piece in the lowest empty cell of column `c`.
  // Returns the landing row; the input board is modified in place (only the
  // caller's private copy). The caller has already checked the column is open.
  for (let r = rows - 1; r >= 0; r -= 1) {
    if (board[r * cols + c] === EMPTY) {
      board[r * cols + c] = player;
      return r;
    }
  }
  throw new Error(`unreachable: the top cell of column ${c} is empty`);
}

export class TiltState {
  // One position of a Tilt Four game. Immutable under `play`: it returns a
  // new state and leaves this one unchanged.
  constructor(rows = 7, cols = 7, tiltEvery = 0) {
    checkRules(rows, cols, tiltEvery);
    this.rows = rows;
    this.cols = cols;
    this.tiltEvery = tiltEvery;
    this.board = new Int8Array(rows * cols);
    this.toMove = P1;
    this.ply = 0;
    this.moves = [];
    this.outcome = null; // null while the game is on, else P1, P2 or 0 (draw)
    this.lastTilt = null; // null, or the settle-move list of the last tilt
  }

  static fromBoard(rows, cols, tiltEvery, board) {
    // Build a state from a flat row-major position. Error unless `board` is an
    // Int8Array of length rows*cols, its values are in {-1, 0, 1}, no piece has
    // an empty cell below it, count(P1) - count(P2) is 0 or 1, `fours(board)`
    // is empty and the board isn't full. The board is copied; `ply` is the
    // piece count and `toMove` follows from it.
    checkRules(rows, cols, tiltEvery);
    if (!(board instanceof Int8Array) || board.length !== rows * cols) {
      throw new Error(`board must be an Int8Array of length ${rows * cols}`);
    }
    const copy = new Int8Array(board.length);
    let n1 = 0;
    let n2 = 0;
    for (let i = 0; i < board.length; i += 1) {
      const v = board[i];
      if (v !== P1 && v !== P2 && v !== EMPTY) {
        throw new Error("board values must be in {-1, 0, 1}");
      }
      copy[i] = v;
      if (v === P1) n1 += 1;
      else if (v === P2) n2 += 1;
    }
    for (let r = 0; r + 1 < rows; r += 1) {
      for (let c = 0; c < cols; c += 1) {
        if (copy[r * cols + c] !== EMPTY && copy[(r + 1) * cols + c] === EMPTY) {
          throw new Error("board has a floating piece");
        }
      }
    }
    if (n1 - n2 !== 0 && n1 - n2 !== 1) {
      throw new Error(`count(P1) - count(P2) must be 0 or 1, got ${n1 - n2}`);
    }
    if (fours(copy, rows, cols).size > 0) {
      throw new Error("board already contains a four");
    }
    if (n1 + n2 === rows * cols) {
      throw new Error("board is full");
    }
    const s = new TiltState(rows, cols, tiltEvery);
    s.board = copy;
    s.ply = n1 + n2;
    s.toMove = s.ply % 2 === 0 ? P1 : P2;
    return s;
  }

  static fromMoves(rows, cols, tiltEvery, moves) {
    // Replay `moves` (columns) from the empty board. Error for any illegal
    // move, exactly the errors `play` raises.
    checkRules(rows, cols, tiltEvery);
    let s = new TiltState(rows, cols, tiltEvery);
    for (const c of moves) {
      s = s.play(c);
    }
    return s;
  }

  legalActions() {
    // Ascending non-full columns; [] when the game is over.
    if (this.isTerminal()) return [];
    const out = [];
    for (let c = 0; c < this.cols; c += 1) {
      if (this.board[c] === EMPTY) out.push(c);
    }
    return out;
  }

  legalMask() {
    // Uint8Array(cols): 1 exactly on the open columns (`board[0][c] == 0`),
    // all zeros when the game is over.
    const mask = new Uint8Array(this.cols);
    if (this.isTerminal()) return mask;
    for (let c = 0; c < this.cols; c += 1) {
      mask[c] = this.board[c] === EMPTY ? 1 : 0;
    }
    return mask;
  }

  encode() {
    // Float32Array(4 * rows * cols), laid out [plane][r][c] (§2.3):
    // plane 0 = board == toMove, plane 1 = board == -toMove,
    // plane 2 = all pliesUntilTilt() / 8, plane 3 = all tiltEvery / 8
    // (planes 2-3 all 0 when tilt is off).
    const { rows, cols } = this;
    const out = new Float32Array(N_PLANES * rows * cols);
    const planeSize = rows * cols;
    const until = this.pliesUntilTilt() / 8;
    const interval = this.tiltEvery / 8;
    for (let i = 0; i < planeSize; i += 1) {
      const v = this.board[i];
      if (v === this.toMove) out[i] = 1;
      else if (v === -this.toMove) out[planeSize + i] = 1;
      out[2 * planeSize + i] = until;
      out[3 * planeSize + i] = interval;
    }
    return out;
  }

  play(c) {
    // Play column `c`; returns a new state (this one is unchanged).
    // §2.3 ply order: (1) drop the piece; (2) if the mover has a four, the
    // mover wins and no tilt happens, even on a tilt ply; (3) else if this ply
    // tilts, tilt and check the settled board: both players -> draw, one ->
    // that player (even if it isn't the mover); (4) else a full board is a
    // draw; (5) the side to move always flips. Error on an illegal column or
    // a finished game.
    if (this.isTerminal()) {
      throw new Error("game is over");
    }
    if (!Number.isInteger(c)) {
      throw new Error(`column must be an int, got ${JSON.stringify(c)}`);
    }
    if (c < 0 || c >= this.cols) {
      throw new Error(`column out of range for cols=${this.cols}: ${JSON.stringify(c)}`);
    }
    if (this.board[c] !== EMPTY) {
      throw new Error(`column ${c} is full`);
    }
    const next = this.copy();
    const mover = this.toMove;
    drop(next.board, this.rows, this.cols, c, mover);
    next.ply += 1;
    next.moves.push(c);
    next.lastTilt = null;
    if (fours(next.board, this.rows, this.cols).has(mover)) {
      next.outcome = mover;
    } else if (this.tiltEvery > 0 && next.ply % this.tiltEvery === 0) {
      const result = tilt(next.board, this.rows, this.cols);
      next.board = result.board;
      next.lastTilt = result.moves;
      const found = fours(next.board, this.rows, this.cols);
      if (found.size === 2) {
        next.outcome = 0;
      } else if (found.size === 1) {
        next.outcome = found.values().next().value;
      }
    }
    if (next.outcome === null && next.legalActions().length === 0) {
      next.outcome = 0;
    }
    next.toMove = -mover;
    return next;
  }

  pliesUntilTilt() {
    // 1 means the next move triggers a tilt; 0 when tilt is off.
    if (this.tiltEvery <= 0) return 0;
    return this.tiltEvery - (this.ply % this.tiltEvery);
  }

  isTerminal() {
    return this.outcome !== null;
  }

  terminalValue() {
    // From the new side to move's perspective: 0.0 draw, +1.0 if `outcome` is
    // the side to move, -1.0 if the player who just moved won; null while the
    // game is on.
    if (!this.isTerminal()) return null;
    if (this.outcome === 0) return 0;
    return this.outcome === this.toMove ? 1 : -1;
  }

  copy() {
    const next = new TiltState(this.rows, this.cols, this.tiltEvery);
    next.board = new Int8Array(this.board);
    next.toMove = this.toMove;
    next.ply = this.ply;
    next.moves = this.moves.slice();
    next.outcome = this.outcome;
    next.lastTilt = this.lastTilt === null ? null : this.lastTilt.map((m) => m.slice());
    return next;
  }
}