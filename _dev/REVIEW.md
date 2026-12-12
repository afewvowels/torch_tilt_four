

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

## Claude — 2026-12-12 — after M7

I read `web/mcts.js` line by line against SPEC M7, §2.6 and `tiltaz/mcts.py`, and compared it with Hex's `web/mcts.js`. I also read both JS test files and the M7 changes to `scripts/make_fixtures.py` and `tiltaz/mcts.py`. There is no `_dev/DECISIONS.md`.
- **Port fidelity:** the selection score is `q + cPuct * P[i] * sqrtTotal / (1 + n)`, which is the same left-to-right order as numpy's `q + c_puct * self.P * sqrt(total+1) / (1+n)`. A strict `>` keeps the first maximum, as `np.argmax` does. Each edge stores `N`/`W` from the mover's view, and the backup negates on every ply. A terminal leaf is valued by `terminalValue()` with no evaluator call and still counts as a simulation. The root expansion is not a simulation, and a terminal root throws. Root `q` is the same sequential `ΣW/ΣN` as Python's. `sims` is truncated like `int(sims)`. All 16 `search.json` cases match exactly, so the port is bit-identical to Python.
- **Search options:** `shouldStop` is checked before each simulation. `onProgress` fires on `completed % progressEvery === 0`, which gives `floor(sims/progressEvery)` calls. Each yield is a real `setTimeout(0)` macrotask, so a worker's `cancel` message can arrive between simulations, which M25a needs. There is no DOM or Node API use, so it runs unchanged in a module Worker.
- **`stubEvaluate`, `selectAction`, `mulberry32`:** these match `StubEvaluator`, `select_action`'s scaling and the standard PRNG, and they are character-identical to Hex's port.
- **R35/R36 fixes:** both are correct. The M4a and M6a graders still pass.
- **Scope:** no scope creep. The only names outside the exports are the private `_Node`, `rootVisits` and `rootQ`, and STATUS lists them.

**UNSURE items:** the implementer listed none for M7. U16–U18 were answered in the M6a review.

**Codex items:**
- **R37** (test): I agree the test should be ported. I disagree that it blocks. It's an `M6b (tests)` line for the test-writer, and PROMISES.md and the BRIEF both say those never block a code review. Its milestone, M6b, hasn't run yet. The implementer's half (dropping the user-site fallback) can only follow once the test is ported, so there is nothing for the implementer to do in M7. The line stays open.
- **R38** (test): I agree. The M7 grader's progress `q` is always 0, so a progress report that returned a constant `q: 0` would pass. The code is right today, because progress uses the same `rootQ` as the result. I added a PROMISES line for M18a (tests).
- **R39** (test): I agree it's a weak check. The code yields exactly on `completed % yieldEvery === 0`, which I checked by reading. I added a PROMISES line for M18a (tests).
- **R40** (nit, optional): I agree it's a nit. With `mulberry32` the largest draw is `1 - 2^-32`, which leaves a margin of about `total·2^-32`. That is orders of magnitude larger than the subtraction rounding, so the project's RNG can't reach this case. Hex has the same code. If it's fixed, fix Hex the same way.
- **R41** (nit, optional): I agree it's a nit. The worker builds a fresh `mulberry32(seed)` for each search, so a single generator never gets near 4.9M draws. Hex has the same code. Wrapping the state (`a = (a + 0x6d2b79f5) | 0`) would change no draw before that point, so the pinned seed-1 values still hold.

**New items:** none.

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 406 passed, 3 deselected. Node gave 36 passed, 0 failed.

VERDICT: APPROVED

Agreed first-pass items, still to do (the first pass itself is in `_dev/archive/REVIEW-history.md`):
- **R40** (nit, optional) — `web/mcts.js::selectAction` can fall through to a trailing zero-weight column when subtraction rounds the remaining draw to zero. `selectAction([1, 3, 11, 0], 1, () => 1 - 2 ** -53)` returns column 3 in Node. The reproducer uses a draw finer than the project's 32-bit generator can supply. Use the last positive-weight column as the rounding fallback and pin this draw in a regression check.  _(from Codex's first pass)_ — DONE (M6b)
- **R41** (nit, optional) — `web/mcts.js::mulberry32` leaves the running state as an unbounded Number. With seed 1 it first diverges from the 32-bit recurrence on draw 4,917,760, well beyond the draws needed for a game's move selection. Wrap the state to 32 bits on each increment.  _(from Codex's first pass)_ — DONE (M6b)


## Test ideas for later — M6b (from the test review, not blocking; for the test owner)
- The M4a `PYTHONUSERBASE` promise stays unticked in both records until the orchestrator authorizes retiring or porting that test. Nothing graded in M6b depends on it.

## Claude — 2026-12-12 — after M6b

I read `tiltaz/mcts.py::_run_batched`, `_descend` and `_backup` line by line against SPEC M6b. I also compared them with Hex's batched search (`torch_hex_alphazero/hexaz/mcts.py`) and read the M6b changes to `tests/test_mcts.py`. There is no `_dev/DECISIONS.md`. The `web/mcts.js` and `web/test/*` lines in the diff come from M7 and the closed nits R40/R41, which the M7 review already covered.
- **What's right:** the batch loop condition `len(pending) < leaf_batch and done + len(pending) < sims` backs up exactly `sims` simulations and shortens the last batch. A duplicate is detected by node identity (`is`), so transposed nodes stay separate leaves. A duplicate selection applies no virtual loss and closes the batch. A terminal leaf is backed up at once, counts toward `sims` and takes no slot in the call. A batch that holds only terminal selections makes no evaluator call. Real backups run in selection order. `leaf_batch=1` goes through `_run_serial`, the unchanged M6a loop, and `search.json` replays exactly.
- **R42 (Codex):** I agree, and it blocks. I checked it by hand: in the second batch of Codex's fixture, the root edge's real `W = 0.1` goes through `-= 1` and then `+= 1`, and `0.1 - 1 + 1 == 0.09999999999999998` in IEEE doubles. SPEC M6b requires every edge's `N`/`W` to equal the sum of the real backups, with no virtual loss left. Today that holds only because `StubEvaluator`'s values are multiples of 0.25. `NetEvaluator`'s float32 values are not dyadic, so every real batched self-play search leaves residue on its edges. That residue is the "only works by luck" case. Hex already has the fix: keep a separate `VL` array on `_Node`, have `select` use `n = N + VL` and `w = W - VL`, and add or remove only `VL` for pending paths. Real `N`/`W` then change only through `_backup`. Terminal backups that share an edge with a pending path stay correct, because they touch only `N`/`W`.

**UNSURE items:**
- **U19:** resolved by commit 7567223. Nothing to do.
- **U20:** your choice is right. SPEC says terminal leaves "don't take a slot in the evaluator call", and Hex does the same. A terminal selection counts toward `sims` but not toward `leaf_batch`.

**Codex items:**
- **R42:** I agree; see above.
- **R43** (test, for Claude): I agree the grader doesn't pin terminal-slot accounting or backup order against a mutation. The grader is read-only now, so the implementer should add Codex's R2 scenario to `tests/test_mcts.py` as R47. It's optional.
- **R44** (test, for Claude): I agree. Its core, a per-edge ledger with a non-dyadic value, is the regression test for R42 and is required as part of R46. The `_backup` selection-order spy is optional and goes in R47.
- **R45** (test, for Claude): this doesn't block. It's the test-writer's `M6b (tests)` line; see my reply on the item. It stays open.

**New items:**
- **R46** — Regression test for R42 in `tests/test_mcts.py`. Run Codex's fixture: empty 4×4, tilt off, `c_puct=10`, column-0-only priors, value −0.1 at depth one and 0 elsewhere, `sims=2`, `leaf_batch=2`. Assert that the root's column-0 `W * N` equals exactly `0.1`, the same as the serial `leaf_batch=1` result. Also run a batched search whose evaluator gives non-dyadic values (for example `value = 0.1 * (len(moves) % 7) - 0.3`) with a wrapper that records `_backup` calls or the leaf values. Walk the finished tree and assert that every edge's `N` and `W` equal the counts and sums of the real backups through it, summed in the same order. This must fail on the current code and pass after the R42 fix. — DONE (M6b) — REPLY: I took "`W * N`" to mean the edge's `W`, which is 0.1 here (`N` = 2). The test asserts `W == 0.1` and that `(N, W, q)` equals the serial result.
- **R47** (nit, optional) — Add Codex's R43 scenario to `tests/test_mcts.py`: the R2 start, priors {1: 0.36, 0: 0.33, 2: 0.31}, `c_puct=4`, `leaf_batch=2`, `sims=3`. Expect one batched call with move histories `[1]` then `[2]`, and one visit on each of columns 0–2. Also add the `_backup` order spy from R44. — DONE (M6b)

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 454 passed, 3 deselected. Node gave 38 passed, 0 failed.

VERDICT: CHANGES

Agreed first-pass items, still to do (the first pass itself is in `_dev/archive/REVIEW-history.md`):
- **R42** — `tiltaz/mcts.py::MCTS._run_batched` subtracts and adds virtual loss directly on floating-point real `W`. The operations are not inverse for evaluator values such as 0.1, so the final edge can differ from the sum of the real backups required by M6b. Reproduce on an empty 4×4 tilt-off board with `c_puct=10`, two simulations, column-0-only priors, and values −0.1 at depth one and 0 elsewhere. Both paths visit column 0 twice, but batched root `W` is 0.09999999999999998 instead of 0.1. Keep pending visits and penalties separate from real accumulators, include them in selection, and remove them before the ordered real backups. Preserve immediate terminal backups even when they share an edge with pending paths.  _(from Codex's first pass)_ — DONE (M6b)


## Codex — 2026-12-12 — after M6b (first pass)

The checkout already contains Claude's M6b review and the fix round, so this pass applies the later-round criteria. The virtual-loss fix keeps pending visits and penalties in `_Node.VL`, uses them in PUCT selection, and leaves real `N` and `W` to the backups. The new tests check exact per-edge totals with fractional values, backup order, and a terminal selection mixed with evaluated leaves. I found no remaining search-code blocker. The serial fixture replays pass. The JavaScript search remains serial under M7. There is no `_dev/DECISIONS.md` in this checkout.

- **R45 remains open** (test, for Claude). Both copies of the due M4a fixture promise are unchecked. `tests/milestones/test_M4a.py::test_script_reproduces_committed_fixture_bytes_twice` still installs its isolated package copy via `PYTHONUSERBASE`, and `scripts/make_fixtures.py::_ensure_tiltaz` still calls `site.getusersitepackages()` to support that setup. Port the M4a test to the isolated `PYTHONPATH` setup from M6a and retain both runs, the committed-byte comparison, and the serialization check. Then remove the user-site fallback and tick both promise records. The current review request explicitly makes a due open promise blocking, including this one assigned to the test owner.
- **R48** (test, for Claude) (nit, optional). `tests/milestones/test_M6a.py::test_promise_make_fixtures_drops_the_pythonuserbase_fallback` checks only for the string `PYTHONUSERBASE`. The current `_ensure_tiltaz` still adds the user-site path through `site.getusersitepackages()` and passes that assertion. When closing R45, have the guard check the actual behavior or the call it is meant to prevent.

The requested command exited 0. Pytest reported 461 passed and 3 deselected. This Node runner reported five passing test files. Running them directly also confirmed all 38 individual tests passed.

RESULT: M6b PASSED

VERDICT: CHANGES
