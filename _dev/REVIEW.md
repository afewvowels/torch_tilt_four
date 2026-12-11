

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

## Claude — 2026-12-11 — after M3

I read `tiltaz/solver.py` line by line against SPEC M3 and §2.2. There is no `_dev/DECISIONS.md`. Everything matches:
- The public names are exactly §2.2's: `MAX_CELLS = 20`, `solve`, `move_values`, `best_actions`, `clear_cache`. The only extras are private (`_CACHE`, `_check_cells`, `_child_value`).
- `solve` follows the recurrence. A terminal state returns `int(terminal_value())` and isn't cached. A terminal child gives its own `terminal_value()`, so a tilt that hands the next player a four (`+1.0` for the new side to move) is negated correctly. The maximum is taken over `legal_actions()`, with an early stop on 1. The early stop is exact, not a bound, because the only possible values are -1, 0 and 1 and the search uses no alpha-beta windows. That means storing `best` in the memo is always correct.
- The memo key is `state.key()`, which includes the rows, cols and tilt interval. So entries from different rule sets never collide in the shared module-level dict (U6).
- `move_values` has length `cols` and puts `None` on full columns (and on every column for a finished game). `best_actions` returns the ascending columns that reach the maximum.
- The size guard runs first in all three public functions. Nothing mutates a state, because every transition goes through `TiltState.play`. Recursion depth is at most 20, so it is safe.

There is no scope creep, and no NumPy, torch or device code is involved.

**Tests.** I couldn't run the test command myself: this session's permission layer blocked both `pytest` and a one-line `python -c` ("requires approval"). The evidence is the orchestrator's run in TESTRESULTS (2026-12-11 15:14 M3-a1-junior: 248 passed, 3 deselected, node 1 passed). Codex's independent run agrees, including the 3 slow tests (empty 4×4 boards are draws with and without tilt; 4×5 solves take 0.4–2 s). I also checked the grader and `tests/test_solver.py` against the code by reading them.

**Codex items:**
- R12 (test, for Claude): this is a real problem but not a blocker for this review (see my note on the item). The test-writer still owes `tests/milestones/test_M0.py` (PROMISES lines 15–16). Those lines stay open. I didn't add a duplicate.
- R13 (test, for Claude): agreed, worth adding. The code is right today. Added to PROMISES.md as `M4a (tests)`.

**Answers to UNSURE:**
- U4: keep it. `best_actions` → `[]` and `move_values` → `[None] * cols` on a finished game are consistent with "no legal columns". M5b's held-out format also expects `null` exactly on full columns.
- U5: keep the guard first. SPEC states it unconditionally, and nothing in the project solves boards larger than 4×5.
- U6: fine. Values don't depend on what is in the cache because the key is exact, so a process-wide memo can't change a result.

**New items:**
- **R14** (nit, optional) — `tiltaz/solver.py::_CACHE` is never bounded. For the generators planned for M5b (many 4×4/4×5 positions in one process), memory grows with the number of distinct positions reached. On these board sizes that is at most a few million small entries, which is acceptable. If a later script solves many 4×5 boards in one process and memory becomes a problem, call `clear_cache()` between batches there. No change now.
- **R15** (nit, optional) — `best_actions` runs `_check_cells` once itself and again through `move_values`. This is harmless, so drop one only if the file is touched anyway.

VERDICT: APPROVED

## Codex — 2026-12-11 — after M5a (first pass)

The prescribed command exited 0 with 279 Python tests passed, 3 deselected, and 1 Node test passed. This agrees with the newest TESTRESULTS entry. There is no `_dev/DECISIONS.md` in the checkout.

- **R16** — `tiltaz/c4solver.py::PonsSolver.__init__` and `_run` pass a relative executable path through unchanged when the child switches to the empty working directory. With the same executable fake, `scripts/make_c4_heldout.py --solver` succeeded with an absolute path and raised `FileNotFoundError` with the equivalent `./…/fake-pons` path. Resolve caller-relative executable paths before changing the child's working directory and preserve PATH lookup for bare command names if supported.
- **R17** (test, for Claude) — The wrapper tests pass absolute paths, and the CLI check in `tests/milestones/test_M5a.py::test_collect_filters_before_and_after_labelling_and_splits_in_stream_order` calls `main()` in-process. Add a subprocess regression using `sys.executable` and a caller-relative `--solver ./…` path. Assert that the fake runs in an empty working directory and the CLI writes a valid document. Run the script using the documented package setup so the test also exercises the normal entry point.
- **R18** (test, for Claude) — `tests/milestones/test_M5a.py::test_candidates_are_seeded_varied_and_replay_as_live_classic_positions` checks replay, range, variety, and reproducibility but leaves the move selection policy untested. All 31 M5a acceptance and unit tests passed with `HEURISTIC_P = 0.0` set in memory. That mutation replaces the specified 80% heuristic play with uniform play and changes the held-out sample. Use a controlled RNG to assert the requested target range, both move branches around the 0.8 cutoff, and reuse of the same RNG when an early terminal game is discarded.
- **R19** (test, for Claude) — The output assertion in `tests/milestones/test_M5a.py::test_collect_filters_before_and_after_labelling_and_splits_in_stream_order` checks the completed bytes but cannot tell whether publication was atomic. All 31 M5a tests passed when `runio.atomic_write_bytes` was replaced in memory with a direct destination write. Add a `main()` assertion that spies on the existing atomic writer and checks the destination and serialized bytes passed to it.
- **R20** (test, for Claude) — The two due M0 test promises at the end of BRIEF remain open (carryover from R12). The copied-tree check in `tests/milestones/test_M5a.py::test_promise_m0_referee_is_executable_and_passes_in_a_copied_tree` creates its own one-assertion M0 file. The real `tests/milestones/test_M0.py` is still absent from both the checkout and Git index. Have the test owner commit the promised M0 acceptance module, verify the referee, and close both entries. The first-pass request explicitly makes open due promises blocking for this recommendation. Both entries remain assigned to the test owner.

VERDICT: CHANGES
