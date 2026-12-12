# STATUS.md (implementer notes)

## Milestones
| Milestone | State | Notes |
|---|---|---|
| M0: skeleton, config, storage helpers, referee | Passed | 87 Python tests and 1 Node test passed in the project checkout. The direct referee invocation passed. |
| M1: Rules | Done (attempt 1) | `tiltaz/game.py` written; grader `tests/milestones/test_M1.py` passes 82/82 unmodified; full command: 224 Python + 1 Node test passed. |
| M3: Exact solver for tiny boards | Done (attempt 1) | `tiltaz/solver.py` written; grader `tests/milestones/test_M3.py` passes unmodified (12 fast + 3 slow); own unit tests `tests/test_solver.py`; full command: 248 Python + 1 Node test passed; `./scripts/referee.sh M3` -> RESULT: PASS. Slow-test values/timings recorded below. |
| M4a: Rules fixtures (games, settle, encode) | Done (attempt 1) | Generator finished from the interrupted run's stub; stale `settle.json` regenerated; grader `tests/milestones/test_M4a.py` passes unmodified; full command: 351 Python + 1 Node test passed; `./scripts/referee.sh M0` and `M4a` -> RESULT: PASS; the overdue M0 test promise is delivered (`tests/milestones/test_M0.py`, committed). |
| M5a: Pons wrapper and position sampler | Fix round 1 done (R16, R21, R22, R23), NOT RUN here | `tiltaz/c4solver.py`, `scripts/make_c4_heldout.py`, own tests `tests/test_c4solver.py`. Attempt 1: orchestrator's run passed (279 Python passed, 3 deselected; Node 1 passed). Fix round: the permission layer again blocked `pytest` and `node`, so the new code and 4 new tests were checked by hand. The orchestrator's re-run is the real result. |
| M6a: Python serial MCTS and the search fixture | Done (attempt 1) | `tiltaz/mcts.py` (Hex M5 serial rules, Tilt evaluators); `make_search()` + committed `tests/fixtures/search.json` (16 cases); grader `tests/milestones/test_M6a.py` passes unmodified; own tests `tests/test_mcts.py` (11); full command: 406 Python passed, 3 deselected; 20 Node passed. |
| M4b: JS rules port | Done (attempt 1) | `web/tilt.js` written per §2.6; grader `web/test/M4b.test.js` passes unmodified (3 tests); own unit tests `web/test/tilt.test.js` (16 tests); full command: 351 Python + 20 Node tests passed; `./scripts/referee.sh M4b` -> RESULT: PASS (docs venv on PATH). |
| M6b: Batched leaf evaluation with virtual loss | Fix round 1 done (R42, R46, R47) | Virtual loss now lives in a separate `_Node.VL` array (R42). New regression tests are in `tests/test_mcts.py`. Full command: 461 Python passed, 3 deselected; 38 Node passed. |
| M7: JS MCTS | Done (attempt 1) | `web/mcts.js` written per §2.6, mirroring `tiltaz/mcts.py` (serial rules, column actions, no noise); grader `web/test/M7.test.js` passes unmodified (8 tests); own unit tests `web/test/mcts.test.js` (8 tests); full command: 406 Python passed, 3 deselected; 36 Node passed; `./scripts/referee.sh M7` -> RESULT: PASS. Also closed the two optional M6a review nits R35/R36. |
| M8: Rollouts, openings and matches | Fix round 1 done (R49/R50/R51) | `tiltaz/arena.py` written per BRIEF M8 in attempt 1 (grader passed unmodified, 28 tests). Fix round: every game now gets its own pickled copy of the players in both modes — pool `starmap(..., chunksize=1)`, serial path copies with `pickle.loads(pickle.dumps((a, b)))` before each game; `_play_one_game`/`run_match` docstrings updated; R51 regression test added to `tests/test_arena.py` (failed on the old code, passes now). Full command: 501 Python passed, 3 deselected; 38 Node passed; `./scripts/referee.sh M8` -> RESULT: PASS. Diagnostic a_score = 0.781 (printed, never asserted). |
| M9: Interval experiment tool | Done (attempt 1) | `tiltaz/experiment.py` written per BRIEF M9; grader `tests/milestones/test_M9.py` passes unmodified (8 tests, incl. the three M8 regression checks); own unit tests `tests/test_experiment.py` (13); full command: 522 Python passed, 3 deselected; 38 Node passed; `./scripts/referee.sh M9` -> RESULT: PASS. |

## Changes per milestone

### M9: Interval experiment tool (attempt 1, 2026-12-12)

- **`tiltaz/experiment.py` (new):** the M9 part of §2.2 —
  - `sweep(size, intervals, sims, openings, seed, jobs=1)`: interval 0 first
    (the reference), then the given intervals with duplicates collapsed. Each
    interval runs `run_match` of two players, each with its own
    `RolloutEvaluator(0)` (`Player("aware_a", ...)` / `Player("aware_b", ...)`),
    on `(size, size, interval)` with `make_openings(size, openings, seed)` and
    the match seed, so the rows are exactly reproducible from the seeds. Row
    keys are exactly the ten BRIEF keys; the rates are fractions of all games;
    the last three split the tilt-decided games (won by the trigger, won by
    the other player, double-four draws) from the arena's `decided_by_tilt` /
    `tilt_trigger` records — so a full-board draw after a non-deciding tilt
    stays out of the split (U22/R52).
  - `aware_vs_blind(size, interval, sims, openings, seed, jobs=1)`: the aware
    player is `a` (P1 on even games) against a blind `b` at the same sims;
    aware points per game (1.0 / 0.5 draw / 0.0) over all games and over each
    seat; returns the five BRIEF keys (`games` = 2 x openings).
  - `play_cli(size, interval, direction="cw", sims=400, human=1, seed=0,
    input_fn=input, print_fn=print)`: the internal game is always CW; `ccw`
    only changes the display (printed board = `mirror_board(state.board)`, a
    displayed column `d` (1..size) plays internal `size - d` =
    `mirror_action(size, d - 1)`). Before each human move: the displayed
    board, a header line with the displayed column numbers 1..size, and
    `Tilt in k moves` / `Tilt after this move` (`Tilt off` when tilt is off).
    Bad input (not an integer, out of range or a full column) re-prompts;
    `q`/`quit` prints `Quit.` and returns None. A ply that tilts prints
    `TILT!`, then the board right after the drop (computed with `drop()`
    before `play()`), then the settled board, displayed orientation. The AI
    is `MCTS(RolloutEvaluator(seed), leaf_batch=1)` with
    `select_action(..., 0.0, None)` (argmax). At the end it prints the result
    and returns the outcome.
  - CLI `python -m tiltaz.experiment {sweep,blind,play}` with the BRIEF's
    flags. `sweep` and `blind` print a markdown table and write the JSON
    through `runio.atomic_write_json` (parent dir created if missing);
    `--intervals` is validated (each 0 or 2..8); a `ValueError` from the
    functions becomes a clean argparse error (exit 2). Defaults: sims 200,
    openings 24, seed 0, jobs 1 for sweep/blind, `--out` defaults to
    `docs/experiment_sweep.json` / `docs/experiment_blind.json`; play: sims
    400, human 1, dir cw, seed 0.
- **Board format convention (fixed here, for M10's tests to pin):** a board
  line is exactly `size` cells from `.`, `X` (P1) and `O` (P2), separated by
  single spaces; the column-header line holds the displayed numbers 1..size.
  Recorded per the M9 test-review note; the `M10 (tests)` promise lines stay
  with M10's test-writer.
- **Own unit tests `tests/test_experiment.py` (13):** sweep keys, rate sums,
  interval-0-first and duplicate collapse, out-of-range interval raises;
  aware_vs_blind keys, `games == 2 * openings`, score ranges; play_cli
  validation (direction, human), the quit path, re-prompt on bad and
  out-of-range input, full-column re-prompt, a completed game returning the
  outcome, the ccw mirror + column mapping + displayed AI column, and the
  `TILT!` block (drop board then settled board) exactly on tilting plies;
  the blind CLI subprocess writes parseable JSON and prints the table; an
  out-of-range `--intervals` is rejected with nothing written.
- **Promises:** nothing was due by M9 (the three `M9 (tests)` lines were
  already ticked by the test-writer; the `M10 (tests)` lines belong to
  M10's test-writer). Nothing deferred.
- **API lookup:** no PyTorch/NumPy/mlagents API is used — only stdlib
  (`argparse`, `pathlib`) and the in-repo modules read in full (`arena`,
  `game`, `mcts`, `runio`).
- **Test run:** full command: 522 Python passed, 3 deselected (exit 0);
  38 Node passed, 0 failed. `./scripts/referee.sh M9` -> RESULT: PASS (exit 0).

### M8: fix round 1 — R49/R50/R51 (2026-12-12)

The reviewer's latest round (verdict CHANGES) had one blocking item, R49 = R51:
`run_match` let evaluator state carry across games. With `jobs=2`, `Pool.starmap`'s
default chunk size pickles several tasks together, so the two games in a chunk share
one unpickled pair of players; the serial path passed the same mutable players to every
game. Reseeding masked it for rollout self-matches, but any stateful evaluator without
`reseed` (the grader's `CountingEvaluator`) diverged from an isolated replay.

- **`tiltaz/arena.py::run_match`:**
  - Pool branch: `pool.starmap(_play_one_game, tasks, chunksize=1)` — every task is
    pickled on its own, so no two games share player objects.
  - Serial branch (`jobs=1` or empty task list): before each game,
    `a_copy, b_copy = pickle.loads(pickle.dumps((task[0], task[1])))` and play with the
    copies. `jobs=1` now equals `jobs=2` for any picklable evaluator; the parent's
    evaluators are never touched. The grader's parent-pid guard still raises for
    `jobs=1` (`ChildOnlyEvaluator`), because the copies run in the parent and keep their
    `parent_pid`.
  - Docstrings updated to match: module header, `_play_one_game` (every game — pool task
    or serial game — gets its own pickled copy of the players) and `run_match`.
- **`tests/test_arena.py` (R51 regression test, new):**
  `test_run_match_gives_every_game_fresh_player_copies_in_both_modes` — a local
  `CountingEvaluator` (stateful, not reseedable, prior mass on `legal[count % len]`),
  4×4 tilt 3, `make_openings(4, 8, 0)` → 16 games, match seed 5. For `jobs=1` and
  `jobs=2`: every record equals a lone `play_match_game` with brand-new players on its
  recorded `select_seed`; the two results are equal once `time` is removed; the parent's
  evaluators keep `count == 0`. **Verified failing on the pre-fix code** (serial path:
  parent count reached 401) and passing after. This also delivers R50's point (the
  grader's four-game fixture cannot catch chunking).
- **REVIEW.md:** R49 (both places), R50 and R51 marked `— DONE (M8)`. No other open
  items in the newest review; U22/U23 were the reviewer's answers to my UNSURE notes.
- **PROMISES.md:** nothing due by M8 was left open (both M8 lines were already ticked);
  nothing deferred. The two `M9 (tests)` lines belong to the M9 test-writer.
- **Test runs here:**
  `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test
  "web/test/*.test.js"`: 501 Python passed, 3 deselected (exit 0); Node 38 passed,
  0 failed. `./scripts/referee.sh M8` -> RESULT: PASS (exit 0).

### M8: Rollouts, openings and matches (attempt 1, 2026-12-12)

- **`tiltaz/arena.py` (new):** the M8 part of the §2.2 module —
  - `rollout_value(state, rng)`: terminal -> `float(terminal_value())`; otherwise
    plays `rng.choice` over the legal columns to the end and returns +1.0 / 0.0 /
    -1.0 from `state`'s side to move (the terminal `terminal_value()` is from the
    *other* side's view, so the sign is taken from the original side to move, and
    a draw returns `0.0`, never `-0.0`). `state` is never modified.
  - `RolloutEvaluator(seed)`: uniform priors over the legal columns (exactly 0
    elsewhere), values are `rollout_value` calls against `self.rng` in batch
    order; `reseed(seed)` replaces `self.rng = random.Random(seed)`.
  - `Player(name, evaluator, sims, temperature=0.0, blind=False)`: plain
    picklable attributes; a blind player searches `state.without_tilt()` at
    every root.
  - `make_openings(cols, count, seed, plies=2)`: `random.Random(seed).sample`
    over `range(cols ** plies)`, decoded base-cols; `ValueError` for
    `count < 1` or `count > cols ** plies`; with `count == cols ** plies` every
    list appears exactly once (in random order).
  - `play_match_game(p1, p2, rules, opening, rng)`: the opening, then
    `MCTS(player.evaluator, leaf_batch=1).search(root, sims)` (no noise; root =
    `without_tilt()` for a blind player) plus `select_action(visits,
    player.temperature, rng)` with the numpy Generator. Record keys are exactly
    the five BRIEF keys. `decided_by_tilt` = `state.last_tilt is not None and
    fours(state.board)` (see U22); `tilt_trigger` = the last mover, else 0.
  - `run_match(a, b, rules, openings, seed, jobs=1)`: `ValueError` when
    `a.evaluator is b.evaluator` (checked before any pool starts). Each task is
    `(a, b, rules, opening, select_seed, a_eval_seed, b_eval_seed, a_seat)`;
    `select_seed = seed * 1_000_003 + g`, the evaluator seeds are
    `select_seed` (a) and `select_seed + 500_000` (b); game g seats `a` as P1
    for even g. jobs=1 plays serially in the parent; jobs>1 uses
    `multiprocessing.get_context("spawn").Pool(...).starmap(_play_one_game,
    tasks)` so every task carries its own pickled copies of the players (no
    evaluator state is shared with the parent or between games). The
    reseed-before-every-game runs in `_play_one_game` and only for evaluators
    that have a `reseed` method. The aggregates (`a_wins` ... `a_as_p2_score`,
    `decided_by_tilt`) are computed in the parent from the records, so jobs=1
    and jobs=2 give equal dicts once `time` is removed. The result holds
    exactly the 15 BRIEF keys; `"a"`/`"b"` are the player names (see U23).
- **Promise due by M8 delivered (R45 / M6b):** `scripts/make_fixtures.py::_ensure_tiltaz`
  no longer appends `site.getusersitepackages()` to `sys.path` — the plain
  import and the checkout-root fallback stay, `import site` is gone, and the
  docstrings were updated. The behavioural test
  `test_M6a.py::test_promise_make_fixtures_adds_no_user_site_path` failed
  before this change (the sentinel user-site path was added) and passes now;
  the M4a/M6a reproduction tests still pass through their PYTHONPATH routes.
  Ticked `- [x] M8:` in PROMISES.md (the `M8 (tests)` line above it was already
  ticked by the test-writer).
- **New unit tests `tests/test_arena.py` (10):** player defaults and
  attributes; rollout is a float, seeded and never mutates the state; the
  evaluator's value stream follows its rng and restarts on `reseed`; openings
  are distinct int lists of the right length; `play_match_game` records carry
  exactly the five keys; `_play_one_game` and `Player` survive a pickle round
  trip (the spawn contract); a shared evaluator raises `ValueError` even with
  `jobs=2` (before any pool); `run_match` reports exactly the 15 keys, names,
  a non-negative `time` and counting fields that add up; empty openings give an
  empty but valid match.
- **Diagnostic (printed, never asserted):** exact-evaluator player (8 sims) vs
  `RolloutEvaluator` player (8 sims), 4×4 tilt 3, 8 openings × both seats:
  `a_score = 0.781` (12.5 of 16 points).
- **Test run:** `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q &&
  node --test "web/test/*.test.js"`: 500 Python passed, 3 deselected; 38 Node
  passed, 0 failed (exit 0). `./scripts/referee.sh M8` -> RESULT: PASS.

## New names (not in SPEC §2)
- `runio.TMP_PREFIX = ".tmp_"` (internal constant, as in Hex).
- The referee's `RESULT: FAIL (missing root)` reason (a guard only, as in Hex). A malformed milestone argument (e.g. `m10`, `M10 M16`) gives `RESULT: FAIL (missing test)`.
- `config._MIN_SIZE/_MAX_SIZE/_MIN_INTERVAL/_MAX_INTERVAL` (private). `tiltaz.game` doesn't exist until M1; M1 may import them from `game` instead.
- `solver._CACHE` (the memo dict), `solver._check_cells`, `solver._child_value` (all private). The SPEC does not fix the cache's name; the grader measures its observable effect via `clear_cache()` instead.
- `tiltaz.mcts._Node` (private tree node; its `VL` virtual-loss array was added in the M6b fix round, the same name as Hex's); `scripts/make_fixtures.SEARCH_CASES` (the search.json case list).
- `web/tilt.js`: `MIN_SIZE`, `MAX_SIZE`, `N_PLANES` (module-private constants; §2.6 fixes only `MAX_INTERVAL` as exported). The internal `drop` helper is private too (see U15).
- `web/mcts.js`: `_Node` (private tree node, as in `tiltaz.mcts` and Hex's port) and the private helpers `rootVisits` / `rootQ` (same names as Hex's `web/mcts.js`). §2.6 fixes only the four exports.
- `tiltaz.arena._play_one_game` (private module-level worker task; the spawn pool needs it importable by name, and it is the one game-play entry point the serial path also uses).
- `tiltaz.experiment` (all module-private except `main`): `_GLYPHS`, `_PLAYER_NAME`, `_sweep_row`, `_intervals_arg`, `_markdown_table`, `_SWEEP_HEADERS`, `_BLIND_HEADERS`, `_write_out`, `_cmd_sweep`, `_cmd_blind`, `_cmd_play`, and `main` (the CLI entry point `python -m tiltaz.experiment` runs; §2.2 fixes the three public functions and the CLI, not the entry-point name).

## Test run
**I couldn't run any test.** The permission layer blocked every command that runs code (`pytest`, `node --test`, `python3`, even `chmod +x scripts/referee.sh`) as "requires approval", and nobody was there to approve. A subagent hit the same block. Instead I read every test against the code by hand (assertion messages, key order, the TOML float formatting, the fake-tree interpreter rule). The orchestrator's re-run is the real result.

M1 (attempt 1): this session COULD run code. The full command passed here: 224 Python tests (`-m pytest -q`, exit 0) and 1 Node test (`node --test web/test/*.test.js`). `./scripts/referee.sh M1` prints `RESULT: PASS` with the docs venv on PATH (see the M1 changes above for the bare-`python3` fallback gap).

M7 (attempt 1): the full command passed here: 406 Python passed, 3 deselected (exit 0) and 36 Node tests passed (`web/test/*.test.js` = smoke + M4b + tilt + M7 + mcts). `./scripts/referee.sh M7` -> RESULT: PASS.

M8 (attempt 1): the full command passed here: 500 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M8` -> RESULT: PASS.

M8 (fix round 1): the full command passed here: 501 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M8` -> RESULT: PASS.

M9 (attempt 1): the full command passed here: 522 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M9` -> RESULT: PASS.

## UNSURE
- U24 (M9): two micro-decisions the BRIEF does not fix: (1) `play_cli` returns None when the human quits with `q` (there is no outcome yet — it prints `Quit.`); (2) `sweep` collapses duplicate intervals (0 is always first, so `[0, 3, 0, 3]` gives rows `[0, 3]`). Both are covered by my own tests; a one-line change each if M10 or a reviewer wants otherwise.
- U23 (M8): RESOLVED — the reviewer confirmed plain name strings are fine (M20's CLI prints the result). Stored values stay `a.name` / `b.name`.
- U22 (M8): RESOLVED — the reviewer confirmed my reading: a tilt never adds a piece, so on a full-board draw it is the drop that fills the board; `decided_by_tilt = last_tilt is not None and fours(board)` stands (M9's split of tilt-decided games depends on it).

