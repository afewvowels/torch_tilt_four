"""M4a: deterministic fixture generation and independent checks of fixture data."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import sysconfig
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pytest

from tiltaz.game import (
    TiltState,
    mirror_action,
    mirror_board,
    mirror_moves,
    rotate_cw,
    settle,
    tilt,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
FILES = ("games.json", "settle.json", "encode.json")

# SPEC §2.3, R2–R6. Each entry also pins the prescribed starting position and action.
GAME_CASES = {
    "drop_win_on_tilt_ply": (4, ".... O... OX.. OXXX", 0),
    "tilt_wins_non_mover": (4, "..... ..... O.... O..O. XX.XX", 4),
    "tilt_double_four_draw": (4, "..... ..... ..... OO.O. XX.XX", 4),
    "tilt_wins_mover": (5, "..... ..... XX... OO..O XX.XO", 3),
    "full_board_draw": (0, "XOX. XOXO OXOX OXOX", 3),
}
TILT_CASES = {
    "tilt_cw_basic": ".... .... ..X. OXOX",
    "tilt_wins_non_mover": "..... ..... O.... O..OO XX.XX",
    "tilt_double_four_draw": "..... ..... ..... OO.OO XX.XX",
    "tilt_wins_mover": "..... ..... XX... OO.OO XX.XO",
}
RANDOM_GAMES = ((4, 4, 2), (6, 7, 0), (7, 7, 3), (7, 7, 4), (7, 7, 5))


def literal(text):
    return [{".": 0, "X": 1, "O": -1}[cell] for cell in "".join(text.split())]


def grid(flat, rows, cols):
    assert len(flat) == rows * cols
    assert all(type(cell) is int and cell in (-1, 0, 1) for cell in flat)
    return np.array(flat, dtype=np.int8).reshape(rows, cols)


def flatten(rows):
    return [cell for row in rows for cell in row]


def rules(case):
    return case["rows"], case["cols"], case["tilt_every"]


def read_cases(filename):
    path = FIXTURES / filename
    assert path.is_file(), f"missing M4a fixture: {path}"
    cases = json.loads(path.read_bytes())
    assert isinstance(cases, list) and cases
    return cases


def clockwise(board, size):
    return [board[(size - 1 - c) * size + r] for r in range(size) for c in range(size)]


def compact(board, rows, cols):
    result = [0] * (rows * cols)
    moves = []
    for c in range(cols):
        sources = [r for r in reversed(range(rows)) if board[r * cols + c]]
        for target, source in zip(reversed(range(rows)), sources):
            result[target * cols + c] = board[source * cols + c]
            if source != target:
                moves.append([source, c, target, c])
    return result, moves


def winners(board, rows, cols):
    found = set()
    for r in range(rows):
        for c in range(cols):
            player = board[r * cols + c]
            if player == 0:
                continue
            for dr, dc in ((1, 0), (0, 1), (1, 1), (1, -1)):
                if 0 <= r + 3 * dr < rows and 0 <= c + 3 * dc < cols:
                    if all(board[(r + k * dr) * cols + c + k * dc] == player
                           for k in range(1, 4)):
                        found.add(player)
    return found


def reference_game(rows, cols, interval, moves, start=None):
    board = [0] * (rows * cols) if start is None else start[:]
    ply = sum(cell != 0 for cell in board)
    mover = 1 if ply % 2 == 0 else -1
    outcome = None
    positions = []
    for column in moves:
        assert outcome is None, "moves continue past the end of the game"
        assert type(column) is int and 0 <= column < cols and board[column] == 0
        board = board[:]
        row = max(r for r in range(rows) if board[r * cols + column] == 0)
        board[row * cols + column] = mover
        ply += 1
        falls = None
        if mover in winners(board, rows, cols):
            outcome = mover
        elif interval and ply % interval == 0:
            board, falls = compact(clockwise(board, rows), rows, cols)
            found = winners(board, rows, cols)
            if found:
                outcome = 0 if len(found) == 2 else found.pop()
        if outcome is None and 0 not in board:
            outcome = 0
        mover = -mover
        positions.append((board, outcome, falls))
    return positions, board, ply, mover, outcome


def settle_moves(moves):
    return None if moves is None else [list(move) for move in moves]


def check_games(cases):
    random_games = defaultdict(set)
    counts = Counter()
    for case in cases:
        name = case["name"]
        rows, cols, interval = rules(case)
        start = case["start_board"]
        moves = case["moves"]
        assert moves, name
        if name in GAME_CASES:
            expected_interval, start_text, action = GAME_CASES[name]
            size = len(start_text.split())
            assert rules(case) == (size, size, expected_interval), name
            assert start == literal(start_text) and moves == [action], name
        else:
            assert start is None, name
            assert rules(case) in RANDOM_GAMES, name
            counts[rules(case)] += 1
            random_games[rules(case)].add(tuple(moves))

        if start is None:
            state = TiltState(rows, cols, interval)
            start_ply = 0
        else:
            state = TiltState.from_board(rows, cols, interval, grid(start, rows, cols))
            start_ply = sum(cell != 0 for cell in start)
        start_mover = 1 if start_ply % 2 == 0 else -1
        assert (case["start_ply"], case["start_to_move"]) == (start_ply, start_mover), name
        assert (state.ply, state.to_move) == (start_ply, start_mover), name

        positions, _, _, mover, outcome = reference_game(rows, cols, interval, moves, start)
        assert case["boards"] == [board for board, _, _ in positions], name
        assert case["outcomes"] == [result for _, result, _ in positions], name
        assert case["last_tilts"] == [falls for _, _, falls in positions], name
        assert len(case["tilted"]) == len(moves), name
        for action, tilted, (board, result, falls) in zip(moves, case["tilted"], positions):
            assert tilted is (falls is not None), name
            state = state.play(action)
            assert flatten(state.board.tolist()) == board, name
            assert state.outcome == result and settle_moves(state.last_tilt) == falls, name
        assert outcome is not None, name
        value = float(outcome * mover)
        assert case["terminal_value"] == state.terminal_value() == value, name

    assert counts == {preset: 10 for preset in RANDOM_GAMES}
    for preset in RANDOM_GAMES:
        assert len(random_games[preset]) > 1, preset


def check_settle(cases):
    random_boards = []
    reference_boards = {tuple(literal(board)) for board in TILT_CASES.values()}
    seen_reference_boards = set()
    for case in cases:
        name = case["name"]
        rows, cols = case["rows"], case["cols"]
        board = case["board"]
        source = grid(board, rows, cols)
        if case["kind"] == "tilt":
            assert rows == cols, name
            if name == "tilt_cw_basic":
                assert (rows, cols) == (4, 4), name
                assert board == literal(TILT_CASES[name]), name
            if tuple(board) in reference_boards:
                seen_reference_boards.add(tuple(board))
            else:
                assert (rows, cols) == (7, 7), name
                assert 0 in board and any(board), name
                assert compact(board, rows, cols)[0] == board, name
                assert not winners(board, rows, cols), name
                random_boards.append(tuple(board))
            rotated = clockwise(board, rows)
            assert case["rotated"] == flatten(rotate_cw(source).tolist()) == rotated, name
            actual, falls = tilt(source)
            unpacked = rotated
        else:
            assert case["kind"] == "settle" and name == "stack_settle", name
            assert (rows, cols) == (6, 7) and "rotated" not in case, name
            for c in range(cols):
                occupied = [r for r in range(rows) if board[r * cols + c]]
                if (len(occupied) == 3 and occupied[-1] < rows - 1
                        and occupied[-1] - occupied[0] > 2):
                    break
            else:
                pytest.fail("stack_settle needs three floating pieces with a gap in one column")
            actual, falls = settle(source)
            unpacked = board

        expected, expected_falls = compact(unpacked, rows, cols)
        compacted, compaction_falls = settle(grid(unpacked, rows, cols))
        assert case["settled"] == flatten(actual.tolist()) == expected, name
        assert case["moves"] == settle_moves(falls) == expected_falls, name
        assert flatten(compacted.tolist()) == expected, name
        assert settle_moves(compaction_falls) == expected_falls, name

    assert seen_reference_boards == reference_boards
    assert len(random_boards) == 10 and len(set(random_boards)) > 1


def check_mirror(case):
    rows, cols, interval = rules(case)
    assert (rows, cols, interval) == (7, 7, 4)
    display_actions = case["display_moves"]
    assert display_actions
    internal_actions = [cols - 1 - action for action in display_actions]
    assert case["internal_moves"] == internal_actions
    assert [mirror_action(cols, action) for action in display_actions] == internal_actions

    positions, *_ = reference_game(rows, cols, interval, internal_actions)
    display_boards = []
    display_settles = []
    state = TiltState(rows, cols, interval)
    for action, (board, _, falls) in zip(internal_actions, positions):
        reflected = [board[r * cols + c] for r in range(rows) for c in reversed(range(cols))]
        if falls is None:
            reflected_falls = None
        else:
            reflected_falls = [[fr, cols - 1 - fc, tr, cols - 1 - tc] for fr, fc, tr, tc in falls]
            reflected_falls.sort(key=lambda move: (move[1], -move[0]))
        display_boards.append(reflected)
        display_settles.append(reflected_falls)
        state = state.play(action)
        assert flatten(mirror_board(state.board).tolist()) == reflected
        if state.last_tilt is None:
            assert reflected_falls is None
        else:
            assert settle_moves(mirror_moves(cols, state.last_tilt)) == reflected_falls
    assert case["display_boards"] == display_boards
    assert case["display_settle"] == display_settles
    return tuple(internal_actions), any(display_settles)


def check_encode(cases):
    phases = defaultdict(set)
    movers = defaultdict(set)
    mirror_games = []
    has_mirrored_fall = has_live_full_column = has_finished_game = has_classic = False
    for case in cases:
        name = case["name"]
        if case["kind"] == "mirror":
            actions, has_fall = check_mirror(case)
            mirror_games.append(actions)
            has_mirrored_fall |= has_fall
            continue
        assert case["kind"] == "encode", name
        rows, cols, interval = rules(case)
        positions, board, ply, mover, outcome = reference_game(rows, cols, interval, case["moves"])
        until = interval - ply % interval if interval else 0
        planes = (
            [float(cell == mover) for cell in board]
            + [float(cell == -mover) for cell in board]
            + [until / 8] * (rows * cols)
            + [interval / 8] * (rows * cols)
        )
        mask = [int(outcome is None and cell == 0) for cell in board[:cols]]
        state = TiltState.from_moves(rows, cols, interval, case["moves"])
        assert case["to_move"] == state.to_move == mover, name
        assert case["plies_until_tilt"] == state.plies_until_tilt() == until, name
        actual_planes = [cell for plane in state.encode().tolist() for row in plane for cell in row]
        assert case["planes"] == actual_planes == planes, name
        assert case["legal_mask"] == state.legal_mask().tolist() == mask, name
        if (rows, cols) == (7, 7) and interval in (3, 4, 5):
            movers[interval].add(mover)
            if until == 1:
                phases[interval].add("before")
            if positions and positions[-1][2] is not None:
                phases[interval].add("after")
        has_classic |= (rows, cols, interval) == (6, 7, 0)
        has_live_full_column |= 0 in mask and 1 in mask
        has_finished_game |= outcome is not None

    assert has_classic and has_live_full_column and has_finished_game
    for interval in (3, 4, 5):
        assert movers[interval] == {-1, 1}, interval
        assert phases[interval] == {"before", "after"}, interval
    assert len(mirror_games) == len(set(mirror_games)) == 3
    assert has_mirrored_fall


def test_script_reproduces_committed_fixture_bytes_twice(tmp_path):
    from scripts.make_fixtures import make_encode, make_games, make_settle

    assert all(callable(make) for make in (make_games, make_settle, make_encode))
    committed = {name: (FIXTURES / name).read_bytes() for name in FILES}

    # Give the direct CLI an isolated copy of the installed package and output tree.
    env = os.environ.copy()
    user_base = tmp_path / "user"
    env["PYTHONUSERBASE"] = str(user_base)
    env.pop("PYTHONNOUSERSITE", None)
    site_packages = Path(sysconfig.get_path("purelib", "posix_user", vars={"userbase": str(user_base)}))
    shutil.copytree(ROOT / "tiltaz", site_packages / "tiltaz", ignore=shutil.ignore_patterns("__pycache__"))
    script = tmp_path / "repo" / "scripts" / "make_fixtures.py"
    script.parent.mkdir(parents=True)
    shutil.copy2(ROOT / "scripts" / script.name, script)
    output = script.parents[1] / "tests" / "fixtures"
    output.mkdir(parents=True)
    for _ in range(2):
        result = subprocess.run(
            [sys.executable, "scripts/make_fixtures.py"],
            cwd=script.parents[1], env=env, text=True, capture_output=True, timeout=20,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        for name, expected in committed.items():
            generated = (output / name).read_bytes()
            assert generated == expected, name
            formatted = json.dumps(json.loads(generated), sort_keys=True, indent=1).encode()
            assert generated in (formatted, formatted + b"\n"), name
            (output / name).unlink()


@pytest.mark.parametrize(
    ("filename", "check"),
    [("games.json", check_games), ("settle.json", check_settle), ("encode.json", check_encode)],
    ids=["games", "settle", "encode-and-mirror"],
)
def test_fixture_entries_replay_with_expected_results(filename, check):
    check(read_cases(filename))


@pytest.mark.parametrize(
    ("filename", "required"),
    [("games.json", set(GAME_CASES)), ("settle.json", {"tilt_cw_basic", "stack_settle"})],
)
def test_named_reference_cases_are_present_once(filename, required):
    counts = Counter(case["name"] for case in read_cases(filename))
    assert {name: counts[name] for name in required} == dict.fromkeys(required, 1)


def test_m0_referee_is_executable_and_reports_results_in_a_fake_tree(tmp_path):
    source = ROOT / "scripts" / "referee.sh"
    assert os.access(source, os.X_OK)
    repo = tmp_path / "repo"
    script = repo / "scripts" / source.name
    script.parent.mkdir(parents=True)
    shutil.copy2(source, script)
    milestone = repo / "tests" / "milestones" / "test_M0.py"
    milestone.parent.mkdir(parents=True)
    passing = "def test_example():\n    assert True\n"
    milestone.write_text(passing)
    interpreter = repo / ".venv" / "bin" / "python"
    interpreter.parent.mkdir(parents=True)
    interpreter.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} \"$@\"\n")
    interpreter.chmod(0o755)

    def result(name, cwd):
        run = subprocess.run(
            ["bash", str(script), name], cwd=cwd, capture_output=True, text=True, timeout=15,
        )
        return run.returncode, run.stdout.splitlines()[-1]

    assert result("M0", repo) == result("M0", tmp_path) == (0, "RESULT: PASS")
    assert result("M99", repo) == (1, "RESULT: FAIL (missing test)")
    assert result("M18b", repo) == (0, "RESULT: PASS")
    assert result("M18a", repo) == (1, "RESULT: FAIL (missing test)")
    milestone.write_text("def test_example():\n    assert False\n")
    assert result("M0", repo) == (1, "RESULT: FAIL (pytest)")
    milestone.write_text(passing)
    web_test = repo / "web" / "test" / "x.test.js"
    web_test.parent.mkdir(parents=True)
    web_test.write_text("throw new Error('intentional Node test failure');\n")
    assert result("M0", repo) == (1, "RESULT: FAIL (node)")
