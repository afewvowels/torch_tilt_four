# STATUS.md (implementer notes)

## Milestones
| Milestone | State | Notes |
|---|---|---|
| M0: skeleton, config, storage helpers, referee | Passed | 87 Python tests and 1 Node test passed in the project checkout. The direct referee invocation passed. |
| M1: Rules | Done (attempt 1) | `tiltaz/game.py` written; grader `tests/milestones/test_M1.py` passes 82/82 unmodified; full command: 224 Python + 1 Node test passed. |
| M3: Exact solver for tiny boards | Done (attempt 1) | `tiltaz/solver.py` written; grader `tests/milestones/test_M3.py` passes unmodified (12 fast + 3 slow); own unit tests `tests/test_solver.py`; full command: 248 Python + 1 Node test passed; `./scripts/referee.sh M3` -> RESULT: PASS. Slow-test values/timings recorded below. |
| M4a: Rules fixtures (games, settle, encode) | Done (attempt 1) | Generator finished from the interrupted run's stub; stale `settle.json` regenerated; grader `tests/milestones/test_M4a.py` passes unmodified; full command: 351 Python + 1 Node test passed; `./scripts/referee.sh M0` and `M4a` -> RESULT: PASS; the overdue M0 test promise is delivered (`tests/milestones/test_M0.py`, committed). |
| M5a: Pons wrapper and position sampler | Fix round 1 done (R16, R21, R22, R23), NOT RUN here | `tiltaz/c4solver.py`, `scripts/make_c4_heldout.py`, own tests `tests/test_c4solver.py`. Attempt 1: orchestrator's run passed (279 Python passed, 3 deselected; Node 1 passed). Fix round: the permission layer again blocked `pytest` and `node`, so the new code and 4 new tests were checked by hand. The orchestrator's re-run is the real result. |
| M4b: JS rules port | Done (attempt 1) | `web/tilt.js` written per §2.6; grader `web/test/M4b.test.js` passes unmodified (3 tests); own unit tests `web/test/tilt.test.js` (16 tests); full command: 351 Python + 20 Node tests passed; `./scripts/referee.sh M4b` -> RESULT: PASS (docs venv on PATH). |

## Changes per milestone

### M4b: JS rules port (attempt 1, 2026-12-11)

- **New `web/tilt.js`** — the JS rules port, built exactly per §2.6 and mirroring `tiltaz/game.py` (M1 + M2) behaviour: same ply order in `TiltState.play`, same settle-move order (column ascending, then `from_r` descending), same `fromBoard` rejections (bad values, floating piece, count difference, existing four, full board), same errors as `Error` with Python-matching messages. Exports exactly the §2.6 list: `P1, P2, EMPTY, MAX_INTERVAL, checkRules, rotateCw, settle, tilt, fours, mirrorBoard, mirrorAction, mirrorMoves, TiltState`; `MIN_SIZE/MAX_SIZE/N_PLANES` are module-private (see U15). Boards are `Int8Array(rows*cols)` row-major; `settle`/`tilt` return `{board, moves}` with moves as `[fr, fc, tr, tc]` arrays; `lastTilt` is `null` or an array of such arrays; `encode()` is `Float32Array(4*rows*cols)` laid out `[plane][r][c]`; `legalMask()` is `Uint8Array(cols)`, all zeros when terminal; `terminalValue()` is `null` while the game is on. Pure module: no DOM, no Node APIs, no mutation of inputs (`play`/`copy` deep-copy `moves` and `lastTilt`). `rotateCw` handles non-square boards generically (result shape `(cols, rows)`), although tilting is only defined on squares.
- **New `web/test/tilt.test.js`** (16 tests, my own unit tests; the grader `web/test/M4b.test.js` is untouched): constants/defaults, `checkRules` accept/reject naming the argument, reference cases R1–R6 re-checked by hand against §2.3, settle-move ordering, `fours` in all four directions, mirror involution/board flip/`mirrorMoves` re-sort, the §2.3 mirror identities (`mirror ∘ rotate_cw ∘ mirror = rotate_ccw`, settle commutes with mirroring), `encode` layout for tilt-off and tilt-on (relative planes, `until/8`, `interval/8`), `play` source preservation incl. deep-copied `lastTilt`, `fromBoard` rejections, `fromMoves`/`play` error parity.
- No Python files changed; no API lookups needed (no torch/numpy/mlagents APIs involved — the milestone is pure JS).
- Nothing deferred; no new PROMISES lines; no promises were due in BRIEF.md for M4b.
- **Test run: passed here.** Full command: 351 Python passed, 3 deselected (exit 0); node: 20 passed, 0 failed (exit 0). `./scripts/referee.sh M4b` prints `RESULT: PASS` (exit 0) with the docs venv on PATH (the checkout has no `.venv`, so the referee's bare-`python3` fallback needs it — same as the M1/M3/M4a sessions).

## New names (not in SPEC §2)
- `runio.TMP_PREFIX = ".tmp_"` (internal constant, as in Hex).
- The referee's `RESULT: FAIL (missing root)` reason (a guard only, as in Hex). A malformed milestone argument (e.g. `m10`, `M10 M16`) gives `RESULT: FAIL (missing test)`.
- `config._MIN_SIZE/_MAX_SIZE/_MIN_INTERVAL/_MAX_INTERVAL` (private). `tiltaz.game` doesn't exist until M1; M1 may import them from `game` instead.
- `solver._CACHE` (the memo dict), `solver._check_cells`, `solver._child_value` (all private). The SPEC does not fix the cache's name; the grader measures its observable effect via `clear_cache()` instead.
- `web/tilt.js`: `MIN_SIZE`, `MAX_SIZE`, `N_PLANES` (module-private constants; §2.6 fixes only `MAX_INTERVAL` as exported). The internal `drop` helper is private too (see U15).

## Test run
**I couldn't run any test.** The permission layer blocked every command that runs code (`pytest`, `node --test`, `python3`, even `chmod +x scripts/referee.sh`) as "requires approval", and nobody was there to approve. A subagent hit the same block. Instead I read every test against the code by hand (assertion messages, key order, the TOML float formatting, the fake-tree interpreter rule). The orchestrator's re-run is the real result.

M1 (attempt 1): this session COULD run code. The full command passed here: 224 Python tests (`-m pytest -q`, exit 0) and 1 Node test (`node --test web/test/*.test.js`). `./scripts/referee.sh M1` prints `RESULT: PASS` with the docs venv on PATH (see the M1 changes above for the bare-`python3` fallback gap).

## UNSURE
- U15 (M4b): `web/tilt.js` exports exactly the §2.6 name list and nothing else. Python's `game.py` also exposes `drop`, `encode_arrays`, `augment_mirror`, `TiltState.key/without_tilt/to_text`, `MIN_SIZE`, `MAX_SIZE`, `N_PLANES`, but §2.6 does not list them for JS and the BRIEF says "build `web/tilt.js` exactly per §2.6" and "don't add parallel versions", so I kept them out (`MIN_SIZE`/`MAX_SIZE`/`N_PLANES` as private constants; `drop` as a private helper used by `play`). If a later milestone needs one of them (M7's MCTS or M24b's animation are the likely candidates), adding the export then is additive and matches the Python name.



