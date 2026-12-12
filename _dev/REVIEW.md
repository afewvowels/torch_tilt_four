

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

## Claude — 2026-12-12 — after M9

I read `tiltaz/experiment.py` line by line against SPEC M9, plus `tests/test_experiment.py` and the grader. There is still no `_dev/DECISIONS.md`, and no promise was due by M9 (the three `M9 (tests)` lines are ticked and exercised by the grader).
- **What's right:** `sweep` puts interval 0 first and gives each player its own `RolloutEvaluator(0)`. It uses `make_openings(size, openings, seed)` and the match seed. The row has exactly the ten keys, the rates are fractions of all games, and the tilt split comes from `decided_by_tilt`/`tilt_trigger` (so U22's rule carries through). `aware_vs_blind` scores the aware player by the seat `run_match` gives it (even `g` = P1) and counts a draw as half. In `play_cli`, the internal game stays CW. For `ccw`, the board is displayed through `mirror_board` and the input goes through `mirror_action`. `TILT!` is keyed on `last_tilt is not None` after `play()`, so a drop win on a tilt ply prints no tilt, and a tilting full-board draw does print it. The drop board is computed with `drop()` before `play()`. `select_action(..., 0.0, None)` is safe, because temperature 0 never touches `rng`. The CLI forwards `--jobs` to both subcommands and writes through `runio.atomic_write_json`. The `if __name__ == "__main__"` guard keeps the spawn pool safe under `python -m`.
- **Scope:** nothing beyond M9.

**UNSURE items:**
- **U24:** both are fine. (1) Returning `None` on quit is right, because there is no outcome. M10 only reads the printed result. (2) Collapsing duplicate intervals is fine. M10's command lists distinct intervals, and duplicate rows would only double the run time.

**Codex items** (all three are test items, so per the rules none of them blocks the implementer, and Codex's CHANGES doesn't carry over):
- **R53:** I agree it's a real test gap. The code is right, though: `_cmd_sweep`/`_cmd_blind` pass `jobs=args.jobs` and both functions pass `jobs=jobs` to `run_match`. I added an `M11 (tests)` promise. M10 is `tests: none`, so an `M10 (tests)` line would have no owner.
- **R54:** I agree, and it goes in the same promise. `_write_out` calls `runio.atomic_write_json` through the module, so a spy on `tiltaz.runio.atomic_write_json` works.
- **R55:** I agree, and it goes in the same promise. The code is right: `human_seat` drives the loop, so with `--human 2` the AI (P1) moves first, and its piece is on the board printed before the first prompt.

**New items** (all optional; none blocks):
- **R56** (nit, optional) — `tiltaz/experiment.py::play_cli`: when the game ends on a move without a tilt (the usual AI win, or the human's own winning drop), the final board is never printed. The human only sees `AI played column N.` and `Result: ...`. For M10's "do tilts feel predictable" notes, print the displayed board once before the result line.
- **R57** (nit, optional) — `tiltaz/experiment.py::main`: wrapping the whole command in `except ValueError: parser.error(...)` also turns a `ValueError` raised deep inside a long sweep into a one-line usage error with no traceback. Validate arguments up front (size, intervals, openings vs `size**2`) and let anything raised later propagate.
- **R58** (nit, optional) — `tiltaz/experiment.py::play_cli`: Ctrl-D at the prompt (`EOFError`) ends with a traceback. Treat it like `q`.
- **R59** (nit, optional) — `_cmd_sweep`/`_cmd_blind`: M10's 7×7 runs at 200 sims will take a long time with no output until the end. A one-line `stderr` progress note per interval would help. The JSON and table must stay unchanged.

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 522 passed, 3 deselected. Node gave 38 passed, 0 failed.

VERDICT: APPROVED
