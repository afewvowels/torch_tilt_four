# STATUS.md (implementer notes)

## Milestones
| Milestone | State | Notes |
|---|---|---|
| M0: skeleton, config, storage helpers, referee | Passed | 87 Python tests and 1 Node test passed in the project checkout. The direct referee invocation passed. |
| M1: Rules | Done (attempt 1) | `tiltaz/game.py` written; grader `tests/milestones/test_M1.py` passes 82/82 unmodified; full command: 224 Python + 1 Node test passed. |
| M3: Exact solver for tiny boards | Done (attempt 1) | `tiltaz/solver.py` written; grader `tests/milestones/test_M3.py` passes unmodified (12 fast + 3 slow); own unit tests `tests/test_solver.py`; full command: 248 Python + 1 Node test passed; `./scripts/referee.sh M3` -> RESULT: PASS. Slow-test values/timings recorded below. |
| M5a: Pons wrapper and position sampler | Fix round 1 done (R16, R21, R22, R23), NOT RUN here | `tiltaz/c4solver.py`, `scripts/make_c4_heldout.py`, own tests `tests/test_c4solver.py`. Attempt 1: orchestrator's run passed (279 Python passed, 3 deselected; Node 1 passed). Fix round: the permission layer again blocked `pytest` and `node`, so the new code and 4 new tests were checked by hand. The orchestrator's re-run is the real result. |

## Changes per milestone

### M5a: review fix round 1 (2026-12-11)

- **R16** `tiltaz/c4solver.py::PonsSolver.__init__`: `binary = os.fspath(binary)`. If it contains `os.sep` (or `os.altsep`), it is stored as `os.path.abspath(binary)`, resolved against the caller's cwd when the solver is built. A bare name (e.g. `"c4solver"`) is kept as is, so `subprocess` still looks it up on PATH.
- **R21** `PonsSolver._run`: an `OSError` from `subprocess.run` (missing or non-executable binary) is re-raised as `RuntimeError("could not start Pons solver '<binary>': …")`, chained with `from exc`.
- **R22** `scripts/make_c4_heldout.py::main`: wraps `solver.analyze_many` in a local `solve_with_progress`. After each batch it prints one stderr line, `make_c4_heldout: labelled N, kept K/count, X.X s elapsed`. `K` uses collect's keep rule (legal scores not all equal), capped at the target. It prints one final stderr line before writing. Nothing goes to stdout. `collect`'s signature and behaviour are unchanged.
- **R23**: the M5a row above now records attempt 1's orchestrator result.
- New tests in `tests/test_c4solver.py`:
  - `test_relative_binary_path_survives_the_temp_cwd`: `./pons` after `monkeypatch.chdir`, plus `<dir>/pons` from the parent dir.
  - `test_bare_name_keeps_path_lookup`: PATH is prepended with the fake's dir; `binary` stays `"pons"`.
  - `test_missing_binary_is_a_runtime_error`.
  - `test_main_with_relative_solver_reports_progress_on_stderr`: runs `main` with `--solver ./pons`, checks the output document, empty stdout, and the progress lines.
- API lookups (docs.py): `os.path.abspath`, `time.monotonic`. Both are stdlib.
- **Test run: none.** `pytest` and `node` were refused with "requires approval" (the same block as attempt 1). Hand trace:
  - The grader's `main` test passes `str(binary)`, which is absolute, so `abspath` leaves it unchanged. Its document check reads only the output file, not stderr.
  - Fake ECHO for `[[0]]` prints `"1 1 0 -1 -2 -3 -4 -5"`. In the main test, every ECHO label has distinct legal scores, so the first batch line reads `labelled 2, kept 2/4`.

### M5a: Pons wrapper and position sampler (attempt 1, 2026-12-11)

- New `tiltaz/c4solver.py`: `INVALID = -1000`, `PonsSolver(binary, cwd=None)`, `analyze_many(move_lists)`. Each call validates the columns (`ValueError` for anything that isn't an int in 0..6, bool excluded) and encodes them as digits `c+1`. It runs **one** `subprocess.run([binary, "-a"], input=..., text=True, capture_output=True)` with the cwd set to a fresh `tempfile.TemporaryDirectory` per call (or the given `cwd`), so no `7x6.book` is visible. Then it checks, in this order: the exit code, the number of output lines, and per line the token count (echo + 7, or 7 alone for an empty move list, since Pons then prints `" s1 ... s7"`), the echo, and the integer parse. Every failure is a `RuntimeError` naming the cause. `INVALID` becomes `None`. Private helpers: `_encode`, `_parse_line`, `_COLS`.
- New `scripts/make_c4_heldout.py` (no `__init__.py`; `scripts` is imported as a namespace package through pytest's `pythonpath = ["."]`):
  - `heuristic_move(state, rng)`: the lowest column where `state.play(c).outcome == mover`. Otherwise, the lowest column where `drop(board, c, -mover)` gives the opponent a four. Otherwise `rng.choice(legal)`.
  - `candidates(seed)`: one `random.Random(seed)`. For each candidate: `target = randint(8, 30)`, then each move is `heuristic_move` if `rng.random() < 0.8`, else `rng.choice(legal)`. A game that is terminal at the end (including one that ends exactly on the target ply) is discarded. It **yields `TiltState`** objects (6×7, tilt 0).
  - `collect(solve_fn, count, seed, batch=50)`: fills each batch with candidates whose `board.tobytes()` hasn't been seen (deduplicated before labelling). It labels the batch with one `solve_fn` call, checks each answer (7 entries, `None` exactly on full columns, else `RuntimeError`), drops positions whose legal scores are all equal, and stops at exactly `count`. It accepts either states or move lists from `candidates`. If the stream runs out first, it raises `RuntimeError`.
  - `heldout_document(positions, commit)` puts even indexes in `select` and odd ones in `gate`. `parse_args`, and `main()` writes `json.dumps(sort_keys=True, indent=1) + "\n"` through `runio.atomic_write_bytes`.
- New tests in `tests/test_c4solver.py`: an empty move list and a full column through a fake binary, no process for `[]`, an explicit `cwd`, bad column types, an extra score token, a heuristic win-before-block for P2, the candidate ply range, `collect` rejecting `None` on a legal column, real-stream determinism across batch sizes with unique boards and the split, and the CLI's `--commit` validation.
- Promises due by M5a are both `(tests)` items (the test-writer's job). The grader already covers them (`test_promise_*`). I left them unticked and deferred nothing.
- API lookups (docs.py): `subprocess.run`, `tempfile.TemporaryDirectory`, `random.Random.randint`. These are all stdlib; no torch or numpy calls are new.
- **Test run: none.** `pytest`, `node` and even `python3 -m pytest` were all refused with "requires approval". Only `docs.py` could run. I traced each grader case by hand:
  - The exit-1 message contains "exit code 1", the short output gives "printed 1 lines, expected 2", the wrong echo gives "echoed sequence mismatch", and six scores give "malformed, expected ... integer scores". A non-integer token gives "could not parse integer scores".
  - In the `collect` stream, the transposition and the duplicate `tied` are dropped before labelling, so the batches are `[[first, tied], [second, third]]`.
  - `main()` gives `select = [first, third]` and `gate = [second]`.

### M3: Exact solver for tiny boards (attempt 1, 2026-12-11)

- New `tiltaz/solver.py` with exactly the SPEC §2.2 public names: `MAX_CELLS = 20`, `solve(state) -> int`, `move_values(state) -> list`, `best_actions(state) -> list[int]`, `clear_cache()`. `solve` is negamax over `state.legal_actions()` per the BRIEF: terminal state -> `int(terminal_value())` (not cached); otherwise child value = `int(child.terminal_value())` if terminal else `solve(child)`, move value = `-child value`, return the max with an early stop on a 1. Memo is a module-level dict keyed by `state.key()`, non-terminal states only (private `_CACHE`). `ValueError` (naming the cell count) when `rows * cols > MAX_CELLS`, checked first in all three public functions. Private helpers: `_check_cells`, `_child_value`. No numpy/torch imports; everything goes through `TiltState` (`play` returns new states, so no mutation is possible).
- New unit tests `tests/test_solver.py` (my own, independent of the grader): hand-built positions (must-block with every non-blocking column at -1, a two-immediate-win tie, a two-full-columns position, R6 from the BRIEF reference cases), terminal typing (`type(value) is int`), the size guard on 5x5 / 4x6 / 6x4 / 9x9 plus a solvable 4x5 = 20-cell terminal, purity of the state across solve/move_values/best_actions, clear_cache result stability, and a seeded cross-check against a P1-perspective max/min written in the test file itself (the grader's is negamax; mine never imports it).
- The grader `tests/milestones/test_M3.py` was NOT modified; it passes unmodified. The two PROMISES items due by M3 are `(tests)` items (commit `tests/milestones/test_M0.py`; referee executable-bit check) and the BRIEF says the implementer ignores that list — left unticked in PROMISES.md. Nothing deferred, so no new PROMISES lines.
- Slow-test records (BRIEF M3 acceptance; run with `pytest -q -m slow -s tests/milestones/test_M3.py`, all 3 passed):
  - Timing: 10 random (4,5,0) positions with 6 pieces, cold solve each: values 0,0,-1,0,0,1,0,-1,0,1; elapsed 0.345, 1.272, 0.353, 1.621, 1.572, 0.893, 0.526, 0.629, 0.854, 0.469 s -- all far under the 60 s budget, all equal to the grader's memoised minimax.
  - Empty (4,4,0) tilt off: value 0 (draw), 5.186 s (grader memo_minimax agrees).
  - Empty (4,4,3) tilt on: value 0 (draw), 1.085 s (grader memo_minimax agrees).
- Test runs (this session could execute code):
  - `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"` -> **248 passed** (224 before + 24 new: 12 grader fast + 12 own), 3 slow deselected, node 1 passed, exit 0.
  - `pytest -q -m slow -s tests/milestones/test_M3.py` -> 3 passed (values/timings above).
  - `./scripts/referee.sh M3` with the docs venv on PATH -> `RESULT: PASS` (same known bare-`python3` fallback gap as M0/M1: this checkout has no `.venv`).

## New names (not in SPEC §2)
- `runio.TMP_PREFIX = ".tmp_"` (internal constant, as in Hex).
- The referee's `RESULT: FAIL (missing root)` reason (a guard only, as in Hex). A malformed milestone argument (e.g. `m10`, `M10 M16`) gives `RESULT: FAIL (missing test)`.
- `config._MIN_SIZE/_MAX_SIZE/_MIN_INTERVAL/_MAX_INTERVAL` (private). `tiltaz.game` doesn't exist until M1; M1 may import them from `game` instead.
- `solver._CACHE` (the memo dict), `solver._check_cells`, `solver._child_value` (all private). The SPEC does not fix the cache's name; the grader measures its observable effect via `clear_cache()` instead.

## Test run
**I couldn't run any test.** The permission layer blocked every command that runs code (`pytest`, `node --test`, `python3`, even `chmod +x scripts/referee.sh`) as "requires approval", and nobody was there to approve. A subagent hit the same block. Instead I read every test against the code by hand (assertion messages, key order, the TOML float formatting, the fake-tree interpreter rule). The orchestrator's re-run is the real result.

M1 (attempt 1): this session COULD run code. The full command passed here: 224 Python tests (`-m pytest -q`, exit 0) and 1 Node test (`node --test web/test/*.test.js`). `./scripts/referee.sh M1` prints `RESULT: PASS` with the docs venv on PATH (see the M1 changes above for the bare-`python3` fallback gap).

## UNSURE
- U4 (M3): `best_actions` on a finished game returns `[]` (no legal columns, so no maximum). The BRIEF does not say; the grader never calls it on a terminal state. `move_values` on a terminal state likewise returns `[None] * cols`.
- U5 (M3): the `MAX_CELLS` guard runs before the terminal check in `solve`, so a finished board larger than 20 cells also raises `ValueError` rather than returning its terminal value. The BRIEF states the guard unconditionally ("`ValueError` if `rows * cols > MAX_CELLS`"), so this is the literal reading; flagged in case the reviewer wants terminal states exempt.
- U7 (M5a): `candidates` yields `TiltState`s, not move lists. The BRIEF leaves the type open and the grader accepts both.
- U8 (M5a): `analyze_many([])` returns `[]` without starting a process. "One process per call" is read as "at most one".
- U9 (M5a): `--commit` must be 40 lowercase hex characters, because M5b's test expects `pons@<40 hex>`. A short hash is rejected by argparse.
- U10 (M5a): `heuristic_move`'s block check uses a plain `drop` + `fours` and ignores tilts. That is exact for the 6×7 tilt-off games it is used on. The win check goes through `play`, so it is exact for any rules.
- U11 (M5a): `collect` raises `RuntimeError` when `solve_fn` returns `None` on a legal column, or a number on a full one, instead of silently keeping the position. That matches the held-out format's "`null` exactly on full columns".
- U12 (M5a fix): R22's progress line counts "kept" in `main`'s wrapper by repeating `collect`'s keep rule, rather than changing `collect`'s signature to add a callback. If the two rules ever diverge, the count could drift from the real one. The output document is unaffected either way.
- U6 (M3): the memo `_CACHE` persists for the life of the process (module-level, per the BRIEF). Values are cache-invariant because `state.key()` is exact, so cross-test leakage cannot change a result; the grader's cache test and my own tests each call `clear_cache()` where the observable effect matters. No per-test isolation was added because the BRIEF specifies a module-level dict, not a fixture.


