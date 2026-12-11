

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

## Claude — 2026-12-11 — after M2

I read the M2 additions to `tiltaz/game.py` line by line against BRIEF M2 and SPEC §2.3. There is no `_dev/DECISIONS.md`. Everything matches:
- `encode_arrays`: float32 `[T,4,R,C]`. Plane 0 is `rel == 1` and plane 1 is `rel == -1`; planes 2 and 3 broadcast `until/8` and `interval/8`. Both are 0 when tilt is off, because `plies_until_tilt()` and `tilt_every` are 0 then.
- `encode` goes through `encode_arrays`, so the acceptance identity holds by construction. `board * to_move` stays int8 under NumPy 2's weak-scalar rule.
- `legal_mask`: uint8 `[cols]`, built from the top row, all zeros when the game is over.
- `mirror_board`, `mirror_action` and `augment_mirror` are exactly §2.3, and they return new arrays.
- `mirror_moves` re-sorts by `(col, -from_r)`, which is the §2.3 settle order.
- The reviewed M1 code is untouched, and nothing is added beyond the §2.2 names.

The CCW grader uses its own rules (`np.rot90(k=1)` plus its own compaction) for the full 5×200 games.

Tests: this session's permission layer blocked `pytest` and `node --test` ("requires approval"), so I couldn't re-run them. The evidence is the orchestrator's run (TESTRESULTS 2026-12-11 15:24: 269 passed, node 1 passed) and Codex's independent run. `docs.py py numpy.asarray` prints NOT FOUND here, the same broken lookup environment as in M1. Codex verified the NumPy calls with a working lookup.

Promises: none are due for the implementer in M2. The four `M2 (tests)` lines are ticked, and the grader covers R8, R9 and the `as_lists` nit. The R7 / M0 grader is still missing from `tests/milestones/`, even though its PROMISES lines are ticked. That is a test-writer item and does not block this code review (same ruling as after M1).

**Codex items:**
- R12 (test, for Claude): agreed. The mutation is contrived, but a whole-vector comparison costs nothing, and M6/M12 will use the mask as a boolean/multiplier. Added to PROMISES.md as `M3 (tests)`. It doesn't block the implementer.

**Answers to UNSURE:**
- U4: fine as it is. The returned view keeps its own freshly allocated buffer alive, and nothing else references it. A `.copy()` would only cost time.
- U5: keep the `.copy()`, consistent with U1.
- U6: both choices are fine. The extra `ValueError` paths in `encode_arrays` are harmless, and `mirror_action` needs no validation.

No new items.

VERDICT: APPROVED
