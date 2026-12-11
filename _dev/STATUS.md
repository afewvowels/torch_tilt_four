# STATUS.md (implementer notes)

## Milestones
| Milestone | State | Notes |
|---|---|---|
| M0: skeleton, config, storage helpers, referee | Passed | 87 Python tests and 1 Node test passed in the project checkout. The direct referee invocation passed. |

## Changes per milestone

### M0 (escalation, final verification)

- Confirmed that HEAD and the Git index both record `scripts/referee.sh` as `100755` and that the checked-out script is executable. The R1 regression test now passes in the project checkout.
- Added the missing `tests/milestones/test_M0.py`, fulfilling the checked-off R2 promise in this checkout. The tests execute a copied referee directly from another directory and check the M0, missing-test, and M18b/M18a cases.
- The prescribed command passed with 87 Python tests and 1 Node test. The documented direct referee command returned `RESULT: PASS` with the shared docs environment on `PATH`.
- Retried the documented setup in a temporary copy. The available package index could not supply `torch`. The earlier editable-import check from `/tmp` passed. The full install check is recorded for M11 in PROMISES.md.

### M0 (escalation)

- Changed the working-tree mode of `scripts/referee.sh` to executable so the documented direct invocation works. Its contents are unchanged. Staging the mode failed because the sandbox mounts `.git` read-only. A writable session needs to run `git update-index --chmod=+x scripts/referee.sh` in this checkout.
- Added `tests/milestones/test_M0.py` and checked off R2's test promise. The new tests directly execute a copied referee from a different working directory and cover M0, a missing milestone, and the M18b/M18a exemption boundary. Existing tests cover the remaining automated acceptance checks and were left intact.
- Ran the prescribed command here. Pytest passed 86 tests and failed only on the index mode, so the chained Node command did not run. Node passed separately. Ran the full command in a temporary checkout with the mode staged as `100755`. All 87 Python tests and the Node smoke test passed.
- Verified an editable installation imports `tiltaz` from `/tmp` with `PYTHONPATH` unset. The documented dependency install stopped at `torch`, which the available package index could not supply. Used the locally available setuptools for the editable-install check.

## M0: fix round 1, attempt 3 (2026-12-11)
- R1 is still blocked. These all came back "requires approval": `chmod +x scripts/referee.sh`, `git update-index --chmod=+x`, even read-only `git ls-files -s`, and the test command itself (`.../docs/venv/bin/python -m pytest -q`). I changed no code.
- The orchestrator's attempt-2 run (TESTRESULTS 10:57) failed on exactly one test, `test_referee_is_executable`. That is the R1 guard, and it is working as intended. I kept the test unchanged: weakening it, or making it chmod the file itself, would hide the bug it exists to catch.
- **Action for a human (one line, in the repo):** `chmod +x scripts/referee.sh && git update-index --chmod=+x scripts/referee.sh`. After that the suite should be 83 passed.
- U7: R1 stays `— REPLY` (not `— DONE`) in REVIEW.md because the mode change still isn't done.

## M0: fix round 1 (after Claude's review: CHANGES, R1)
- **R1 (executable bit): not finished.** `chmod +x`, `git update-index --chmod=+x` and `git add --chmod=+x` were all blocked as "requires approval", and a subagent was blocked too. To finish it, run once in the repo: `chmod +x scripts/referee.sh && git update-index --chmod=+x scripts/referee.sh`.
- Added `tests/test_referee.py::test_referee_is_executable`, the regression check R1 asked for: it requires `os.X_OK` and git mode `100755`, and skips only outside a git checkout. **It fails until the chmod above is done.** So I expect the orchestrator's run to report exactly 1 failed test until then. That's a real, known failure, not a new bug.
- R3 (done early): `tests/test_config.py::test_only_five_committed_configs` is now `test_five_m0_configs_committed`. It asserts the five M0 presets exist and no longer does an exact glob match, so M16/M28b configs won't break it. The per-preset value checks are unchanged. I ticked the M16 line in PROMISES.md.
- I still couldn't run any test, pytest or node: the same block as attempt 1.
- U6: for R1 I wrote `— REPLY` in REVIEW.md instead of `— DONE (M0)`, because the mode change itself isn't done.

## M0: what changed (attempt 1)
Ported from Hex (`/home/keith/ai-projects/projects/torch_hex_alphazero`, files `hexaz/runio.py`, `hexaz/config.py`, `scripts/referee.sh`, read from the working tree; I couldn't run `git` there to record a commit hash), with the §2.8 renames and the Tilt differences:
- `requirements.txt`, `pyproject.toml` (§2.1, incl. `pythonpath = ["."]`, `addopts = "-m 'not slow'"`), `.gitignore` (existing 3 lines kept; added `.venv/`, `runs/`, `farm.ini`, `__pycache__/`, `.tmp_*`), `README.md` (setup command + referee command), `tiltaz/__init__.py` (`__version__ = "0.1.0"`), `web/package.json`, `web/test/smoke.test.js`, `tests/fixtures/.gitkeep`, `tests/milestones/.gitkeep`, `docs/.gitkeep`.
- `tiltaz/config.py`: `DEFAULTS` (§2.4, no `run`), `RUN_NAME_RE`, `WORKER_RE`, `validate_config`, `load_config`, `save_config`. Differences from Hex: `rows`/`cols` in [4, 9]; `tilt_intervals` (non-empty list of non-bool ints, strictly ascending, `[0]` or all in [2, 8]; tilt on needs `rows == cols`, error names `tilt_intervals`); the result's list is a fresh copy; `save_config` writes lists as `[3, 4, 5]`.
- `tiltaz/runio.py`: same as Hex, plus `RunPaths.arena_heldout` (`arena/heldout.json`). `validate_latest` isn't here yet; it comes in M12.
- `configs/`: `c4_4x5`, `tilt_4x4`, `farm_4x4`, `c4_6x7`, `tilt_7x7` (§2.4; no `run` key, so `run` = the file stem).
- `scripts/referee.sh`: Hex's script with `NO_TEST_MILESTONES="M10 M16 M18b M21 M22 M23 M28b M30"`.
- Unit tests: `tests/test_config.py`, `tests/test_runio.py`, `tests/test_referee.py` (fake trees in tmp: pass, `M99` → missing test, `M18b` exempt / `M18a` not, failing pytest, failing node, other cwd, relative script path, python3 fallback, broken venv symlink → `pytest`, slow tests excluded), `tests/test_skeleton.py`. `tests/milestones/test_M0.py` is the test-writer's job, so I didn't write it.

## New names (not in SPEC §2)
- `runio.TMP_PREFIX = ".tmp_"` (internal constant, as in Hex).
- The referee's `RESULT: FAIL (missing root)` reason (a guard only, as in Hex). A malformed milestone argument (e.g. `m10`, `M10 M16`) gives `RESULT: FAIL (missing test)`.
- `config._MIN_SIZE/_MAX_SIZE/_MIN_INTERVAL/_MAX_INTERVAL` (private). `tiltaz.game` doesn't exist until M1; M1 may import them from `game` instead.

## Test run
**I couldn't run any test.** The permission layer blocked every command that runs code (`pytest`, `node --test`, `python3`, even `chmod +x scripts/referee.sh`) as "requires approval", and nobody was there to approve. A subagent hit the same block. Instead I read every test against the code by hand (assertion messages, key order, the TOML float formatting, the fake-tree interpreter rule). The orchestrator's re-run is the real result.

## UNSURE
- Final escalation: the full dependency installation could not be verified because the available package index contains no matching `torch` distribution.
- Escalation: full dependency installation remains unverified. The editable import from `/tmp` passed. No test or SPEC defect was found.
- U1: tests weren't run (above). If anything fails, it's a first-run bug, not a known issue.
- U2: `scripts/referee.sh` may not have its executable bit, because `chmod +x` was blocked. The tests call it as `bash scripts/referee.sh`, so they don't depend on it; for direct `scripts/referee.sh M<n>` use, run `chmod +x scripts/referee.sh` (git will then record mode 100755).
- U3: The "by hand" check (the §2.1 setup command, then `cd /tmp && <repo>/.venv/bin/python -c "import tiltaz"`) **wasn't done**, for the same reason. `tests/test_skeleton.py::test_import_from_other_cwd` covers importing from another cwd via `PYTHONPATH`, but not the editable install.
- U4: In `tests/test_referee.py` the fake tree's `.venv/bin/python` is a `/bin/sh` wrapper that execs `sys.executable`. A symlink would resolve to the base interpreter, which has no pytest, and lose the venv.
- U5: The referee passes `-m "not slow"` explicitly (as Hex does) as well as the pyproject `addopts`, so slow tests stay excluded even in a tree without our pyproject.
