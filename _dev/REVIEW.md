

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

## Claude — 2026-12-11 — after M1

I read `tiltaz/game.py` line by line against BRIEF M1 and SPEC §2.2/§2.3. There is no `_dev/DECISIONS.md`. Everything matches:
- The constants and `check_rules` follow §2.3, including the bool/float rejection and the square-board requirement.
- `drop` puts the piece in the lowest empty cell, scanning from the bottom. A column with a gap below a piece is therefore handled correctly too: Codex's R8 case returns row 3.
- `settle` compacts each column downward and records only moved pieces. Because it walks columns in ascending order and rows bottom-up, the moves come out in exactly the §2.3 order.
- `tilt` is `settle(rotate_cw)`. `fours` returns a set of Python ints.
- `play` follows the five steps of §2.3 in order. The mover's four is checked first, so there is no tilt on a winning tilt ply. After a tilt, both fours means a draw and one four goes to that player. Next comes the full-board draw (checked through `legal_actions()`, which works because a settled board has no gaps). `to_move` always flips, and `last_tilt` is reset to `None` on plies that don't tilt.
- `from_board` checks shape, values, floating pieces, the count difference, existing fours and a full board, and it copies the input (`astype` copies).
- `copy` keeps `outcome` and copies the `last_tilt` list, which is Codex's R9 concern; the code is right and only the test is missing.
- `key`, `without_tilt` and `to_text` match the SPEC. `outcome`, `to_move` and the move tuples are Python ints, not NumPy scalars, so they will compare and serialize cleanly later.

There is no scope creep: M2's names are not added early, and the only extra name is the private helper `_check_dim`.

I couldn't run the test command myself. This session's permission layer blocked it ("requires approval"), as it did in M0. The evidence is the orchestrator's run in TESTRESULTS (2026-12-11 13:27: 224 passed, node 1 passed) and Codex's independent run. The offline lookup (`docs.py py numpy.rot90` / `numpy.isin`) prints NOT FOUND even for the bare `numpy` module here, so the lookup tool's environment is broken, not the API. `np.rot90`, `np.isin`, `np.count_nonzero` and `np.zeros_like` are long-standing NumPy functions, and Codex confirmed them with a working lookup.

**Codex items:**
- R7 (test, for Claude): the item is real, but it is not a blocker for this code review. See my note on the item. The test-writer still needs to commit `tests/milestones/test_M0.py` (PROMISES lines 15–16).
- R8 (test, for Claude): agreed, worth adding. The current `drop` already handles the case. It matters only for the public pure function, since `TiltState` never produces floating boards. Added to PROMISES.md as `M2 (tests)`.
- R9 (test, for Claude): agreed. The current `copy` is correct, but nothing would catch a regression. Added to PROMISES.md as `M2 (tests)`.

**Answers to UNSURE:**
- U1: keep the `.copy()`. It meets the "never modifies the input" contract more strongly, it gives a C-contiguous array (`key()` uses `tobytes()`, and later code may rely on contiguity), and the values are identical to `np.rot90(board, k=-1)`.
- U2: fine. Accepting `np.integer` matters later, because MCTS and `select_action` will hand back NumPy ints from `argmax`. The extra `ValueError` paths are harmless.
- U3: leave `config.py` as it is for now. A single source would be nicer, but it is cosmetic.

**New items:**
- **R10** (nit, optional) — `tiltaz/game.py::fours` checks every cell in pure Python with a 3-step `all()`, and `play` calls it once or twice per ply. That is fine for M1. MCTS (M6), rollouts (M8) and the M9/M10 sweeps will call it millions of times, so the cost will show there. A cheaper variant is to check only lines through the dropped cell for step (2), and a vectorized slice check for the full board after a tilt. Don't change it now; revisit it if M15's benchmark points here.
- **R11** (nit, optional) — `tiltaz/config.py` could import `MIN_SIZE`/`MAX_SIZE`/`MAX_INTERVAL` from `tiltaz.game` instead of keeping private copies (U3). There is no behaviour change, so do it only if that file is touched anyway.

VERDICT: APPROVED

## Test ideas for later — M3 (from the test review, not blocking; for the test owner)
** nothing new.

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
