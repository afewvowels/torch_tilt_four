"""M0 skeleton checks: package, project files, ignore rules."""

import json
import subprocess
import sys
import tomllib
from pathlib import Path

import tiltaz

REPO = Path(__file__).resolve().parent.parent
SETUP = "python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install -e ."


def test_version():
    assert tiltaz.__version__ == "0.1.0"


def test_import_from_other_cwd(tmp_path):
    p = subprocess.run([sys.executable, "-c", "import tiltaz, sys; print(tiltaz.__version__)"],
                       cwd=tmp_path, capture_output=True, text=True,
                       env={"PYTHONPATH": str(REPO), "PATH": "/usr/bin:/bin"})
    assert p.returncode == 0, p.stderr
    assert p.stdout.strip() == "0.1.0"


def test_pyproject():
    d = tomllib.loads((REPO / "pyproject.toml").read_text())
    assert d["build-system"]["build-backend"].startswith("setuptools")
    assert d["project"]["name"] == "tiltaz"
    assert d["tool"]["setuptools"]["packages"] == ["tiltaz"]
    opts = d["tool"]["pytest"]["ini_options"]
    assert opts["markers"] == ["slow: long-running, excluded by default"]
    assert opts["testpaths"] == ["tests"]
    assert opts["pythonpath"] == ["."]
    assert opts["addopts"] == "-m 'not slow'"


def test_requirements():
    lines = [x.strip() for x in (REPO / "requirements.txt").read_text().splitlines() if x.strip()]
    assert sorted(lines) == sorted(["torch", "numpy", "onnx", "onnxruntime", "pytest"])


def test_web_package_json():
    assert json.loads((REPO / "web" / "package.json").read_text()) == {"private": True, "type": "module"}
    assert (REPO / "web" / "test" / "smoke.test.js").is_file()


def test_placeholders():
    for p in ("tests/fixtures/.gitkeep", "tests/milestones/.gitkeep", "docs/.gitkeep"):
        assert (REPO / p).is_file(), p


def test_gitignore():
    lines = (REPO / ".gitignore").read_text().splitlines()
    for want in (".venv/", "runs/", "farm.ini", "__pycache__/", ".tmp_*",
                 "_dev/logs/", "_dev/.orchestrator.lock", "_dev/PAUSE"):
        assert want in lines, want


def test_readme_commands():
    text = (REPO / "README.md").read_text()
    assert SETUP in text
    assert "scripts/referee.sh" in text
