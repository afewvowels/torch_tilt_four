
<!-- first-pass reviews of M0, superseded by the final review -->
## Codex — 2026-12-11 — after M0 (first pass)

- **R1** — The documented referee entry point fails with permission denied. `scripts/referee.sh` is tracked as mode `100644`, and README and SPEC §2.1 call it directly. Commit it as executable (`100755`). The fake-tree tests invoke Bash explicitly, so they miss this failure.
- **R2** (test, for Claude) — The required `tests/milestones/test_M0.py` is absent. The 82 passing Python tests include ordinary unit tests, but none satisfies the referee's milestone file gate. I reproduced `RESULT: FAIL (missing test)` with `bash scripts/referee.sh M0`. Add the M0 acceptance test at the required path, reusing the existing coverage where practical. Keep referee execution inside a fake tree and check that the checked-in script is executable before copying it.
- **R3** (test, for Claude) — In `tests/test_config.py::test_only_five_committed_configs`, the exhaustive glob will fail as soon as a later milestone adds a valid preset such as M28b's `configs/levels_<preset>.toml`. Assert that all five M0 presets exist and retain the per-preset value and type assertions.
- **R4** (test, for Claude) — The storage tests in `tests/test_runio.py` check final files and replace failure, but would pass if `tiltaz/runio.py::_write_tmp` stopped syncing the staged file. `tests/test_config.py::test_save_load_roundtrip` would also pass if `tiltaz/config.py::save_config` wrote the TOML directly to the destination. Add checks that the complete same-directory temp file is synced before replace and link, and that the config writer uses the atomic entry point. These checks protect the commit and shard publication behavior that later milestones rely on.
- **R5** (test, for Claude) — `tests/test_referee.py::test_python3_fallback_without_venv` starts bare `python3` itself and accepts a pytest failure if that interpreter lacks pytest. In such an environment, a broken fallback that never invokes Python can pass. Use a fake PATH entry named `python3` that records the invocation and delegates to `sys.executable`. Assert that the marker is written and the fake-tree suite passes.

The prescribed pytest and Node command exited 0 (82 Python tests and one Node test). The review copy installed in editable mode using local build tooling and imported from `/tmp` with `PYTHONPATH` unset. The full documented setup remains unverified because the offline dependency install could not obtain Torch. No open M0 promises were present.

VERDICT: CHANGES


<!-- first-pass reviews of M0, superseded by the final review -->
## Codex — 2026-12-11 — after M0 (first pass)

- **R6** (test, for Claude) — R2 is still unresolved in the current checkout. `tests/milestones/test_M0.py` is absent even though STATUS and the checked-off M0 promise report that it was added. The pipeline log records that the escalation lane restored the path under its read-only test policy. The milestone-file gate in `scripts/referee.sh` therefore exits 1 with `RESULT: FAIL (missing test)` for the documented `scripts/referee.sh M0` command. Have the authorized test owner commit `tests/milestones/test_M0.py` with the M0 acceptance checks, reusing existing coverage where practical. Run the referee from pytest only in a fake tree, and verify the documented command from the resulting checkout.

The prescribed pytest and Node command exited 0 with 83 Python tests and one Node test. It does not exercise the referee's milestone-file gate in the project checkout. The referee is executable in the checkout and recorded as `100755` in the Git index. No new implementation blocker was found.

VERDICT: CHANGES

