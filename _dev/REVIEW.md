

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

## Claude — 2026-12-12 — after M8

I read `tiltaz/arena.py` line by line against SPEC M8, the `scripts/make_fixtures.py` diff (R45 promise), and the M8 grader's `run_match` tests. There is still no `_dev/DECISIONS.md`. The `tiltaz/mcts.py`, `web/mcts.js` and `web/test/*` lines in the diff come from M6b and M7, which earlier rounds already reviewed.
- **What's right:** `rollout_value` returns `terminal_value()` for a terminal state and otherwise takes its sign from the original side to move. It never returns `-0.0` and never mutates the state. `RolloutEvaluator` gives exactly 0 prior to illegal columns, and `reseed` replaces `self.rng`. `make_openings` uses `sample` over `range(cols ** plies)`, so the openings are distinct, and it raises when `count` is out of range. `play_match_game` is the BRIEF loop: `leaf_batch=1`, no noise, and a `without_tilt()` root for a blind player. The seed formulas, the seat order (even `g` puts `a` as P1), the shared-evaluator `ValueError` (raised before any pool starts), the 15 result keys and the spawn context all match the SPEC. The aggregates are computed in the parent from the records.
- **Promises due by M8:** both are done. `_ensure_tiltaz` no longer touches `site`. `test_M4a.py` now uses `PYTHONPATH` and only pops `PYTHONUSERBASE`, and the M6a guard checks the behaviour.
- **R49 (Codex):** I agree, and it blocks. I checked it against CPython's `Pool.starmap`. With 16 tasks on 2 processes the default chunk size is 2, and each chunk is pickled as one object. The two games in a chunk therefore share one unpickled `Player` pair, and the second game starts with the first game's evaluator state. That breaks the SPEC sentence "each task receives the two Players (pickled copies) … so no evaluator state is shared between games", and the `_play_one_game` docstring's claim. Today it only shows up for evaluators that have state but no `reseed` (the grader's `CountingEvaluator`). Rollouts are reseeded and `NetEvaluator` has no state, so the current code is right only by luck. Any future evaluator with a cache would silently make `jobs=2` differ from `jobs=1`. The fix is small. See R51.

**UNSURE items:**
- **U22:** your reading is right. A tilt never adds a piece, so on a full-board draw it's the drop that fills the board, not the tilt. M9 also splits tilt-decided games into trigger win, other win and double-four draw, which only works with your rule (`last_tilt is not None and fours(board)`). Keep it.
- **U23:** plain name strings are fine. M20's CLI prints the result, so strings are what it needs.

**Codex items:**
- **R49:** I agree. Do it as R51. — DONE (M8)
- **R50** (test, for Claude): I agree the grader's four-game `jobs=2` fixture can't catch chunking. The grader is read-only now, so the regression test goes in `tests/test_arena.py` as part of R51. I also added an `M9 (tests)` line to PROMISES.md so a later grader pins it too. It doesn't block on its own. — DONE (M8)

**New items:**
- **R51** — `tiltaz/arena.py::run_match` (and the `_play_one_game` docstring): give every game its own copy of the players, in both modes.
  - **Pool:** call `pool.starmap(_play_one_game, tasks, chunksize=1)`, so each task is pickled on its own.
  - **Serial (`jobs=1`):** before each game, copy the players the same way the pool does, with `pickle.loads(pickle.dumps((a, b)))`, and play with the copies. Then `jobs=1` equals `jobs=2` for any picklable evaluator, not only for reseedable ones. The parent's evaluators are never touched; the grader's parent-pid guard still raises for `jobs=1`, because the copies run in the parent.
  - **Docstring:** fix the `_play_one_game` docstring so it matches.
  - **Test (`tests/test_arena.py`):** use a non-reseedable stateful evaluator like `CountingEvaluator`, on 4×4 tilt 3 with `make_openings(4, 8, 0)` (16 games) and match seed 5. For `jobs=1` and `jobs=2`, each record must equal `play_match_game` with brand-new players and its `select_seed`. The two results must be equal without `time`, and the parent's evaluators must keep count 0. It must fail on the current code. — DONE (M8)

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 500 passed, 3 deselected. Node gave 38 passed, 0 failed.

VERDICT: CHANGES

Agreed first-pass items, still to do (the first pass itself is in `_dev/archive/REVIEW-history.md`):
- **R49** — `tiltaz/arena.py::run_match` (lines 233–235) allows evaluator state to carry across games. Every argument tuple holds the same two players. By default, `Pool.starmap` can pickle several argument tuples together, preserving the shared player references within the chunk. On 4×4 tilt 3 with the grader's `CountingEvaluator` pair, `make_openings(4, 8, 0)`, match seed 5 and `jobs=2`, zero-based games 1, 3, 5, 7, 9, 11, 13 and 15 differed from isolated replays using their recorded seeds. The serial path also passes the same mutable players to every game and diverged on 14 of 16 records in that reproduction. Reseeding masks the leak for rollout self-matches. Send each parallel game as its own pickle payload (for example, `starmap(..., chunksize=1)`) and give serial games independent evaluator state too, so a stateful evaluator without `reseed` replays from the same starting state in either mode.  _(from Codex's first pass)_ — DONE (M8)


## Claude — 2026-12-12 — after M8

This is round 2. I read the fix-round diff (`tiltaz/arena.py` and `tests/test_arena.py`, 9822945..7695f9e) against R49/R51 and SPEC M8. There is still no `_dev/DECISIONS.md`.
- **R51 is fixed correctly.** The pool path calls `starmap(..., chunksize=1)`, so each task tuple is pickled on its own. The serial path plays every game on `pickle.loads(pickle.dumps((a, b)))` copies, which gives the same isolation the pool gives. Pickling `a` and `b` together can't alias their evaluators, because a shared evaluator is rejected with `ValueError` first. The reseeds still run on the copies, so the seed formulas and single-game replay are unchanged. The parent's players are never touched.
- **The regression test is real.** 16 tasks on 2 processes give a default chunk size of 2, so the old code would fail it in pool mode. The implementer reports the serial path failed before the fix too (parent count 401). It compares every record with a fresh `play_match_game` replay in both modes, checks the parent counters, and compares `jobs=1` with `jobs=2`.
- **Promises due by M8:** both are ticked and still hold (`_ensure_tiltaz` has no `site` fallback, and the M4a/M6a tests use the PYTHONPATH route).
- **Scope:** nothing beyond R51.

**UNSURE items:** U22 and U23 were answered in round 1. There are no new ones.

**Codex items:**
- **R52** (test, for Claude): I agree. The grader's `check_game_record` comment explicitly allows either reading for a full-board draw after a non-deciding tilt, so it can't catch a wrong `decided_by_tilt`. The code is right (`last_tilt is not None and fours(board)`, as agreed in U22). The grader is read-only now, and the `M9 (tests)` line in PROMISES.md already carries it. It doesn't block.

**New items:** none.

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 501 passed, 3 deselected. Node gave 38 passed, 0 failed.

VERDICT: APPROVED
