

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
