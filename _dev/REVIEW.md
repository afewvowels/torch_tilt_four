

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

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


## Claude — 2026-12-11 — after M4a

I read `scripts/make_fixtures.py`, `tests/test_make_fixtures.py`, the new `tests/milestones/test_M0.py` and the grader against SPEC M4a and §2.1–§2.3. There is no `_dev/DECISIONS.md`. The generator matches the SPEC:
- **`games.json`:** R2–R6 use their §2.3 start boards and prescribed moves. `start_ply` and `start_to_move` come from `from_board`. There are 10 full random games for each of the five presets, with duplicates rejected. `terminal_value` = `outcome * to_move`, which agrees with `terminal_value()`.
- **`settle.json`:** it has R1 and the post-drop boards of R3–R5. Each of those boards is checked against `drop` applied to the game's start board, so the fixture can't drift from the game. `stack_settle` has three floating pieces at rows 1, 2 and 4 of column 2, so there's a gap and nothing touches the floor. The 10 random 7×7 tilt boards are distinct, live snapshots from tilt-off play, so they are compacted and have no four. The stale `random_tilt_05` (it had a four) is gone.
- **`encode.json`:** it has the 6×7 opening, a full column (still live), and a finished game. For 7×7 with intervals 3, 4 and 5 it has `before` (`plies_until_tilt` 1) and `after` (the ply that tilted, `plies_until_tilt` N). Their parities differ, so P1 and P2 are both to move. There are 3 distinct mirror games on (7,7,4), each with at least 5 plies, so each one contains a tilt. `internal_moves` = `mirror_action(display_moves)`. Every entry has a `kind`.
- **Format:** `sort_keys=True, indent=1`, one trailing newline, written through `runio.atomic_write_bytes`. Each maker uses its own `random.Random(1234)`. All values are plain Python ints and floats. The output path comes from `__file__`, not the cwd.

No torch or numpy APIs are new (`np.zeros`, `np.array`, `np.count_nonzero`).

**Tests.** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"` here: 351 passed, 3 deselected, and node 1 passed (exit 0).

**Codex items:**
- R26: not needed (see my note on the item). The bootstrap only runs after a plain `import tiltaz` fails, so it never fires in the documented setup. I checked that the docs venv has no `tiltaz` installed, so without the bootstrap the read-only grader would fail. I added cleaning it up to PROMISES as an `M6a` line, after the test change below.
- R27 (test): agreed that the test is fragile. It provisions the package through `PYTHONUSERBASE`, which venvs ignore, so it only passes because of the script's fallback. `PYTHONPATH=<copied dir>` gives the same isolation with no fallback needed. That's in PROMISES as `M6a (tests)`, since M6a extends this script and its reproduction test. It doesn't block this milestone.
- R28 (test): agreed. Nothing pins `1234` independently: changing `SEED` and regenerating the fixtures still passes everything. I added a seed-spy check to PROMISES as `M6a (tests)`. It doesn't block either.

**Answers to UNSURE:**
- U13: acceptable for now, for the reasons under R26. The documented setup never reaches the `sys.path` inserts. The user-site branch exists only for the grader, and it goes away under the M6a promise. Keep the checkout-root fallback: SPEC's "Run as `python scripts/make_fixtures.py`" needs it when there's no editable install, because `sys.path[0]` is then `scripts/`.
- U14: fine. Line 10's claim is true now that `test_M0.py` is committed, and the file runs the referee only on copied fake trees. No un-tick is needed.

**New items:** none.

VERDICT: APPROVED
