# STATUS.md (implementer notes)

## Milestones
| Milestone | State | Notes |
|---|---|---|
| M0: skeleton, config, storage helpers, referee | Passed | 87 Python tests and 1 Node test passed in the project checkout. The direct referee invocation passed. |
| M1: Rules | Done (attempt 1) | `tiltaz/game.py` written; grader `tests/milestones/test_M1.py` passes 82/82 unmodified; full command: 224 Python + 1 Node test passed. |
| M3: Exact solver for tiny boards | Done (attempt 1) | `tiltaz/solver.py` written; grader `tests/milestones/test_M3.py` passes unmodified (12 fast + 3 slow); own unit tests `tests/test_solver.py`; full command: 248 Python + 1 Node test passed; `./scripts/referee.sh M3` -> RESULT: PASS. Slow-test values/timings recorded below. |

## Changes per milestone

### M1: Rules (attempt 1, 2026-12-11)

- New `tiltaz/game.py` (rules only; encoding/mirroring stay out until M2): constants `P1`, `P2`, `EMPTY`, `MIN_SIZE = 4`, `MAX_SIZE = 9`, `MAX_INTERVAL = 8`, `N_PLANES = 4`; `check_rules`; pure functions `drop`, `rotate_cw` (`np.rot90(board, k=-1)`, returned as a copy), `settle`, `tilt` (= `settle(rotate_cw)`), `fours`; class `TiltState` with `__init__(rows=7, cols=7, tilt_every=0)`, `from_board`, `from_moves`, `legal_actions`, `play`, `plies_until_tilt`, `is_terminal`, `terminal_value`, `copy`, `key`, `without_tilt`, `to_text`. All per §2.3: ply order (drop; mover's four wins with no tilt, even on a tilt ply; else tilt + settled-board fours (both -> draw, one -> that player); else full-board draw; `to_move` always flips), `last_tilt` is the settle-move list of THIS ply or `None`, moves ordered by column ascending then `from_r` descending, `key() = (rows, cols, tilt_every, board.tobytes())`. `from_board` copies the input and enforces: 2-D shape `(rows, cols)`, values in {-1, 0, 1}, no floating pieces, `count(P1) - count(P2)` in {0, 1}, no four on the board, not full. No public name beyond SPEC §2.2; the only private helper is `_check_dim`.
- `tiltaz/config.py` keeps its own `_MIN_SIZE`/`_MAX_SIZE`/`_MIN_INTERVAL`/`_MAX_INTERVAL` (M0's comment says M1 "may import them from `game` instead"). I left the reviewed M0 file untouched; the values match. Noted as U3 below.
- New unit tests `tests/test_game.py` (my own, independent of the grader): R1 geometry with cell-by-cell rotate formula, R2/R5 state cases, drop/settle/fours with purity checks, rotate-4x identity incl. non-square shapes, tilt timing and `plies_until_tilt` countdown/reset, `play` purity + `from_moves` replay equality, every `from_board` violation, defaults/copy/key/without_tilt/to_text, and 60 seeded random games across all six rule sets cross-checked against a pure-Python reference model written in the test file.
- The grader `tests/milestones/test_M1.py` was NOT modified; it passes 82/82. Three of my own unit tests failed on first run and were fixed in the test file (rotate count 3 -> 4, replay index, and `last_tilt` being per-ply: after a non-tilt ply it is `None` again, per §2.3). No implementation change was needed for any of them.
- Promises: nothing due from the implementer (BRIEF's due list is test-writer-only) and nothing deferred, so PROMISES.md is untouched.
- Test runs (all in this session, which could execute code):
  - `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"` -> **224 passed**, node 1 passed, exit 0.
  - `./scripts/referee.sh M1` with the docs venv on PATH -> `RESULT: PASS`. Bare `./scripts/referee.sh M1` fails at the `python3` fallback here because this checkout has no `.venv` and the shell's `python3` is a venv without pytest; that is the known environment gap from M0 (torch install blocked offline), covered by the M11 PROMISES line, not a code problem.

### M3: Exact solver for tiny boards (attempt 1, 2026-12-11)

- New `tiltaz/solver.py` with exactly the SPEC §2.2 public names: `MAX_CELLS = 20`, `solve(state) -> int`, `move_values(state) -> list`, `best_actions(state) -> list[int]`, `clear_cache()`. `solve` is negamax over `state.legal_actions()` per the BRIEF: terminal state -> `int(terminal_value())` (not cached); otherwise child value = `int(child.terminal_value())` if terminal else `solve(child)`, move value = `-child value`, return the max with an early stop on a 1. Memo is a module-level dict keyed by `state.key()`, non-terminal states only (private `_CACHE`). `ValueError` (naming the cell count) when `rows * cols > MAX_CELLS`, checked first in all three public functions. Private helpers: `_check_cells`, `_child_value`. No numpy/torch imports; everything goes through `TiltState` (`play` returns new states, so no mutation is possible).
- New unit tests `tests/test_solver.py` (my own, independent of the grader): hand-built positions (must-block with every non-blocking column at -1, a two-immediate-win tie, a two-full-columns position, R6 from the BRIEF reference cases), terminal typing (`type(value) is int`), the size guard on 5x5 / 4x6 / 6x4 / 9x9 plus a solvable 4x5 = 20-cell terminal, purity of the state across solve/move_values/best_actions, clear_cache result stability, and a seeded cross-check against a P1-perspective max/min written in the test file itself (the grader's is negamax; mine never imports it).
- The grader `tests/milestones/test_M3.py` was NOT modified; it passes unmodified. The two PROMISES items due by M3 are `(tests)` items (commit `tests/milestones/test_M0.py`; referee executable-bit check) and the BRIEF says the implementer ignores that list — left unticked in PROMISES.md. Nothing deferred, so no new PROMISES lines.
- Slow-test records (BRIEF M3 acceptance; run with `pytest -q -m slow -s tests/milestones/test_M3.py`, all 3 passed):
  - Timing: 10 random (4,5,0) positions with 6 pieces, cold solve each: values 0,0,-1,0,0,1,0,-1,0,1; elapsed 0.345, 1.272, 0.353, 1.621, 1.572, 0.893, 0.526, 0.629, 0.854, 0.469 s -- all far under the 60 s budget, all equal to the grader's memoised minimax.
  - Empty (4,4,0) tilt off: value 0 (draw), 5.186 s (grader memo_minimax agrees).
  - Empty (4,4,3) tilt on: value 0 (draw), 1.085 s (grader memo_minimax agrees).
- Test runs (this session could execute code):
  - `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"` -> **248 passed** (224 before + 24 new: 12 grader fast + 12 own), 3 slow deselected, node 1 passed, exit 0.
  - `pytest -q -m slow -s tests/milestones/test_M3.py` -> 3 passed (values/timings above).
  - `./scripts/referee.sh M3` with the docs venv on PATH -> `RESULT: PASS` (same known bare-`python3` fallback gap as M0/M1: this checkout has no `.venv`).

## New names (not in SPEC §2)
- `runio.TMP_PREFIX = ".tmp_"` (internal constant, as in Hex).
- The referee's `RESULT: FAIL (missing root)` reason (a guard only, as in Hex). A malformed milestone argument (e.g. `m10`, `M10 M16`) gives `RESULT: FAIL (missing test)`.
- `config._MIN_SIZE/_MAX_SIZE/_MIN_INTERVAL/_MAX_INTERVAL` (private). `tiltaz.game` doesn't exist until M1; M1 may import them from `game` instead.
- `solver._CACHE` (the memo dict), `solver._check_cells`, `solver._child_value` (all private). The SPEC does not fix the cache's name; the grader measures its observable effect via `clear_cache()` instead.

## Test run
**I couldn't run any test.** The permission layer blocked every command that runs code (`pytest`, `node --test`, `python3`, even `chmod +x scripts/referee.sh`) as "requires approval", and nobody was there to approve. A subagent hit the same block. Instead I read every test against the code by hand (assertion messages, key order, the TOML float formatting, the fake-tree interpreter rule). The orchestrator's re-run is the real result.

M1 (attempt 1): this session COULD run code. The full command passed here: 224 Python tests (`-m pytest -q`, exit 0) and 1 Node test (`node --test web/test/*.test.js`). `./scripts/referee.sh M1` prints `RESULT: PASS` with the docs venv on PATH (see the M1 changes above for the bare-`python3` fallback gap).

## UNSURE
- U1 (M1): `rotate_cw` returns `np.rot90(board, k=-1).copy()`. §2.3 defines it as `np.rot90(board, k=-1)`, which is a view; the view also satisfies "never modifies the input", but a copy is safer for a "pure function" contract (the caller can't mutate the original through the result) and keeps the result C-contiguous. Shape and dtype are identical either way. Flagging in case the reviewer wants the literal view.
- U2 (M1): type strictness choices beyond the letter of the BRIEF: `check_rules` accepts `np.integer` as well as `int` (bool and float are rejected, as specified); `drop` and `play` reject bool/float columns with `ValueError` and `drop` rejects a `player` that is not P1/P2. All are ValueError paths, so nothing can slip through silently.
- U3 (M1): `tiltaz/config.py` still carries its own `_MIN_SIZE`/`_MAX_SIZE`/`_MIN_INTERVAL`/`_MAX_INTERVAL` (M0's comment allows M1 to import them from `game` instead). I left the reviewed M0 file untouched; the values match `game.py`'s constants. If the reviewer prefers a single source, config can import from `tiltaz.game` later with no behavior change.
- U4 (M3): `best_actions` on a finished game returns `[]` (no legal columns, so no maximum). The BRIEF does not say; the grader never calls it on a terminal state. `move_values` on a terminal state likewise returns `[None] * cols`.
- U5 (M3): the `MAX_CELLS` guard runs before the terminal check in `solve`, so a finished board larger than 20 cells also raises `ValueError` rather than returning its terminal value. The BRIEF states the guard unconditionally ("`ValueError` if `rows * cols > MAX_CELLS`"), so this is the literal reading; flagged in case the reviewer wants terminal states exempt.
- U6 (M3): the memo `_CACHE` persists for the life of the process (module-level, per the BRIEF). Values are cache-invariant because `state.key()` is exact, so cross-test leakage cannot change a result; the grader's cache test and my own tests each call `clear_cache()` where the observable effect matters. No per-test isolation was added because the BRIEF specifies a module-level dict, not a fixture.

