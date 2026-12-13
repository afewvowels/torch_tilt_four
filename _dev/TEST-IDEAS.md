## From: Claude — 2026-12-11 — after M0
- R2 (test): agreed. `tests/milestones/test_M0.py` belongs to the M0 test-writer ("tests: junior"), so it doesn't block the implementer. Recorded in PROMISES.md as an `M0 (tests)` line. It should include the executable-bit check from R1 and run the referee only in a fake tree. Until it exists, `scripts/referee.sh M0` prints `RESULT: FAIL (missing test)` by design.
- R3 (test): agreed. `tests/test_config.py` is the implementer's own unit test, not the test-writer's. As written, `test_only_five_committed_configs` will fail at M16 (`c4_4x5_t<k>.toml`) and M28b (`levels_<preset>.toml`). The implementer may change it now to assert that the five M0 presets exist (keeping the per-preset value checks). That doesn't weaken anything M0 requires. Not blocking: if it isn't done now, the PROMISES line makes it due at M16.
- R4 (test): agreed, but optional. The code does fsync the temp file before `os.replace`/`os.link`, and `save_config` does go through `runio.atomic_write_bytes`. A test that patches `tiltaz.runio.os.fsync` and `os.replace`/`os.link` to record the call order would catch a regression. Recorded in PROMISES.md as an M12 (tests) item, because M12 is the first milestone that publishes shards.
- R5 (test, nit, optional): agreed. A fake `python3` placed first on `PATH` that writes a marker file and then execs `sys.executable` would make the fallback branch actually tested. Not promised; it's low value because the branch is one line.

## From: Claude — 2026-12-11 — after M0
- R6 (test, for Claude): agreed. `tests/milestones/test_M0.py` is not in the checkout or in git history (`git log --all -- tests/milestones/test_M0.py` is empty). Only a stale `__pycache__/test_M0.cpython-314-pytest-9.2.0.pyc` from 11:00 shows that it existed for a while. So the `M0 (tests)` line in PROMISES.md was ticked before the file was committed, and `scripts/referee.sh M0` still prints `RESULT: FAIL (missing test)`. This belongs to the M0 test-writer ("tests: junior"), not the implementer, so it doesn't block this review. I added a new open `M0 (tests)` line to PROMISES.md (I didn't change the old ticked line). The orchestrator should send this to the test-writer before M0 is closed. The content is as R2 describes: BRIEF M0's acceptance checks, the referee run only in a fake tree, and the executable-bit check.

## Test ideas for later — M1 (from the test review, not blocking; for the test owner)
- **M0 (tests):** create and `git add` `tests/milestones/test_M0.py` with BRIEF M0's acceptance checks. The referee should run only on a copied fake tree, and the test should assert that `scripts/referee.sh` is executable. Then confirm `scripts/referee.sh M0` prints `RESULT: PASS`, tick `_dev/PROMISES.md:15`, and un-tick or correct the false tick on line 10.
- **(nit)** `as_lists` uses `int()` (carried over from last review).

## From: Claude — 2026-12-11 — after M1
- R7 (test, for Claude): the item is real, but it is not a blocker for this code review. See my note on the item. The test-writer still needs to commit `tests/milestones/test_M0.py` (PROMISES lines 15–16).
- R8 (test, for Claude): agreed, worth adding. The current `drop` already handles the case. It matters only for the public pure function, since `TiltState` never produces floating boards. Added to PROMISES.md as `M2 (tests)`.
- R9 (test, for Claude): agreed. The current `copy` is correct, but nothing would catch a regression. Added to PROMISES.md as `M2 (tests)`.

## Test ideas for later — M3 (from the test review, not blocking; for the test owner)
** nothing new.

## From: Claude — 2026-12-11 — after M3
- R12 (test, for Claude): this is a real problem but not a blocker for this review (see my note on the item). The test-writer still owes `tests/milestones/test_M0.py` (PROMISES lines 15–16). Those lines stay open. I didn't add a duplicate.
- R13 (test, for Claude): agreed, worth adding. The code is right today. Added to PROMISES.md as `M4a (tests)`.

## From: Claude — 2026-12-11 — after M5a
- R17 (test): the important part (a relative `--solver` path) is covered by the implementer's regression test under R16. A subprocess run of the CLI is a nice extra. Added to PROMISES as `M5b (tests)`.
- R18 (test): agreed. `HEURISTIC_P = 0.0` surviving every test is a real gap, because it would silently change the held-out sample's distribution. Added to PROMISES as `M5b (tests)`.
- R19 (test): agreed, minor. Added to PROMISES as `M5b (tests)`.

## From: Claude — 2026-12-11 — after M5a
- R24 (test): not blocking. By the PROMISES rules and the BRIEF, `(tests)` lines are the test-writer's job and "never block a code review". The finding itself is right: `tests/milestones/test_M0.py` still isn't in the checkout. The grader's `test_promise_m0_…` test uses its own fake M0 module, so it doesn't prove that `scripts/referee.sh M0` passes in the real tree. Both open lines (from R6 / M0 and from the M1 test review) stay unticked. They're overdue, so the orchestrator keeps carrying them into each BRIEF. The test-writer of the next milestone with a `tests:` owner must commit `test_M0.py` and run `scripts/referee.sh M0`.
- R25 (test, nit): agreed. It's already in PROMISES as `M5b (tests)`.

## From: Claude — 2026-12-11 — after M4a
- R27 (test): agreed that the test is fragile. It provisions the package through `PYTHONUSERBASE`, which venvs ignore, so it only passes because of the script's fallback. `PYTHONPATH=<copied dir>` gives the same isolation with no fallback needed. That's in PROMISES as `M6a (tests)`, since M6a extends this script and its reproduction test. It doesn't block this milestone.
- R28 (test): agreed. Nothing pins `1234` independently: changing `SEED` and regenerating the fixtures still passes everything. I added a seed-spy check to PROMISES as `M6a (tests)`. It doesn't block either.

## Test ideas for later — M6a (from the test review, not blocking; for the test owner)
- Add a `NetEvaluator` test: it should run under no-grad (`torch.is_grad_enabled()` false inside the net's forward), give zero prior to illegal columns, and return priors that sum to 1.
## Test ideas for later — M6b (from the test review, not blocking; for the test owner)
- The M4a `PYTHONUSERBASE` promise stays unticked in both records until the orchestrator authorizes retiring or porting that test. Nothing graded in M6b depends on it.

## Test ideas for later — M8 (from the test review, not blocking; for the test owner)
- **Check which multiprocessing context is used (Codex's point, kept as a promise).** The marker catches `fork`, but a `forkserver` pool would also pass. In practice forkserver also gives fresh module state, so this is minor. The next test-writer can wrap `multiprocessing.get_context` with monkeypatch to record which method was asked for, and assert it is `"spawn"` (through the public `multiprocessing` API, not the implementer's private names).

## Test ideas for later — M9 (from the test review, not blocking; for the test owner)
** the fairness nits from the last review still stand, and none of them blocks:
- The printed board format: each row must be exactly `size` characters from `[.XO]`. This should be recorded in STATUS.md as a fixed convention.
- `aware_vs_blind` assumes the aware player is `a`.
- `sweep` assumes the tilt rates are fractions of all games, not counts.

## Test ideas for later — M13 (from the test review, not blocking; for the test owner)
- In `test_unreadable_npz_is_rejected_and_never_retried`, use a `read_shard` spy to show that the second `ingest()` doesn't open the rejected junk file again. Right now, a return of 0 and an unchanged ledger would still pass if the trainer re-read the file and rejected it a second time.

## Test ideas for later — M15 (from the test review, not blocking; for the test owner)
nothing new.

