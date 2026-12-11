

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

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
