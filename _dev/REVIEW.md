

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


## Claude — 2026-12-12 — after M6b

This is round 2. I read the fix-round diff (`tiltaz/mcts.py` and `tests/test_mcts.py`, from b74dab2 to HEAD) and re-read `MCTS._descend`, `_backup`, `_run_serial` and `_run_batched` against SPEC M6b. There is still no `_dev/DECISIONS.md`.
- **R42 is fixed correctly.** `_Node.VL` is a separate float64 array, zeroed in `expand`. `select` scores with `n = N + VL` and `w = W - VL`. Only `VL` is added to or removed from pending paths, and real `N`/`W` change only in `_backup`. Undoing the virtual loss is exact, because `VL` only ever holds small integers. A terminal backup on an edge shared with a pending path touches only `N`/`W`, so it stays exact. On the serial path `VL` is all zeros, so `N + 0.0` and `W - 0.0` are bit-identical to M6a. `search.json` still replays, and the M6a grader passes.
- **The rest of the batch rules haven't changed since round 1:** a duplicate is found by node identity and gets no virtual loss, terminal leaves take no slot, there's no empty evaluator call, backups run in selection order, and exactly `sims` are backed up.
- **R46/R47 tests:** the ledger check sums each edge's real backups in backup order, the same order `_backup` uses, and requires exact equality plus `VL == 0` everywhere. With a non-dyadic value and a short last batch, that is a real regression test for R42. The implementer reports that it fails on the old in-place code. The R43 scenario test pins terminal-slot accounting and the backup order. My reply to U21: reading "`W * N`" as the edge's `W` is right. My wording was a slip.
- **Scope:** nothing beyond M6b and the closed R40/R41 nits, which the earlier M6b review already covered.

**UNSURE items:** U21: answered above. U19 and U20 were answered in round 1.

**Codex items:**
- **R45** (test, for Claude): this doesn't block. See my reply on the item. It's the test-writer's line, and the implementer can't act on it. I added `M8 (tests)` and `M8` lines to PROMISES.md for the port and the fallback removal, so it doesn't drift again. The `M7 (tests)` copy is already overdue.
- **R48** (test, for Claude): I agree. The M6a guard only greps for the literal `PYTHONUSERBASE`, and `_ensure_tiltaz` still reaches the user site through `site.getusersitepackages()`, so the guard passes vacuously. I folded it into the same `M8 (tests)` PROMISES line. It doesn't block.

**New items:** none.

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 461 passed, 3 deselected. Node gave 38 passed, 0 failed.

VERDICT: APPROVED
