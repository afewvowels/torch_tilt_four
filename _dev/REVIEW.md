

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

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

## Test ideas for later — M9 (from the test review, not blocking; for the test owner)
** the fairness nits from the last review still stand, and none of them blocks:
- The printed board format: each row must be exactly `size` characters from `[.XO]`. This should be recorded in STATUS.md as a fixed convention.
- `aware_vs_blind` assumes the aware player is `a`.
- `sweep` assumes the tilt rates are fractions of all games, not counts.

## Codex — 2026-12-12 — after M9 (first pass)

The implementation matches the M9 experiment flow. The sweep uses distinct evaluators and paired openings, the blind comparison assigns points to the aware player in both seats, and the interactive game checks `last_tilt` after applying the move, so a drop win scheduled for a tilt produces no tilt output. The three M9 test promises are exercised and no open promise is due. There is no `_dev/DECISIONS.md` in this checkout. For U24, returning `None` on quit and treating the sweep intervals as a set are acceptable for the documented runs.

- **R53** (test, for Claude) — `tiltaz/experiment.py::sweep`, `aware_vs_blind`, `_cmd_sweep`, and `_cmd_blind`: The M9 tests do not establish that the requested worker count reaches the arena. I forced the experiment's `run_match` calls to use `jobs=1` in memory and the grader's serial/parallel equality check still passed. Both CLI fixtures explicitly request one worker, and the spawn regression exercises the arena directly. Dropping the flag would silently serialize the M10 runs. Add a forwarding check for `--jobs 2` on both subcommands that observes the worker count at the experiment's `run_match` boundary. Keep the real serial/parallel result comparison.
- **R54** (test, for Claude) — `tiltaz/experiment.py::_write_out` and `_cmd_sweep`: The subprocess tests only read the completed JSON. A direct destination write would also pass, leaving M10's output vulnerable to a partial overwrite if a run is interrupted. Spy on `runio.atomic_write_json` through both commands and assert the output path and rows. The sweep subprocess also ignores stdout, so assert the Markdown header and interval order to catch a missing table.
- **R55** (test, for Claude) — `tiltaz/experiment.py::_cmd_play` and `play_cli`: Every gameplay fixture uses the default human seat or passes `human=1`. A CLI that ignores `--human 2`, or a game loop that always assigns the human P1, would pass. M10 explicitly requires a P2 game. Drive `main(["play", ...])` with `--human 2` and a scripted quit at the first prompt. Observe that the AI searches the empty board first and its move appears in the board shown to the P2 human before the prompt.

The requested command exited 0 with 522 pytest cases passed, 3 deselected, and all 5 Node test files passed under Node v22.6.0. The implementation is ready on the reviewed paths. R53–R55 block on acceptance coverage and go to the test owner.

VERDICT: CHANGES
