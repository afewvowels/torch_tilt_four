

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
## Codex — 2026-12-12 — after M6a (first pass)

- **R32** — The R26 promise is marked complete, but `scripts/make_fixtures.py::_ensure_tiltaz` still adds the `PYTHONUSERBASE` site directory to `sys.path` through `site.getusersitepackages()`. The pre-review BRIEF listed removal as due by M6a, and the M6a grader's source check only checks for the literal environment variable name. In an isolated copy using the M4a test setup, the current generator passed, removing the fallback gave `ModuleNotFoundError: No module named 'tiltaz'`, and supplying the copied package through `PYTHONPATH` restored generation with the fallback removed. Have Claude port the M4a subprocess setup while preserving its fixture assertions, then remove the user-site fallback and retain the plain import and checkout-root fallback. The M6b follow-up in PROMISES already tracks this dependency.
- **R33** (test, for Claude) — `tests/test_mcts.py::test_net_evaluator_masks_normalises_and_runs_without_grad` and `test_net_evaluator_drives_a_search` allow `NetEvaluator.evaluate` to discard both network heads. An in-memory change that zeroed policy logits before masking and zeroed the returned values passed all 55 M6a and MCTS tests. That would feed uniform legal priors and zero values into every trained search. Use a deterministic recording net with distinct nonuniform logits and distinct signed values for two different states. Check the batch against the states' encodings and compare each output row with its expected masked softmax and exact value.
- **R34** (test, for Claude) — `tests/milestones/test_M6a.py::test_root_noise_is_seeded_mixes_into_priors_and_steers_the_search` and `test_root_noise_follows_dirichlet_alpha_and_frac_statistically` supply a fresh generator for each search. In the same in-memory run, drawing from a deep copy of the supplied generator also passed all 55 tests. That leaves the caller's stream untouched and reuses the same noise on repeated searches of the same state when no other randomness is consumed between them. In `tests/test_mcts.py`, reuse one generator across two searches and verify the successive root prior vectors against the draws from an independently seeded generator or a recording RNG with two distinct draws.

The serial PUCT code matches the M6a and Hex M5 rules on the reviewed paths. The fixture covers all required starts and budgets, and the grader checks it against an independent search. This checkout has no `_dev/DECISIONS.md`. The offline API lookup worked when run with the docs venv interpreter and confirmed the NumPy and PyTorch APIs used by the change. The prescribed test command exited 0 with 406 pytest passes, 3 deselected, and all three Node test files passing. Running the Node files directly confirmed 20 individual passes.

VERDICT: CHANGES
