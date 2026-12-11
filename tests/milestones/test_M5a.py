"""M5a acceptance tests. All Pons calls use a temporary executable."""

import json
import os
import random
import shlex
import shutil
import subprocess
import sys
from itertools import islice
from pathlib import Path

import pytest

from tiltaz.game import TiltState


REPO = Path(__file__).resolve().parents[2]
RULES = (6, 7, 0)


def fake_binary(tmp_path, body):
    binary = tmp_path / "fake pons"
    binary.write_text(f"#!{sys.executable}\nimport sys\n" + body)
    binary.chmod(0o755)
    return binary


def test_pons_encodes_and_decodes_each_batch_in_one_process(tmp_path, monkeypatch):
    from tiltaz.c4solver import INVALID, PonsSolver

    assert INVALID == -1000
    log = tmp_path / "calls"
    binary = fake_binary(tmp_path, f"""
from pathlib import Path
assert sys.argv[1:] == ["-a"]
assert list(Path.cwd().iterdir()) == []
lines = sys.stdin.read().splitlines()
with open({str(log)!r}, "a") as log:
    log.write(" ".join(lines) + "\\n")
scores = {{
    "11111127": "-1000 -4 0 12 -1 3 7",
    "77777731": "2 0 -13 1 -2 8 -1000",
    "142": "0 0 -1 -1 0 3 0",
}}
for line in lines:
    print(line, scores[line])
""")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "7x6.book").write_text("book must not be visible to the solver")
    solver = PonsSolver(str(binary))
    assert solver.analyze_many([[0] * 6 + [1, 6], [6] * 6 + [2, 0]]) == [
        [None, -4, 0, 12, -1, 3, 7],
        [2, 0, -13, 1, -2, 8, None],
    ]
    assert solver.analyze_many([[0, 3, 1]]) == [[0, 0, -1, -1, 0, 3, 0]]
    assert log.read_text().splitlines() == ["11111127 77777731", "142"]


@pytest.mark.parametrize(
    ("fault", "diagnostic"),
    [
        pytest.param("sys.exit(1)", r"exit|return.?code|status|failed.*1", id="exit-1"),
        pytest.param(
            "print(lines[0], good)", r"number|count|expected|too few|missing|lines|rows",
            id="short-output",
        ),
        pytest.param(
            "print(lines[0], good); print('71', good)",
            r"echo|sequence|position|mismatch|expected|match", id="wrong-echo",
        ),
        pytest.param(
            "print(lines[0], good); print(lines[1], '1 2 3 4 5 6')",
            r"pars|format|score|integer|field|token|expected|malformed", id="six-scores",
        ),
        pytest.param(
            "print(lines[0], good); print(lines[1], '1 2 3 x 5 6 7')",
            r"pars|format|score|integer|invalid literal|malformed", id="non-integer",
        ),
    ],
)
def test_pons_rejects_failed_or_malformed_responses(tmp_path, fault, diagnostic):
    from tiltaz.c4solver import PonsSolver

    binary = fake_binary(
        tmp_path,
        "lines = sys.stdin.read().splitlines()\ngood = '0 1 -2 3 4 5 6'\n" + fault + "\n",
    )
    with pytest.raises(RuntimeError, match="(?i)" + diagnostic):
        PonsSolver(str(binary)).analyze_many([[0, 1], [6, 1]])


def move_list(candidate):
    # The brief fixes the moves and replay rules but leaves the yield type open.
    if isinstance(candidate, TiltState):
        assert (candidate.rows, candidate.cols, candidate.tilt_every) == RULES
        assert not candidate.is_terminal()
        return list(candidate.moves)
    return list(candidate)


def test_candidates_are_seeded_varied_and_replay_as_live_classic_positions():
    from scripts.make_c4_heldout import candidates

    def first_twenty(seed):
        return [move_list(candidate) for candidate in islice(candidates(seed), 20)]

    first = first_twenty(5)
    assert len(first) == 20
    assert first_twenty(5) == first
    assert first_twenty(6) != first
    assert len({len(moves) for moves in first}) > 1
    assert len({tuple(moves) for moves in first}) > 1
    for moves in first:
        state = TiltState.from_moves(*RULES, moves)
        assert 8 <= state.ply == len(moves) <= 30
        assert not state.is_terminal()


@pytest.mark.parametrize(
    ("moves", "expected"),
    [
        pytest.param([6, 0] * 3, 6, id="win-over-lower-block"),
        pytest.param([1, 6, 2, 6, 3, 5], 0, id="lowest-of-two-wins"),
        pytest.param([1, 6, 2, 6, 3, 5, 1], 0, id="lowest-of-two-blocks"),
        pytest.param([3, 2, 3, 2, 3], 3, id="block-away-from-edge"),
        pytest.param([6] * 6, None, id="random-among-non-full-columns"),
    ],
)
def test_heuristic_prioritizes_wins_then_blocks_then_legal_random_moves(moves, expected):
    from scripts.make_c4_heldout import heuristic_move

    state = TiltState.from_moves(*RULES, moves)
    rng = random.Random(17)
    if expected is not None:
        assert heuristic_move(state, rng) == expected
    else:
        # An alternating full stack in column 6 leaves neither player a win.
        draws = [heuristic_move(state, rng) for _ in range(240)]
        assert set(draws) == set(range(6))
        assert all(20 <= draws.count(col) <= 60 for col in range(6))


def test_collect_filters_before_and_after_labelling_and_splits_in_stream_order(
    tmp_path, monkeypatch,
):
    from scripts import make_c4_heldout as sampler

    first = [0] * 6 + [1, 2]
    transposition = [1, 2] + [0] * 6  # Same pieces in every column as first.
    tied = [3, 4] + [0] * 6
    second = [1, 5] + [6] * 6
    third = [2, 4] + [6] * 6
    stream = [first, transposition, tied, tied, second, third]
    # Match the public generator's representation without assuming how it is stored.
    yields_states = isinstance(next(sampler.candidates(11)), TiltState)

    def fake_candidates(seed):
        assert seed == 11
        for moves in stream:
            yield TiltState.from_moves(*RULES, moves) if yields_states else moves[:]

    monkeypatch.setattr(sampler, "candidates", fake_candidates)
    # All legal scores in tied are +8 even though its full-column entry differs.
    scores = {
        tuple(first): [None, -2, -1, 0, 1, 2, 3],
        tuple(tied): [None, 8, 8, 8, 8, 8, 8],
        tuple(second): [0, 2, 4, 6, 8, 10, None],
        tuple(third): [3, 2, 1, 0, -1, -2, None],
    }
    expected = [{"moves": moves, "scores": scores[tuple(moves)]}
                for moves in (first, second, third)]
    batches = []

    def fake_solve(move_lists):
        batch = [list(moves) for moves in move_lists]
        batches.append(batch)
        return [scores[tuple(moves)] for moves in batch]

    for _ in range(2):
        batches.clear()
        assert sampler.collect(fake_solve, 3, 11, batch=2) == expected
        assert batches == [[first, tied], [second, third]]
    # The final labelled batch contains one more qualifying position than needed.
    assert sampler.collect(fake_solve, 2, 11, batch=2) == expected[:2]

    encoded_scores = {
        "".join(str(col + 1) for col in moves):
        " ".join(str(-1000 if score is None else score) for score in values)
        for moves, values in scores.items()
    }
    binary = fake_binary(tmp_path, f"""
assert sys.argv[1:] == ["-a"]
scores = {encoded_scores!r}
for line in sys.stdin:
    digits = line.strip()
    print(digits, scores[digits])
""")
    output = tmp_path / "heldout.json"
    commit = "1a" * 20
    monkeypatch.setattr(sys, "argv", [
        "make_c4_heldout.py", "--solver", str(binary), "--count", "3",
        "--seed", "11", "--batch", "2", "--out", str(output), "--commit", commit,
    ])
    sampler.main()
    assert output.read_text().rstrip("\n") == json.dumps({
        "rows": 6,
        "cols": 7,
        "tilt_every": 0,
        "source": "pons@" + commit,
        "select": [expected[0], expected[2]],
        "gate": [expected[1]],
    }, sort_keys=True, indent=1)


def test_promise_rectangular_solver_includes_fifth_column():
    from tiltaz.solver import best_actions, move_values

    state = TiltState.from_moves(
        4, 5, 0, [1, 2, 0, 3, 3, 1, 0, 0, 0, 4, 3, 1, 2, 3, 2, 1, 2, 4, 4],
    )
    assert move_values(state) == [None, None, None, None, 0]
    assert best_actions(state) == [4]


def test_promise_m0_referee_is_executable_and_passes_in_a_copied_tree(tmp_path):
    source = REPO / "scripts" / "referee.sh"
    assert os.access(source, os.X_OK)

    tree = tmp_path / "repo"
    tests = tree / "tests" / "milestones"
    tests.mkdir(parents=True)
    (tests / "test_M0.py").write_text("def test_ok():\n    assert True\n")
    referee = tree / "scripts" / "referee.sh"
    referee.parent.mkdir()
    shutil.copy2(source, referee)
    python = tree / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n')
    python.chmod(0o755)

    result = subprocess.run(
        ["bash", str(referee), "M0"], cwd=tmp_path,
        text=True, capture_output=True, timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines()[-1] == "RESULT: PASS"
