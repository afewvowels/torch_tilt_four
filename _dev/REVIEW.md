

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

## Claude — 2026-12-11 — after M4a

I read `scripts/make_fixtures.py`, `tests/test_make_fixtures.py`, the new `tests/milestones/test_M0.py` and the grader against SPEC M4a and §2.1–§2.3. There is no `_dev/DECISIONS.md`. The generator matches the SPEC:
- **`games.json`:** R2–R6 use their §2.3 start boards and prescribed moves. `start_ply` and `start_to_move` come from `from_board`. There are 10 full random games for each of the five presets, with duplicates rejected. `terminal_value` = `outcome * to_move`, which agrees with `terminal_value()`.
- **`settle.json`:** it has R1 and the post-drop boards of R3–R5. Each of those boards is checked against `drop` applied to the game's start board, so the fixture can't drift from the game. `stack_settle` has three floating pieces at rows 1, 2 and 4 of column 2, so there's a gap and nothing touches the floor. The 10 random 7×7 tilt boards are distinct, live snapshots from tilt-off play, so they are compacted and have no four. The stale `random_tilt_05` (it had a four) is gone.
- **`encode.json`:** it has the 6×7 opening, a full column (still live), and a finished game. For 7×7 with intervals 3, 4 and 5 it has `before` (`plies_until_tilt` 1) and `after` (the ply that tilted, `plies_until_tilt` N). Their parities differ, so P1 and P2 are both to move. There are 3 distinct mirror games on (7,7,4), each with at least 5 plies, so each one contains a tilt. `internal_moves` = `mirror_action(display_moves)`. Every entry has a `kind`.
- **Format:** `sort_keys=True, indent=1`, one trailing newline, written through `runio.atomic_write_bytes`. Each maker uses its own `random.Random(1234)`. All values are plain Python ints and floats. The output path comes from `__file__`, not the cwd.

No torch or numpy APIs are new (`np.zeros`, `np.array`, `np.count_nonzero`).

**Tests.** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"` here: 351 passed, 3 deselected, and node 1 passed (exit 0).

**Codex items:**
- R26: not needed (see my note on the item). The bootstrap only runs after a plain `import tiltaz` fails, so it never fires in the documented setup. I checked that the docs venv has no `tiltaz` installed, so without the bootstrap the read-only grader would fail. I added cleaning it up to PROMISES as an `M6a` line, after the test change below.
- R27 (test): agreed that the test is fragile. It provisions the package through `PYTHONUSERBASE`, which venvs ignore, so it only passes because of the script's fallback. `PYTHONPATH=<copied dir>` gives the same isolation with no fallback needed. That's in PROMISES as `M6a (tests)`, since M6a extends this script and its reproduction test. It doesn't block this milestone.
- R28 (test): agreed. Nothing pins `1234` independently: changing `SEED` and regenerating the fixtures still passes everything. I added a seed-spy check to PROMISES as `M6a (tests)`. It doesn't block either.

**Answers to UNSURE:**
- U13: acceptable for now, for the reasons under R26. The documented setup never reaches the `sys.path` inserts. The user-site branch exists only for the grader, and it goes away under the M6a promise. Keep the checkout-root fallback: SPEC's "Run as `python scripts/make_fixtures.py`" needs it when there's no editable install, because `sys.path[0]` is then `scripts/`.
- U14: fine. Line 10's claim is true now that `test_M0.py` is committed, and the file runs the referee only on copied fake trees. No un-tick is needed.

**New items:** none.

VERDICT: APPROVED

## Codex — 2026-12-11 — after M4b (first pass)

I compared `web/tilt.js` with SPEC §2.3, §2.6 and M4b and with the Python rules reference. I found no implementation defect in the reviewed paths. The exports match §2.6 (U15). The checkout has no `_dev/DECISIONS.md`, no Python M4b grader, and no open promises due by M4b. The milestone grader is `web/test/M4b.test.js`. The rules module uses standard JavaScript and has no Factorio or Python library APIs.

Each of the three changes below passed the complete Node suite when applied independently in a temporary copy. The implementation in the checkout already has the correct behavior in all three cases.

- **R29 (test, for Claude)** — `web/tilt.js`, `TiltState.legalActions()`. The only direct assertion in `web/test/tilt.test.js` uses a full-board draw, so removing the terminal guard still passes. In the full-column and finished-game test in `web/test/M4b.test.js`, assert `fullColumn.legalActions()` equals `[1, 2, 3]` and `finished.legalActions()` equals `[]`. The winner fixture has empty columns, so this verifies that a terminal state suppresses actions that would otherwise be available.
- **R30 (test, for Claude)** — `web/tilt.js`, `TiltState.copy()`. The copy checks in `web/test/tilt.test.js` use a live state, so dropping the assignment of `outcome` passes. Copy the R3 non-mover win from the existing R3/R4/R5 test and assert that the copy keeps P1 as the outcome, reports terminal, and returns `+1` from `terminalValue()`. Otherwise a copied terminal position can be treated as live.
- **R31 (test, for Claude)** — `web/tilt.js`, `TiltState.fromBoard()`. The successful calls in both JS test files leave their input arrays untouched after construction. Storing the caller's array directly passes, despite violating the M1 copy semantics that M4b ports. Extend the valid-board case in the `fromBoard` test in `web/test/tilt.test.js` by changing a cell in the supplied array after construction and asserting that the state's board still contains its original pieces.

The requested test command exited 0 on the checkout. Pytest reported 351 passed and 3 deselected. Node v22.6.0 reported three passing files in test-runner mode. Running the files individually confirmed all 20 subtests passed.

VERDICT: CHANGES
