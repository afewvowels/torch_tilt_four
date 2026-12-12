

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

## Codex — 2026-12-12 — after M6b (first pass)

- **R42** — `tiltaz/mcts.py::MCTS._run_batched` subtracts and adds virtual loss directly on floating-point real `W`. The operations are not inverse for evaluator values such as 0.1, so the final edge can differ from the sum of the real backups required by M6b. Reproduce on an empty 4×4 tilt-off board with `c_puct=10`, two simulations, column-0-only priors, and values −0.1 at depth one and 0 elsewhere. Both paths visit column 0 twice, but batched root `W` is 0.09999999999999998 instead of 0.1. Keep pending visits and penalties separate from real accumulators, include them in selection, and remove them before the ordered real backups. Preserve immediate terminal backups even when they share an edge with pending paths.
- **R43** (test, for Claude) — `tests/milestones/test_M6b.py::reference_batched_search` excludes terminals. The mixed search tests check bounds and totals, and the hand-worked terminal tests can pass even when terminal selections consume batch capacity. An in-memory mutation that capped total selections per batch at `leaf_batch` (including terminal selections) and also reversed real backup order passed all 59 M6b grader and MCTS unit tests. Add the R2 start with priors {1: 0.36, 0: 0.33, 2: 0.31}, `c_puct=4`, `leaf_batch=2`, and three sims. After the root-only call, expect one call containing move histories [1] then [2], with the terminal win in column 0 selected in between. Expect one visit per column 0–2 and root `q=1/3`.
- **R44** (test, for Claude) — `tests/milestones/test_M6b.py::test_empty_7x7_batches_are_distinct_bounded_and_leave_no_virtual_loss` checks per-column root visits but only the aggregate root value. `test_batched_search_matches_independent_reference` sorts each evaluator call and uses dyadic stub values, so the checks do not establish the required backup order or verify final statistics for every edge, especially on the last batch. Capture the completed tree in a test and compare each edge's `N/W` with a ledger of real backups. Include the R42 fixture, and record `_backup` paths in a multi-leaf batch to assert that they follow selection order.
- **R45** (test, for Claude) — The due `PYTHONUSERBASE` promise appears twice in `_dev/BRIEF.md` and remains open in `_dev/PROMISES.md`. `tests/milestones/test_M4a.py::test_script_reproduces_committed_fixture_bytes_twice` still sets `PYTHONUSERBASE`, and `scripts/make_fixtures.py::_ensure_tiltaz` still carries the fallback. The review request explicitly makes this due promise blocking. Port the test to the existing M6a `PYTHONPATH` setup, preserve its byte comparisons, then remove the fallback and tick both records.

The prescribed test command passed (454 pytest tests, 3 deselected, and 5 Node test files). The checkout has no `_dev/DECISIONS.md`. Review recommendation is CHANGES.
