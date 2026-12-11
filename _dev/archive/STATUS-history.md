
<!-- archived after M0 -->
## UNSURE (archived)
- Final escalation: the full dependency installation could not be verified because the available package index contains no matching `torch` distribution.
- Escalation: full dependency installation remains unverified. The editable import from `/tmp` passed. No test or SPEC defect was found.
- U1: tests weren't run (above). If anything fails, it's a first-run bug, not a known issue.
- U2: `scripts/referee.sh` may not have its executable bit, because `chmod +x` was blocked. The tests call it as `bash scripts/referee.sh`, so they don't depend on it; for direct `scripts/referee.sh M<n>` use, run `chmod +x scripts/referee.sh` (git will then record mode 100755).
- U3: The "by hand" check (the §2.1 setup command, then `cd /tmp && <repo>/.venv/bin/python -c "import tiltaz"`) **wasn't done**, for the same reason. `tests/test_skeleton.py::test_import_from_other_cwd` covers importing from another cwd via `PYTHONPATH`, but not the editable install.
- U4: In `tests/test_referee.py` the fake tree's `.venv/bin/python` is a `/bin/sh` wrapper that execs `sys.executable`. A symlink would resolve to the base interpreter, which has no pytest, and lose the venv.
- U5: The referee passes `-m "not slow"` explicitly (as Hex does) as well as the pyproject `addopts`, so slow tests stay excluded even in a tree without our pyproject.
