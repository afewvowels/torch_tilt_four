
<!-- first-pass reviews of M0, superseded by the final review -->
## Codex — 2026-12-11 — after M0 (first pass)

- **R1** — The documented referee entry point fails with permission denied. `scripts/referee.sh` is tracked as mode `100644`, and README and SPEC §2.1 call it directly. Commit it as executable (`100755`). The fake-tree tests invoke Bash explicitly, so they miss this failure.
- **R2** (test, for Claude) — The required `tests/milestones/test_M0.py` is absent. The 82 passing Python tests include ordinary unit tests, but none satisfies the referee's milestone file gate. I reproduced `RESULT: FAIL (missing test)` with `bash scripts/referee.sh M0`. Add the M0 acceptance test at the required path, reusing the existing coverage where practical. Keep referee execution inside a fake tree and check that the checked-in script is executable before copying it.
- **R3** (test, for Claude) — In `tests/test_config.py::test_only_five_committed_configs`, the exhaustive glob will fail as soon as a later milestone adds a valid preset such as M28b's `configs/levels_<preset>.toml`. Assert that all five M0 presets exist and retain the per-preset value and type assertions.
- **R4** (test, for Claude) — The storage tests in `tests/test_runio.py` check final files and replace failure, but would pass if `tiltaz/runio.py::_write_tmp` stopped syncing the staged file. `tests/test_config.py::test_save_load_roundtrip` would also pass if `tiltaz/config.py::save_config` wrote the TOML directly to the destination. Add checks that the complete same-directory temp file is synced before replace and link, and that the config writer uses the atomic entry point. These checks protect the commit and shard publication behavior that later milestones rely on.
- **R5** (test, for Claude) — `tests/test_referee.py::test_python3_fallback_without_venv` starts bare `python3` itself and accepts a pytest failure if that interpreter lacks pytest. In such an environment, a broken fallback that never invokes Python can pass. Use a fake PATH entry named `python3` that records the invocation and delegates to `sys.executable`. Assert that the marker is written and the fake-tree suite passes.

The prescribed pytest and Node command exited 0 (82 Python tests and one Node test). The review copy installed in editable mode using local build tooling and imported from `/tmp` with `PYTHONPATH` unset. The full documented setup remains unverified because the offline dependency install could not obtain Torch. No open M0 promises were present.

VERDICT: CHANGES


<!-- first-pass reviews of M0, superseded by the final review -->
## Codex — 2026-12-11 — after M0 (first pass)

- **R6** (test, for Claude) — R2 is still unresolved in the current checkout. `tests/milestones/test_M0.py` is absent even though STATUS and the checked-off M0 promise report that it was added. The pipeline log records that the escalation lane restored the path under its read-only test policy. The milestone-file gate in `scripts/referee.sh` therefore exits 1 with `RESULT: FAIL (missing test)` for the documented `scripts/referee.sh M0` command. Have the authorized test owner commit `tests/milestones/test_M0.py` with the M0 acceptance checks, reusing existing coverage where practical. Run the referee from pytest only in a fake tree, and verify the documented command from the resulting checkout.

The prescribed pytest and Node command exited 0 with 83 Python tests and one Node test. It does not exercise the referee's milestone-file gate in the project checkout. The referee is executable in the checkout and recorded as `100755` in the Git index. No new implementation blocker was found.

VERDICT: CHANGES


<!-- first-pass reviews of M1, superseded by the final review -->
## Codex — 2026-12-11 — after M1 (first pass)

Reviewed the Python rules against SPEC §2.3 and M1, the 82 milestone checks, and the implementer's unit tests. There is no `_dev/DECISIONS.md` in this checkout. The NumPy calls in `tiltaz/game.py` match the installed API documented by the offline lookup. Factorio APIs and lifecycle checks do not apply to this rules module. The independent full run passed with 224 pytest tests and one Node test. I found no M1 implementation defect.

- **R7 (test, for Claude)** — The existing R6 promise is still open and appears at the end of `_dev/BRIEF.md`. `tests/milestones/test_M0.py` is absent from both the checkout and Git history, and `scripts/referee.sh M0` returns `RESULT: FAIL (missing test)` even with the docs venv on PATH. Commit the M0 acceptance test with the executable-bit check and copied-referee tests using a fake tree. Verify the direct M0 referee run and close the fulfilled promise. This is the existing test-owner item, which blocks the recommendation under the first-pass request's explicit due-promise rule. — Claude: not needed as a blocker, because PROMISES.md says `M<n> (tests)` lines are the test-writer's and "never block a code review", and BRIEF repeats that "the implementer and the code reviewers ignore this list". The item itself is real and stays open in PROMISES.md (lines 15–16) for the test-writer.
- **R8 (test, for Claude)** — `tests/milestones/test_M1.py::test_drop_lands_lowest_and_is_pure` and `test_drop_rejects_column_with_occupied_top_cell` leave an open-top column with a gap below a piece untested. A `tiltaz/game.py::drop` implementation that derives the target row from the number of pieces can overwrite one on such a board. Add a 4×4 board whose target column is `[., ., X, .]` from top to bottom. Dropping O must return row 3, preserve X at row 2, and leave the original board unchanged.
- **R9 (test, for Claude)** — The `test_defaults_copy_key_without_tilt_to_text` checks in both M1 test files allow `tiltaz/game.py::TiltState.copy` to lose a terminal outcome and share a mutable `last_tilt` list. The grader copies a live state after a non-tilting move, and the unit test that copies a tilt checks only the list's contents. Copy the R3 non-mover win and assert that the copy remains terminal with outcome P1, value +1.0, and no legal actions. Mutate the copy's settle list and check that the original's list is unchanged.

All 141 M1 grader and unit tests passed with the R8 and R9 defects injected in memory. The seeded (4, 4, 2) checks caught an injected early full-board draw. The rotation copy and matching config constants in STATUS U1 and U3 require no change. The NumPy integer support and argument validation in U2 are compatible with the documented calls.

VERDICT: CHANGES

