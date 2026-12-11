# STATUS.md (implementer notes)

## Milestones
| Milestone | State | Notes |
|---|---|---|
| M0: skeleton, config, storage helpers, referee | Passed | 87 Python tests and 1 Node test passed in the project checkout. The direct referee invocation passed. |
| M1: Rules | Done (attempt 1) | `tiltaz/game.py` written; grader `tests/milestones/test_M1.py` passes 82/82 unmodified; full command: 224 Python + 1 Node test passed. |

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

## New names (not in SPEC §2)
- `runio.TMP_PREFIX = ".tmp_"` (internal constant, as in Hex).
- The referee's `RESULT: FAIL (missing root)` reason (a guard only, as in Hex). A malformed milestone argument (e.g. `m10`, `M10 M16`) gives `RESULT: FAIL (missing test)`.
- `config._MIN_SIZE/_MAX_SIZE/_MIN_INTERVAL/_MAX_INTERVAL` (private). `tiltaz.game` doesn't exist until M1; M1 may import them from `game` instead.

## Test run
**I couldn't run any test.** The permission layer blocked every command that runs code (`pytest`, `node --test`, `python3`, even `chmod +x scripts/referee.sh`) as "requires approval", and nobody was there to approve. A subagent hit the same block. Instead I read every test against the code by hand (assertion messages, key order, the TOML float formatting, the fake-tree interpreter rule). The orchestrator's re-run is the real result.

M1 (attempt 1): this session COULD run code. The full command passed here: 224 Python tests (`-m pytest -q`, exit 0) and 1 Node test (`node --test web/test/*.test.js`). `./scripts/referee.sh M1` prints `RESULT: PASS` with the docs venv on PATH (see the M1 changes above for the bare-`python3` fallback gap).

## UNSURE
- U1 (M1): `rotate_cw` returns `np.rot90(board, k=-1).copy()`. §2.3 defines it as `np.rot90(board, k=-1)`, which is a view; the view also satisfies "never modifies the input", but a copy is safer for a "pure function" contract (the caller can't mutate the original through the result) and keeps the result C-contiguous. Shape and dtype are identical either way. Flagging in case the reviewer wants the literal view.
- U2 (M1): type strictness choices beyond the letter of the BRIEF: `check_rules` accepts `np.integer` as well as `int` (bool and float are rejected, as specified); `drop` and `play` reject bool/float columns with `ValueError` and `drop` rejects a `player` that is not P1/P2. All are ValueError paths, so nothing can slip through silently.
- U3 (M1): `tiltaz/config.py` still carries its own `_MIN_SIZE`/`_MAX_SIZE`/`_MIN_INTERVAL`/`_MAX_INTERVAL` (M0's comment allows M1 to import them from `game` instead). I left the reviewed M0 file untouched; the values match `game.py`'s constants. If the reviewer prefers a single source, config can import from `tiltaz.game` later with no behavior change.

