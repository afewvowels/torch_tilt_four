# STATUS.md (implementer notes)

## Milestones
| Milestone | State | Notes |
|---|---|---|
| M0: skeleton, config, storage helpers, referee | Passed | 87 Python tests and 1 Node test passed in the project checkout. The direct referee invocation passed. |
| M1: Rules | Done (attempt 1) | `tiltaz/game.py` written; grader `tests/milestones/test_M1.py` passes 82/82 unmodified; full command: 224 Python + 1 Node test passed. |
| M2: Encoding, legal mask and mirroring | Done (attempt 1) | Added to `tiltaz/game.py`: `TiltState.encode()`, `TiltState.legal_mask()`, `encode_arrays`, `augment_mirror`, `mirror_board`, `mirror_action`, `mirror_moves`, all per §2.3. Grader `tests/milestones/test_M2.py` passes 27/27 unmodified; own tests in `tests/test_game.py`; full command: 269 Python + 1 Node test passed; `referee.sh M2` -> RESULT: PASS. |

## Changes per milestone

### M2: Encoding, legal mask and mirroring (attempt 1, 2026-12-11)

- `tiltaz/game.py` (additions only; the reviewed M1 code is untouched): `mirror_board` (`board[:, ::-1].copy()`, pure), `mirror_action` (`cols - 1 - a`, an involution), `mirror_moves` (mirrors each `(fr, fc, tr, tc)` to `(fr, cols-1-fc, tr, cols-1-tc)` and re-sorts into the §2.3 settle order: column ascending, then from_r descending; new list, input untouched), `encode_arrays(rel, until, interval)` (float32 `[T, 4, R, C]`; plane 0 = `rel == 1`, plane 1 = `rel == -1`, plane 2 = all `until/8`, plane 3 = all `interval/8`; both constant planes are 0 when tilt is off because until/interval are 0 then; minimal shape validation, ValueError), `augment_mirror(planes, pi, mask)` (last-axis flips, `.copy()` so the results are new arrays — mutating them cannot touch the inputs), `TiltState.legal_mask()` (uint8 `[cols]`, 1 on open columns, all zeros when terminal) and `TiltState.encode()` (built through `encode_arrays`, so the acceptance identity `encode() == encode_arrays(...)[0]` holds by construction). Module docstring and the `N_PLANES` comment updated; no public name beyond §2.2, no private helpers added.
- Own tests: 18 new tests in `tests/test_game.py` (independent of the grader): encode vs a pure-Python `_expected_planes` model every ply of a 5x5 tilt-4 game (+ purity), tilt-off zero planes, the 7x7 plane-2 countdown/reset, encode/encode_arrays consistency over five state kinds (incl. both terminal kinds), a hand-built T=2 batch, encode_arrays shape errors, legal_mask on hand-built positions + random games vs legal_actions + terminal zeros, augment_mirror values/dtypes/double-flip identity/mutation isolation, mirror_board/action/moves hand examples, and a CW/CCW equivalence test with my own independent CCW model (`ref_rot_ccw` checked against three CW rotations; 20 seeded games on each of (4,4,2), (4,4,3), (7,7,3), (7,7,4), (7,7,5); board mirror, outcome, mask agreement and mirrored settle moves checked after every ply).
- Test-file bugs found and fixed in my own tests before the grader run counted (implementation was never at fault): a wrong hand-written plane-1 literal, a missing `mover = -mover` in my CCW model (it made the model play as P1 forever), a too-short column fill, and a dead placeholder loop. The grader `tests/milestones/test_M2.py` was NOT modified; it passes 27/27, including its bottom PROMISES section (R8 drop-below-gap, R9 copy isolation, as_lists nit).
- API lookups (docs.py, numpy 2.5.5 in this environment — it works here, unlike the M1 session): `numpy.rot90` (returns a view; our code copies), `numpy.zeros`, `numpy.flip`. All found; nothing returned NOT FOUND.
- Promises: nothing due from the implementer (BRIEF lists no due promises; the four `- [x] M2 (tests)` lines are test-writer items, already ticked) and nothing deferred, so PROMISES.md is untouched.
- Test runs (this session):
  - `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"` -> **269 passed**, node 1 passed, exit 0 (verified without pipes: both commands exit 0).
  - `./scripts/referee.sh M2` with the docs venv on PATH -> `RESULT: PASS`.

## New names (not in SPEC §2)
- `runio.TMP_PREFIX = ".tmp_"` (internal constant, as in Hex).
- The referee's `RESULT: FAIL (missing root)` reason (a guard only, as in Hex). A malformed milestone argument (e.g. `m10`, `M10 M16`) gives `RESULT: FAIL (missing test)`.
- `config._MIN_SIZE/_MAX_SIZE/_MIN_INTERVAL/_MAX_INTERVAL` (private). `tiltaz.game` doesn't exist until M1; M1 may import them from `game` instead.

## Test run
**I couldn't run any test.** The permission layer blocked every command that runs code (`pytest`, `node --test`, `python3`, even `chmod +x scripts/referee.sh`) as "requires approval", and nobody was there to approve. A subagent hit the same block. Instead I read every test against the code by hand (assertion messages, key order, the TOML float formatting, the fake-tree interpreter rule). The orchestrator's re-run is the real result.

M1 (attempt 1): this session COULD run code. The full command passed here: 224 Python tests (`-m pytest -q`, exit 0) and 1 Node test (`node --test web/test/*.test.js`). `./scripts/referee.sh M1` prints `RESULT: PASS` with the docs venv on PATH (see the M1 changes above for the bare-`python3` fallback gap).

## UNSURE
- U4 (M2): `TiltState.encode()` returns `encode_arrays(...)[0]`, i.e. a view into the freshly allocated `(1, 4, R, C)` buffer. Shape/dtype/values are exactly right and nothing else references that buffer, but if a reviewer prefers `encode()` to own its result, a `.copy()` makes that explicit at negligible cost (encode is called per leaf in M12 self-play, far outweighed by the net forward pass).
- U5 (M2): `mirror_board` returns a copy (`board[:, ::-1].copy()`, C-contiguous), following the M1 `rotate_cw` convention (U1's answer: keep the `.copy()`). §2.3 defines it as `board[:, ::-1]`, which is a view; values and dtype are identical either way.
- U6 (M2): two small judgment calls beyond the letter of §2.3: `encode_arrays` validates shapes (ValueError for a non-3-D `rel` or `until`/`interval` lengths != T — §2.3 specifies no error behaviour; consistent with the U2 ruling that extra ValueError paths are harmless), and `mirror_action` does no input validation (a pure coordinate transform; `play`/`drop` validate columns before anything reaches it).


