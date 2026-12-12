

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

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

## Test ideas for later — M8 (from the test review, not blocking; for the test owner)
- **Check which multiprocessing context is used (Codex's point, kept as a promise).** The marker catches `fork`, but a `forkserver` pool would also pass. In practice forkserver also gives fresh module state, so this is minor. The next test-writer can wrap `multiprocessing.get_context` with monkeypatch to record which method was asked for, and assert it is `"spawn"` (through the public `multiprocessing` API, not the implementer's private names).

## Codex — 2026-12-12 — after M8 (first pass)

- **R49** — `tiltaz/arena.py::run_match` (lines 233–235) allows evaluator state to carry across games. Every argument tuple holds the same two players. By default, `Pool.starmap` can pickle several argument tuples together, preserving the shared player references within the chunk. On 4×4 tilt 3 with the grader's `CountingEvaluator` pair, `make_openings(4, 8, 0)`, match seed 5 and `jobs=2`, zero-based games 1, 3, 5, 7, 9, 11, 13 and 15 differed from isolated replays using their recorded seeds. The serial path also passes the same mutable players to every game and diverged on 14 of 16 records in that reproduction. Reseeding masks the leak for rollout self-matches. Send each parallel game as its own pickle payload (for example, `starmap(..., chunksize=1)`) and give serial games independent evaluator state too, so a stateful evaluator without `reseed` replays from the same starting state in either mode.
- **R50** (test, for Claude) — `tests/milestones/test_M8.py::test_run_match_jobs_2_gives_each_game_fresh_copies_of_the_players` schedules only four games on two workers, so the default chunk size is one and the broken implementation passes. Use the R49 reproduction or another fixture with more than eight games on two workers. Compare each game's record with its isolated replay and verify the parent counters stay unchanged. Check the same fixture with `jobs=1` to cover serial replay and worker-count parity.

The R45/R48 fixture-import promises due by M8 are complete. The M9 promise already tracks the exact spawn-context assertion. No new work was deferred. `_dev/DECISIONS.md` is absent. For U22, a full-board draw with no four is consistent with M9's definition of tilt draws as double-four draws. For U23, player names meet the M8 summary contract.

The supplied pytest and Node command exited 0 with 500 Python tests passed, 3 deselected, and all five Node test files passed. The separate replay reproduction exposed R49.

VERDICT: CHANGES
