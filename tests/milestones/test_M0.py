"""M0 acceptance checks: the project skeleton and the referee contract.

The promises behind this file (PROMISES.md, from R2 / R6 / R12 and the M1
test review): commit `tests/milestones/test_M0.py` with BRIEF M0's
acceptance checks. The checked-in `scripts/referee.sh` must be executable,
and every referee subprocess run here happens on a COPY of the script
inside a fake tree -- never on the real checkout (R6). The detailed unit
coverage lives in tests/test_skeleton.py and tests/test_referee.py; this
module re-checks the items that define M0 done:

* scripts/referee.sh exists, is executable, and git records mode 100755;
* the skeleton the referee and the orchestrator test command rely on:
  the tiltaz package with __version__, the pyproject pytest options,
  web/package.json and web/test/smoke.test.js;
* in fake trees: a passing M0 run prints `RESULT: PASS`; a missing
  milestone test prints `RESULT: FAIL (missing test)`; every
  NO_TEST_MILESTONES entry passes without a test file while a neighbour
  does not; failing pytest/node runs report `FAIL (pytest)` /
  `FAIL (node)`; and a copied tree tests itself whatever the cwd (the
  root is found from the script's own location).
"""

import os
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
REFEREE = REPO / "scripts" / "referee.sh"

PASSING_PY = "def test_ok():\n    assert True\n"
FAILING_PY = "def test_bad():\n    assert False\n"
PASSING_JS = 'const test = require("node:test");\ntest("ok", () => {});\n'
FAILING_JS = ('const test = require("node:test");\nconst assert = require("node:assert");\n'
              'test("bad", () => { assert.strictEqual(1, 2); });\n')

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def make_tree(root: Path, *, milestone_test=True, js=None) -> Path:
    """A fake repo: copied referee, one passing test, optional extras."""
    (root / "scripts").mkdir(parents=True)
    shutil.copy2(REFEREE, root / "scripts" / "referee.sh")
    (root / "tests" / "milestones").mkdir(parents=True)
    (root / "tests" / "test_basic.py").write_text(PASSING_PY)
    if milestone_test:
        (root / "tests" / "milestones" / "test_M0.py").write_text(PASSING_PY)
    if js is not None:
        (root / "web" / "test").mkdir(parents=True)
        (root / "web" / "test" / "x.test.js").write_text(js)
    # Interpreter rule: .venv/bin/python wins when present. Wrap the
    # interpreter running these tests so the fake tree has pytest.
    venv_py = root / ".venv" / "bin" / "python"
    venv_py.parent.mkdir(parents=True)
    venv_py.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n')
    venv_py.chmod(0o755)
    return root


def run(tree: Path, milestone: str, cwd: Path | None = None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    p = subprocess.run(
        ["bash", str(tree / "scripts" / "referee.sh"), milestone],
        cwd=cwd or tree, capture_output=True, text=True, env=env, timeout=120,
    )
    last = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""
    return p.returncode, last, p.stdout + p.stderr


# --- the checked-in script --------------------------------------------------

def test_referee_script_exists_and_is_executable():
    assert REFEREE.is_file()
    assert os.access(REFEREE, os.X_OK), "scripts/referee.sh lacks its executable bit"
    if shutil.which("git") is None or not (REPO / ".git").exists():
        pytest.skip("not a git checkout")
    p = subprocess.run(["git", "-C", str(REPO), "ls-files", "-s", "scripts/referee.sh"],
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    assert p.stdout.split()[0] == "100755", f"git records {p.stdout.strip()!r}"


def test_this_milestone_file_satisfies_the_gate():
    # The referee's milestone-file gate looks for exactly this path.
    assert (REPO / "tests" / "milestones" / "test_M0.py").is_file()


# --- the skeleton the referee and the orchestrator command rely on ----------

def test_skeleton_pieces_exist():
    import tiltaz

    assert tiltaz.__version__ == "0.1.0"
    d = tomllib.loads((REPO / "pyproject.toml").read_text())
    assert d["project"]["name"] == "tiltaz"
    opts = d["tool"]["pytest"]["ini_options"]
    assert opts["pythonpath"] == ["."]
    assert opts["addopts"] == "-m 'not slow'"
    assert (REPO / "web" / "package.json").is_file()
    # The orchestrator command needs at least one node test file (M0).
    assert (REPO / "web" / "test" / "smoke.test.js").is_file()


# --- referee contract, fake trees only ---------------------------------------

def test_passing_m0_run(tmp_path):
    tree = make_tree(tmp_path / "repo")
    code, last, out = run(tree, "M0")
    assert (code, last) == (0, "RESULT: PASS"), out


def test_missing_milestone_test(tmp_path):
    tree = make_tree(tmp_path / "repo", milestone_test=False)
    code, last, out = run(tree, "M99")
    assert (code, last) == (1, "RESULT: FAIL (missing test)"), out


def test_exempt_milestones(tmp_path):
    tree = make_tree(tmp_path / "repo", milestone_test=False)
    for m in "M10 M16 M18b M21 M22 M23 M28b M30".split():
        code, last, out = run(tree, m)
        assert (code, last) == (0, "RESULT: PASS"), (m, out)
    code, last, out = run(tree, "M18a")
    assert (code, last) == (1, "RESULT: FAIL (missing test)"), out


def test_failing_pytest_reports_pytest(tmp_path):
    tree = make_tree(tmp_path / "repo")
    (tree / "tests" / "test_extra.py").write_text(FAILING_PY)
    code, last, out = run(tree, "M0")
    assert (code, last) == (1, "RESULT: FAIL (pytest)"), out


@needs_node
def test_passing_node_test_is_included(tmp_path):
    tree = make_tree(tmp_path / "repo", js=PASSING_JS)
    code, last, out = run(tree, "M0")
    assert (code, last) == (0, "RESULT: PASS"), out


@needs_node
def test_failing_node_reports_node(tmp_path):
    tree = make_tree(tmp_path / "repo", js=FAILING_JS)
    code, last, out = run(tree, "M0")
    assert (code, last) == (1, "RESULT: FAIL (node)"), out


def test_copied_tree_tests_itself_from_any_cwd(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    good = make_tree(tmp_path / "good")
    assert run(good, "M0", cwd=elsewhere)[:2] == (0, "RESULT: PASS")
    if shutil.which("node") is not None:
        bad = make_tree(tmp_path / "bad", js=FAILING_JS)
        assert run(bad, "M0", cwd=elsewhere)[:2] == (1, "RESULT: FAIL (node)")
