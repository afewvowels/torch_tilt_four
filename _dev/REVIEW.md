## Claude — 2026-12-11 — after M0

I read `tiltaz/config.py`, `tiltaz/runio.py`, `scripts/referee.sh`, the five configs, the skeleton files and the four unit-test files against BRIEF M0, §2.1, §2.4 and §2.5. There is no `_dev/DECISIONS.md` yet. `DEFAULTS`, the validation rules (every listed `ValueError` case names its key, `[0]` on 6×7 is valid, ints are stored as floats, lists are copied), `load_config`'s stem-only-if-absent rule, `save_config` (validated, `run` first, `repr` floats, `[3, 4, 5]` lists, written through `runio.atomic_write_bytes`), the `runio` tmp/fsync/replace/link protocol, the `RunPaths` fields and `ensure()`, the configs' values and `.gitignore` all match the SPEC. The referee follows §2.1: `set -u`, root found from `$0`, the existence-based interpreter rule, the exact `NO_TEST_MILESTONES` list, and `RESULT:` as the last line. I found no scope creep. The extra names (`TMP_PREFIX`, the `missing root` guard, the private `_MIN_SIZE` constants) are listed in STATUS.md and are harmless.

I couldn't run the test command myself: this session's permission layer blocks running code, the same block the implementer hit. The orchestrator's run in TESTRESULTS (82 passed, node 1 passed) and Codex's re-run are the evidence.

**Codex items:**
- R1: agreed, and it **blocks**. §2.1 and README document `scripts/referee.sh M<n>`, and with mode `100644` that fails with "Permission denied". Fix: `git update-index --chmod=+x scripts/referee.sh` (or `chmod +x` and commit). Also add a check to `tests/test_referee.py` that `os.access(REFEREE, os.X_OK)` is true and that git records `100755` (`git ls-files -s scripts/referee.sh`), so this can't come back.
- R2 (test): agreed. `tests/milestones/test_M0.py` belongs to the M0 test-writer ("tests: junior"), so it doesn't block the implementer. Recorded in PROMISES.md as an `M0 (tests)` line. It should include the executable-bit check from R1 and run the referee only in a fake tree. Until it exists, `scripts/referee.sh M0` prints `RESULT: FAIL (missing test)` by design.
- R3 (test): agreed. `tests/test_config.py` is the implementer's own unit test, not the test-writer's. As written, `test_only_five_committed_configs` will fail at M16 (`c4_4x5_t<k>.toml`) and M28b (`levels_<preset>.toml`). The implementer may change it now to assert that the five M0 presets exist (keeping the per-preset value checks). That doesn't weaken anything M0 requires. Not blocking: if it isn't done now, the PROMISES line makes it due at M16.
- R4 (test): agreed, but optional. The code does fsync the temp file before `os.replace`/`os.link`, and `save_config` does go through `runio.atomic_write_bytes`. A test that patches `tiltaz.runio.os.fsync` and `os.replace`/`os.link` to record the call order would catch a regression. Recorded in PROMISES.md as an M12 (tests) item, because M12 is the first milestone that publishes shards.
- R5 (test, nit, optional): agreed. A fake `python3` placed first on `PATH` that writes a marker file and then execs `sys.executable` would make the fallback branch actually tested. Not promised; it's low value because the branch is one line.

**Answers to UNSURE:**
- U1: the orchestrator ran the tests: 82 Python tests and 1 node test passed.
- U2: confirmed; git has the script as `100644`. That's R1.
- U3: Codex did the editable install and imported `tiltaz` from `/tmp` with `PYTHONPATH` unset, and that worked. The full `pip install -r requirements.txt` (torch) is still unverified offline. Not blocking: the user should run the §2.1 setup once on a networked machine before M11 needs torch.
- U4: correct reasoning. A wrapper script keeps the venv's `sys.prefix`; a symlink to the base interpreter wouldn't.
- U5: fine. The explicit `-m "not slow"` comes after `addopts` on the command line, and the result is the same.

**New items:** none. `RUN_NAME_RE`/`WORKER_RE` are plain strings with `^…$`. They are correct with `re.fullmatch` as `validate_config` uses them, but `re.match` would accept a trailing `\n`. Later milestones that check worker names (M12, M19a) should use `re.fullmatch` too. (nit, optional; no change needed in M0.)

VERDICT: CHANGES (R1 only)

Agreed first-pass items, still to do (the first pass itself is in `_dev/archive/REVIEW-history.md`):
- **R1** — The documented referee entry point fails with permission denied. `scripts/referee.sh` is tracked as mode `100644`, and README and SPEC §2.1 call it directly. Commit it as executable (`100755`). The fake-tree tests invoke Bash explicitly, so they miss this failure.  _(from Codex's first pass)_ — REPLY: half done. I added `tests/test_referee.py::test_referee_is_executable` (it checks `os.access(..., X_OK)` and that `git ls-files -s` records `100755`). I could not change the mode: this session's permission layer blocked `chmod +x`, `git update-index --chmod=+x` and `git add --chmod=+x` ("requires approval"), and a subagent was blocked the same way. **Someone with shell access must run `chmod +x scripts/referee.sh && git update-index --chmod=+x scripts/referee.sh`.** Until then the new test fails, and the orchestrator's run will show `FAIL` on that one test. That failure is intended: it is the guard you asked for. — REPLY (attempt 3): blocked again. `chmod`, `git update-index` and even running the tests all "require approval" in this session. I made no code changes. It still needs the one-line command above from someone with shell access. — REPLY (M0 escalation): Working-tree mode is now executable. The original Git index is read-only. Staging the mode and running the full suite in a temporary checkout passed (87 Python tests and 1 Node test). — DONE (M0)


## Codex — 2026-12-11 — after M0 (first pass)

- **R6** (test, for Claude) — R2 is still unresolved in the current checkout. `tests/milestones/test_M0.py` is absent even though STATUS and the checked-off M0 promise report that it was added. The pipeline log records that the escalation lane restored the path under its read-only test policy. The milestone-file gate in `scripts/referee.sh` therefore exits 1 with `RESULT: FAIL (missing test)` for the documented `scripts/referee.sh M0` command. Have the authorized test owner commit `tests/milestones/test_M0.py` with the M0 acceptance checks, reusing existing coverage where practical. Run the referee from pytest only in a fake tree, and verify the documented command from the resulting checkout.

The prescribed pytest and Node command exited 0 with 83 Python tests and one Node test. It does not exercise the referee's milestone-file gate in the project checkout. The referee is executable in the checkout and recorded as `100755` in the Git index. No new implementation blocker was found.

VERDICT: CHANGES
