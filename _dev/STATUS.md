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
- U22 (M8): RESOLVED — the reviewer confirmed my reading: a tilt never adds a piece, so on a full-board draw it is the drop that fills the board; `decided_by_tilt = last_tilt is not None and fours(board)` stands (M9's split of tilt-decided games depends on it).


