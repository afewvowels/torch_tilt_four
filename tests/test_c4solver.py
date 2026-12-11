"""Unit tests for tiltaz/c4solver.py and scripts/make_c4_heldout.py (fake binaries only)."""

import json
import random
import sys
from pathlib import Path

import pytest

from tiltaz.c4solver import INVALID, PonsSolver
from tiltaz.game import TiltState
from scripts import make_c4_heldout as sampler


def _fake(tmp_path, body):
    binary = tmp_path / "pons"
    binary.write_text(f"#!{sys.executable}\nimport sys\n" + body)
    binary.chmod(0o755)
    return binary


ECHO = """
import os
for line in sys.stdin.read().splitlines():
    scores = ["-1000" if line.count(str(c + 1)) >= 6 else str(len(line) - c) for c in range(7)]
    print(line + " " + " ".join(scores))
"""


def test_empty_position_and_full_column(tmp_path):
    solver = PonsSolver(_fake(tmp_path, ECHO))
    out = solver.analyze_many([[], [0] * 6])
    assert out[0] == [0, -1, -2, -3, -4, -5, -6]
    assert out[1] == [None, 5, 4, 3, 2, 1, 0]
    assert INVALID not in out[1]


def test_no_positions_starts_no_process(tmp_path):
    assert PonsSolver(tmp_path / "does-not-exist").analyze_many([]) == []


def test_explicit_cwd_is_used(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    binary = _fake(tmp_path, """
import os
open("seen", "w").write(os.getcwd())
for line in sys.stdin.read().splitlines():
    print(line, "0 0 0 0 0 0 0")
""")
    PonsSolver(binary, cwd=work).analyze_many([[3]])
    assert Path((work / "seen").read_text()).samefile(work)


@pytest.mark.parametrize("bad", [[7], [-1], [True], ["1"], [1.0]])
def test_bad_columns_raise_value_error(tmp_path, bad):
    with pytest.raises(ValueError):
        PonsSolver(_fake(tmp_path, ECHO)).analyze_many([bad])


def test_extra_score_is_rejected(tmp_path):
    binary = _fake(tmp_path, """
for line in sys.stdin.read().splitlines():
    print(line, "0 0 0 0 0 0 0 0")
""")
    with pytest.raises(RuntimeError, match="malformed"):
        PonsSolver(binary).analyze_many([[1]])


def test_heuristic_wins_before_blocking_for_second_player():
    # P2 to move with its own vertical three in column 5 and P1 threatening column 3.
    state = TiltState.from_moves(6, 7, 0, [0, 5, 1, 5, 2, 5, 6])
    assert state.to_move == -1
    assert sampler.heuristic_move(state, random.Random(0)) == 5


def test_candidates_cover_the_ply_range():
    plies = {s.ply for s, _ in zip(sampler.candidates(3), range(300))}
    assert min(plies) >= 8 and max(plies) <= 30
    assert len(plies) > 15


def test_collect_rejects_none_on_a_legal_column():
    with pytest.raises(RuntimeError, match="full columns"):
        sampler.collect(lambda ms: [[None] * 7 for _ in ms], 1, 0, batch=1)


def test_collect_real_stream_is_unique_and_deterministic():
    def solve(move_lists):
        out = []
        for moves in move_lists:
            state = TiltState.from_moves(6, 7, 0, moves)
            legal = state.legal_actions()
            out.append([(sum(moves) + c) % 5 if c in legal else None for c in range(7)])
        return out

    a = sampler.collect(solve, 40, 2, batch=7)
    assert a == sampler.collect(solve, 40, 2, batch=3)
    assert len(a) == 40
    boards = {TiltState.from_moves(6, 7, 0, p["moves"]).board.tobytes() for p in a}
    assert len(boards) == 40
    doc = sampler.heldout_document(a, "ab" * 20)
    assert doc["select"] == a[0::2] and doc["gate"] == a[1::2]
    json.dumps(doc)


@pytest.mark.parametrize("commit", ["abc", "AB" * 20, "g" * 40])
def test_cli_rejects_bad_commit(commit):
    with pytest.raises(SystemExit):
        sampler.parse_args(["--solver", "x", "--commit", commit])


def test_relative_binary_path_survives_the_temp_cwd(tmp_path, monkeypatch):
    # R16: a caller-relative path must not be resolved against the child's empty cwd.
    _fake(tmp_path, ECHO)
    monkeypatch.chdir(tmp_path)
    solver = PonsSolver("./pons")
    assert Path(solver.binary).is_absolute()
    assert solver.analyze_many([[0]]) == [[1, 0, -1, -2, -3, -4, -5]]
    monkeypatch.chdir(tmp_path.parent)
    assert PonsSolver(f"{tmp_path.name}/pons").analyze_many([[]])[0][0] == 0


def test_bare_name_keeps_path_lookup(tmp_path, monkeypatch):
    _fake(tmp_path, ECHO)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    solver = PonsSolver("pons")
    assert solver.binary == "pons"
    assert solver.analyze_many([[]])[0] == [0, -1, -2, -3, -4, -5, -6]


def test_missing_binary_is_a_runtime_error(tmp_path):
    # R21: a binary that can't be started gives a RuntimeError naming it.
    with pytest.raises(RuntimeError, match="could not start Pons solver.*nope"):
        PonsSolver(tmp_path / "nope").analyze_many([[0]])


def test_main_with_relative_solver_reports_progress_on_stderr(tmp_path, monkeypatch, capsys):
    # R16 through the CLI, plus R22's per-batch progress (stderr only).
    _fake(tmp_path, ECHO)
    monkeypatch.chdir(tmp_path)
    sampler.main(["--solver", "./pons", "--commit", "ab" * 20, "--count", "4",
                  "--seed", "1", "--batch", "2", "--out", "heldout.json"])
    doc = json.loads((tmp_path / "heldout.json").read_text())
    assert doc["source"] == "pons@" + "ab" * 20
    assert len(doc["select"]) + len(doc["gate"]) == 4
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "labelled 2, kept 2/4" in captured.err and "kept 4 positions" in captured.err
