"""Unit tests for scripts/referee.sh, run on fake repo trees (never the real repo)."""

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
REFEREE = REPO / "scripts" / "referee.sh"

PASSING_PY = "def test_ok():\n    assert True\n"
FAILING_PY = "def test_bad():\n    assert False\n"
PASSING_JS = 'const test = require("node:test");\ntest("ok", () => {});\n'
FAILING_JS = ('const test = require("node:test");\nconst assert = require("node:assert");\n'
              'test("bad", () => { assert.strictEqual(1, 2); });\n')

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def make_tree(root: Path, *, milestone_test=True, extra_py=None, js=None) -> Path:
    (root / "scripts").mkdir(parents=True)
    shutil.copy(REFEREE, root / "scripts" / "referee.sh")
    (root / "tests" / "milestones").mkdir(parents=True)
    (root / "tests" / "test_basic.py").write_text(PASSING_PY)
    if milestone_test:
        (root / "tests" / "milestones" / "test_M0.py").write_text(PASSING_PY)
    if extra_py is not None:
        (root / "tests" / "test_extra.py").write_text(extra_py)
    if js is not None:
        (root / "web" / "test").mkdir(parents=True)
        (root / "web" / "test" / "x.test.js").write_text(js)
    # Interpreter rule: .venv/bin/python is used when present. Make it a wrapper
    # that execs the interpreter running these tests (known to have pytest). A
    # plain symlink would lose the venv: Python resolves it to the base install.
    venv_py = root / ".venv" / "bin" / "python"
    venv_py.parent.mkdir(parents=True)
    venv_py.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n')
    venv_py.chmod(0o755)
    return root


def run(tree: Path, milestone: str | None, cwd: Path | None = None):
    args = ["bash", str(tree / "scripts" / "referee.sh")]
    if milestone is not None:
        args.append(milestone)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    p = subprocess.run(args, cwd=cwd or tree, capture_output=True, text=True, env=env, timeout=300)
    last = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""
    return p.returncode, last, p.stdout + p.stderr


def test_passing_tree(tmp_path):
    tree = make_tree(tmp_path / "repo")
    code, last, out = run(tree, "M0")
    assert (code, last) == (0, "RESULT: PASS"), out


def test_no_milestone_argument(tmp_path):
    tree = make_tree(tmp_path / "repo", milestone_test=False)
    code, last, out = run(tree, None)
    assert (code, last) == (0, "RESULT: PASS"), out


def test_missing_milestone_test(tmp_path):
    tree = make_tree(tmp_path / "repo")
    code, last, out = run(tree, "M99")
    assert (code, last) == (1, "RESULT: FAIL (missing test)"), out


def test_exempt_milestone(tmp_path):
    tree = make_tree(tmp_path / "repo", milestone_test=False)
    code, last, out = run(tree, "M18b")
    assert (code, last) == (0, "RESULT: PASS"), out
    code, last, out = run(tree, "M18a")
    assert (code, last) == (1, "RESULT: FAIL (missing test)"), out


def test_every_listed_exemption(tmp_path):
    tree = make_tree(tmp_path / "repo", milestone_test=False)
    for m in "M10 M16 M18b M21 M22 M23 M28b M30".split():
        code, last, out = run(tree, m)
        assert (code, last) == (0, "RESULT: PASS"), (m, out)
    for m in ["M1", "M100", "M28", "m10", "M10 M16", "M1x0"]:
        code, last, out = run(tree, m)
        assert (code, last) == (1, "RESULT: FAIL (missing test)"), (m, out)


def test_js_milestone_test_counts(tmp_path):
    tree = make_tree(tmp_path / "repo", milestone_test=False)
    (tree / "web" / "test").mkdir(parents=True)
    (tree / "web" / "test" / "M4b.test.js").write_text(PASSING_JS)
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    code, last, out = run(tree, "M4b")
    assert (code, last) == (0, "RESULT: PASS"), out


def test_failing_pytest(tmp_path):
    tree = make_tree(tmp_path / "repo", extra_py=FAILING_PY)
    code, last, out = run(tree, "M0")
    assert (code, last) == (1, "RESULT: FAIL (pytest)"), out


def test_slow_tests_excluded(tmp_path):
    slow = "import pytest\n\n@pytest.mark.slow\ndef test_slow():\n    assert False\n"
    tree = make_tree(tmp_path / "repo", extra_py=slow)
    (tree / "pytest.ini").write_text("[pytest]\nmarkers =\n    slow: slow\n")
    code, last, out = run(tree, "M0")
    assert (code, last) == (0, "RESULT: PASS"), out


@needs_node
def test_failing_node(tmp_path):
    tree = make_tree(tmp_path / "repo", js=FAILING_JS)
    code, last, out = run(tree, "M0")
    assert (code, last) == (1, "RESULT: FAIL (node)"), out


@needs_node
def test_passing_node(tmp_path):
    tree = make_tree(tmp_path / "repo", js=PASSING_JS)
    code, last, out = run(tree, "M0")
    assert (code, last) == (0, "RESULT: PASS"), out


@needs_node
def test_other_cwd_same_result(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    good = make_tree(tmp_path / "good", js=PASSING_JS)
    bad = make_tree(tmp_path / "bad", js=FAILING_JS)
    assert run(good, "M0", cwd=elsewhere)[:2] == (0, "RESULT: PASS")
    assert run(bad, "M0", cwd=elsewhere)[:2] == (1, "RESULT: FAIL (node)")
    assert run(good, "M99", cwd=elsewhere)[:2] == (1, "RESULT: FAIL (missing test)")
    # Relative path to the script from a different cwd.
    rel = os.path.relpath(good / "scripts" / "referee.sh", elsewhere)
    p = subprocess.run(["bash", rel, "M0"], cwd=elsewhere, capture_output=True, text=True, timeout=300)
    assert (p.returncode, p.stdout.strip().splitlines()[-1]) == (0, "RESULT: PASS")


def test_python3_fallback_without_venv(tmp_path):
    if shutil.which("python3") is None:
        pytest.skip("no python3 on PATH")
    probe = subprocess.run(["python3", "-c", "import pytest"], capture_output=True)
    tree = make_tree(tmp_path / "repo")
    shutil.rmtree(tree / ".venv")
    code, last, out = run(tree, "M0")
    want = (0, "RESULT: PASS") if probe.returncode == 0 else (1, "RESULT: FAIL (pytest)")
    assert (code, last) == want, out


def test_broken_venv_fails_as_pytest(tmp_path):
    tree = make_tree(tmp_path / "repo")
    venv_py = tree / ".venv" / "bin" / "python"
    venv_py.unlink()
    os.symlink(tmp_path / "nonexistent-python", venv_py)
    code, last, out = run(tree, "M0")
    assert (code, last) == (1, "RESULT: FAIL (pytest)"), out


def test_referee_is_bash_with_set_u():
    text = REFEREE.read_text()
    assert text.startswith("#!/usr/bin/env bash")
    assert "set -u" in text
    assert 'NO_TEST_MILESTONES="M10 M16 M18b M21 M22 M23 M28b M30"' in text


def test_referee_is_executable():
    # README and SPEC §2.1 call `scripts/referee.sh M<n>` directly (R1 / M0).
    assert os.access(REFEREE, os.X_OK), "scripts/referee.sh lacks its executable bit"
    if shutil.which("git") is None or not (REPO / ".git").exists():
        pytest.skip("not a git checkout")
    p = subprocess.run(["git", "-C", str(REPO), "ls-files", "-s", "scripts/referee.sh"],
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    assert p.stdout.split()[0] == "100755", f"git records {p.stdout.strip()!r}"
