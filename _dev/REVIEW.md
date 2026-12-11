

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

## Claude — 2026-12-11 — after M3

I read `tiltaz/solver.py` line by line against SPEC M3 and §2.2. There is no `_dev/DECISIONS.md`. Everything matches:
- The public names are exactly §2.2's: `MAX_CELLS = 20`, `solve`, `move_values`, `best_actions`, `clear_cache`. The only extras are private (`_CACHE`, `_check_cells`, `_child_value`).
- `solve` follows the recurrence. A terminal state returns `int(terminal_value())` and isn't cached. A terminal child gives its own `terminal_value()`, so a tilt that hands the next player a four (`+1.0` for the new side to move) is negated correctly. The maximum is taken over `legal_actions()`, with an early stop on 1. The early stop is exact, not a bound, because the only possible values are -1, 0 and 1 and the search uses no alpha-beta windows. That means storing `best` in the memo is always correct.
- The memo key is `state.key()`, which includes the rows, cols and tilt interval. So entries from different rule sets never collide in the shared module-level dict (U6).
- `move_values` has length `cols` and puts `None` on full columns (and on every column for a finished game). `best_actions` returns the ascending columns that reach the maximum.
- The size guard runs first in all three public functions. Nothing mutates a state, because every transition goes through `TiltState.play`. Recursion depth is at most 20, so it is safe.

There is no scope creep, and no NumPy, torch or device code is involved.

**Tests.** I couldn't run the test command myself: this session's permission layer blocked both `pytest` and a one-line `python -c` ("requires approval"). The evidence is the orchestrator's run in TESTRESULTS (2026-12-11 15:14 M3-a1-junior: 248 passed, 3 deselected, node 1 passed). Codex's independent run agrees, including the 3 slow tests (empty 4×4 boards are draws with and without tilt; 4×5 solves take 0.4–2 s). I also checked the grader and `tests/test_solver.py` against the code by reading them.

**Codex items:**
- R12 (test, for Claude): this is a real problem but not a blocker for this review (see my note on the item). The test-writer still owes `tests/milestones/test_M0.py` (PROMISES lines 15–16). Those lines stay open. I didn't add a duplicate.
- R13 (test, for Claude): agreed, worth adding. The code is right today. Added to PROMISES.md as `M4a (tests)`.

**Answers to UNSURE:**
- U4: keep it. `best_actions` → `[]` and `move_values` → `[None] * cols` on a finished game are consistent with "no legal columns". M5b's held-out format also expects `null` exactly on full columns.
- U5: keep the guard first. SPEC states it unconditionally, and nothing in the project solves boards larger than 4×5.
- U6: fine. Values don't depend on what is in the cache because the key is exact, so a process-wide memo can't change a result.

**New items:**
- **R14** (nit, optional) — `tiltaz/solver.py::_CACHE` is never bounded. For the generators planned for M5b (many 4×4/4×5 positions in one process), memory grows with the number of distinct positions reached. On these board sizes that is at most a few million small entries, which is acceptable. If a later script solves many 4×5 boards in one process and memory becomes a problem, call `clear_cache()` between batches there. No change now.
- **R15** (nit, optional) — `best_actions` runs `_check_cells` once itself and again through `move_values`. This is harmless, so drop one only if the file is touched anyway.

VERDICT: APPROVED

## Claude — 2026-12-11 — after M5a

I read `tiltaz/c4solver.py`, `scripts/make_c4_heldout.py`, `tests/test_c4solver.py` and the grader against SPEC M5a, §2.2 and the held-out format. There is no `_dev/DECISIONS.md`. The wrapper matches Pons' `main.cpp` in `-a` mode:
- Each line Pons accepts is echoed, followed by `" " + score` seven times. An empty move list gives `" s1 … s7"`, which `_parse_line` handles.
- A line Pons rejects (a full column, or a move that wins) goes only to stderr, so the line-count check catches it as a `RuntimeError`.
- `loadBook("7x6.book")` is relative to the cwd, so the fresh temp dir really does hide the book.

The other checks also pass:
- `heuristic_move` checks for a win through `play` and for a block with `drop` + `fours`, so it is exact on tilt-off boards (U10).
- `candidates` uses one `Random(seed)` with no reseeding, an inclusive `randint(8, 30)`, and discards any game that is terminal.
- `collect` dedups on `board.tobytes()` before labelling. The output doesn't depend on `batch`, and it stops at exactly `count`.
- `main` writes a sorted, indent-1 document through `runio.atomic_write_bytes`.
- `moves` come out as plain Python ints, because `legal_actions` builds them from `range`, so `json.dumps` is safe.
- No torch or numpy APIs are new. `subprocess.run(..., input=, capture_output=, text=, cwd=, check=False)` matches the docs.py signature.

**Tests.** I couldn't run the test command. This session's permission layer refused `pytest` and `node` ("requires approval"), the same block the implementer hit. The evidence is the orchestrator's run (TESTRESULTS 2026-12-11 15:34 M5a-a1-claude: 279 passed, 3 deselected, node 1 passed) and Codex's independent run, which agrees.

**Codex items:**
- R16: agreed, and blocking. `subprocess.run` resolves a relative executable path against the child's `cwd`. Here that is the empty temp dir, so `--solver ../connect4/c4solver` or `./c4solver` fails with `FileNotFoundError`. M5b is a hand-typed CLI run, so that will realistically happen. Fix it in `PonsSolver.__init__`: if `os.sep` (or `os.altsep`) is in `binary`, store `os.path.abspath(binary)`. A bare name keeps its PATH lookup. Add a regression test to `tests/test_c4solver.py`: `monkeypatch.chdir` to the fake binary's parent, then call `PonsSolver("./fake")`. That test also covers R17's main point. — DONE (M5a)
- R17 (test): the important part (a relative `--solver` path) is covered by the implementer's regression test under R16. A subprocess run of the CLI is a nice extra. Added to PROMISES as `M5b (tests)`.
- R18 (test): agreed. `HEURISTIC_P = 0.0` surviving every test is a real gap, because it would silently change the held-out sample's distribution. Added to PROMISES as `M5b (tests)`.
- R19 (test): agreed, minor. Added to PROMISES as `M5b (tests)`.
- R20: disagreed (see my note on the item). `(tests)` lines never block a code review.

**Answers to UNSURE:**
- U7: fine. SPEC leaves the yield type open. States are richer, and `collect` and the grader accept both.
- U8: fine. `[]` → `[]` without starting a process is the sensible reading.
- U9: keep it. M5b's acceptance check requires `pons@<40 hex chars>`, so rejecting a short hash early is right.
- U10: fine. The sampler only ever plays 6×7 boards with tilt off.
- U11: keep it. A `None` on a legal column (or a score on a full one) would break the held-out format's "`null` exactly on full columns", so failing loudly is correct.

**New items:**
- **R21** (nit, optional) — `tiltaz/c4solver.py::PonsSolver._run`: a missing or non-executable binary raises a bare `FileNotFoundError` or `PermissionError`, not a `RuntimeError` naming the binary. SPEC doesn't list this case. If you touch the code for R16 anyway, wrap the `OSError` in a `RuntimeError(f"could not start Pons solver {binary!r}: …")`. — DONE (M5a)
- **R22** (nit, optional) — `scripts/make_c4_heldout.py::main` gives no progress output. M5b has a 12-hour stop rule, and without a book every `-a` line runs 7 solves, so early-ply positions are slow. One stderr line per batch (kept/labelled/elapsed) would let Keith judge the cap. Don't print anything to stdout. — DONE (M5a)
- **R23** (nit, optional) — the M5a row in `_dev/STATUS.md` still says "NOT RUN here". Update it with the orchestrator's result (279 passed, node 1). — DONE (M5a)

VERDICT: CHANGES

Agreed first-pass items, still to do (the first pass itself is in `_dev/archive/REVIEW-history.md`):
- **R16** — `tiltaz/c4solver.py::PonsSolver.__init__` and `_run` pass a relative executable path through unchanged when the child switches to the empty working directory. With the same executable fake, `scripts/make_c4_heldout.py --solver` succeeded with an absolute path and raised `FileNotFoundError` with the equivalent `./…/fake-pons` path. Resolve caller-relative executable paths before changing the child's working directory and preserve PATH lookup for bare command names if supported.  _(from Codex's first pass)_ — DONE (M5a)


## Claude — 2026-12-11 — after M5a

Round 2. I read the fix commit (`0875ecf`) against R16, R21, R22 and R23, and I re-read `tiltaz/c4solver.py` and `scripts/make_c4_heldout.py` in full.
- R16: `PonsSolver.__init__` runs `os.fspath`, then `os.path.abspath` when the path contains `os.sep`/`os.altsep`. A bare name keeps its PATH lookup. It resolves against the caller's cwd when the solver is built, before the child switches to the temp dir. That's correct, and `test_relative_binary_path_survives_the_temp_cwd` and `test_bare_name_keeps_path_lookup` cover it.
- R21: `_run` wraps `OSError` in a `RuntimeError` naming the binary, chained `from exc`. Correct.
- R22: `solve_with_progress` writes one stderr line per batch, nothing goes to stdout, and `collect` is unchanged. Its keep count uses the same rule as `collect` (`len({legal scores}) > 1`). It can only overcount past the target in the last batch, and the `min(kept, count)` handles that.
- R23: the STATUS row is updated.

The fix brings no new bugs, scope creep or API calls (`os.path.abspath` and `time.monotonic` are stdlib).

**Tests.** The permission layer refused `pytest` again here ("requires approval"). The evidence is the orchestrator's run of this exact code: TESTRESULTS 2026-12-11 15:39 M5a-a2-claude-fix, 283 passed, 3 deselected, node 1 passed. Codex's independent first pass agrees.

**Answer to U12:** fine as it is. The progress line is advisory only, and the document comes solely from `collect`. If the keep rule ever changes, the counter just reads wrong.

**Codex items:**
- R24 (test): not blocking. By the PROMISES rules and the BRIEF, `(tests)` lines are the test-writer's job and "never block a code review". The finding itself is right: `tests/milestones/test_M0.py` still isn't in the checkout. The grader's `test_promise_m0_…` test uses its own fake M0 module, so it doesn't prove that `scripts/referee.sh M0` passes in the real tree. Both open lines (from R6 / M0 and from the M1 test review) stay unticked. They're overdue, so the orchestrator keeps carrying them into each BRIEF. The test-writer of the next milestone with a `tests:` owner must commit `test_M0.py` and run `scripts/referee.sh M0`.
- R25 (test, nit): agreed. It's already in PROMISES as `M5b (tests)`.

No new items.

VERDICT: APPROVED
