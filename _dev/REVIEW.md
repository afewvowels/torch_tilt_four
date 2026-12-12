

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

## Claude — 2026-12-11 — after M4b

I read `web/tilt.js` line by line against `tiltaz/game.py`, SPEC §2.3, §2.6 and M4b, and I read both JS test files. There is no `_dev/DECISIONS.md`, and no promises are due by M4b.
- **Exports:** exactly the §2.6 list. Boards are `Int8Array(rows*cols)` row-major. `settle` and `tilt` return `{board, moves}` with `[fr, fc, tr, tc]` arrays.
- **Rotate:** `rotateCw` computes `new[r][c] = old[rows-1-c][r]` with a `(cols, rows)` result. `tilt` passes the swapped dimensions to `settle`.
- **Settle:** same loop as Python, so the moves come out column ascending, then `from_r` descending.
- **`fours`:** same scan as Python, and the returned Set holds numbers.
- **`mirrorMoves`:** the sort comparator matches Python's `(m[1], -m[0])` key.
- **`play`:** checks run in Python's order: game over, int, range, full column. The ply steps (1)–(5) run in order. Step 4 uses `legalActions()` while `outcome` is still null, so it is a plain full-board test, as in Python.
- **`fromBoard`:** checks run in Python's order: values, floating piece, count, four, full. The board is copied, not aliased.
- **`copy`:** deep-copies `moves` and `lastTilt`.
- **Values and encoding:** `terminalValue`, `pliesUntilTilt`, `legalMask` (zeros when terminal) and `encode` (`[plane][r][c]`, `/8` planes) all match.
- **Purity:** no DOM or Node APIs in the module.

U15: agreed. Keep `drop`, `MIN_SIZE`, `MAX_SIZE`, `N_PLANES` private. A later milestone that needs one (M7, M24b) adds the export under the Python name.

**Codex items:** I agree with R29, R30 and R31. All three are real gaps in the JS tests, and the code already behaves correctly in each case. They are test items, so they don't block. R29 asks for a change to the read-only grader. I moved all three into one `M7 (tests)` line in PROMISES, as checks for `web/test/tilt.test.js` or M7's grader.

**Tests.** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"` here. Pytest: 351 passed, 3 deselected. Node: 20 passed, 0 failed (exit 0).

**New items:** none.

VERDICT: APPROVED

## Test ideas for later — M6a (from the test review, not blocking; for the test owner)
- Add a `NetEvaluator` test: it should run under no-grad (`torch.is_grad_enabled()` false inside the net's forward), give zero prior to illegal columns, and return priors that sum to 1.
