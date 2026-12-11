"""Unit tests for scripts/make_fixtures.py (M4a).

The milestone grader (tests/milestones/test_M4a.py) replays every fixture
through tiltaz.game; these tests pin the generator side: determinism, the
committed document format, and the required case inventory. They never write
to tests/fixtures/ -- the committed files are compared against freshly
generated documents in memory.
"""

import json
from collections import Counter
from pathlib import Path

from scripts.make_fixtures import (
    NAMED_GAMES,
    TILT_BOARDS,
    _document_bytes,
    make_encode,
    make_games,
    make_settle,
)

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures"
MAKERS = (("games.json", make_games), ("settle.json", make_settle),
          ("encode.json", make_encode))


def test_makers_are_deterministic():
    for _name, make in MAKERS:
        first, second = make(), make()
        assert _document_bytes(first) == _document_bytes(second)


def test_document_format_is_sorted_indent_one_with_newline():
    for name, make in MAKERS:
        data = _document_bytes(make())
        expected = (json.dumps(json.loads(data), sort_keys=True, indent=1) + "\n").encode()
        assert data == expected, name


def test_committed_files_match_the_generators():
    for name, make in MAKERS:
        path = FIXTURES / name
        assert path.is_file(), f"missing committed fixture {path}"
        committed = json.loads(path.read_bytes())
        assert committed == make(), name


def test_games_inventory():
    cases = make_games()
    names = [case["name"] for case in cases]
    assert len(names) == len(set(names))
    # R2-R6 by name, exactly once each.
    counts = Counter(names)
    for name in NAMED_GAMES:
        assert counts[name] == 1, name
    # Ten random full games per preset, all starting from the empty board.
    presets = Counter((case["rows"], case["cols"], case["tilt_every"])
                      for case in cases if case["start_board"] is None)
    assert presets == {(4, 4, 2): 10, (6, 7, 0): 10, (7, 7, 3): 10,
                       (7, 7, 4): 10, (7, 7, 5): 10}
    for case in cases:
        assert case["moves"] and len(case["boards"]) == len(case["moves"])
        assert len(case["outcomes"]) == len(case["moves"])
        assert len(case["tilted"]) == len(case["moves"])
        assert len(case["last_tilts"]) == len(case["moves"])
        assert case["outcomes"][-1] is not None  # every game finishes
        for i, tilted in enumerate(case["tilted"]):
            assert tilted is (case["last_tilts"][i] is not None)


def test_settle_inventory():
    cases = make_settle()
    names = [case["name"] for case in cases]
    assert len(names) == len(set(names))
    counts = Counter(names)
    assert counts["tilt_cw_basic"] == 1
    assert counts["stack_settle"] == 1
    # R1 plus the post-drop tilts of R3-R5.
    for name in TILT_BOARDS:
        assert counts[name] == 1, name
    kinds = Counter(case["kind"] for case in cases)
    assert kinds["settle"] == 1  # stack_settle only
    randoms = [case for case in cases if case["name"].startswith("random_tilt_")]
    assert len(randoms) == 10
    boards = {tuple(case["board"]) for case in randoms}
    assert len(boards) == 10  # all distinct
    for case in randoms:
        assert (case["rows"], case["cols"]) == (7, 7)
        assert "rotated" in case
    for case in cases:
        if case["kind"] == "tilt":
            assert case["rows"] == case["cols"]
            assert len(case["board"]) == case["rows"] * case["cols"]
            assert len(case["rotated"]) == len(case["board"])
            assert len(case["settled"]) == len(case["board"])
        else:
            assert "rotated" not in case  # settle-only entry


def test_encode_inventory():
    cases = make_encode()
    kinds = Counter(case["kind"] for case in cases)
    assert kinds["encode"] == 9
    assert kinds["mirror"] == 3
    names = {case["name"] for case in cases}
    assert {"classic_opening", "full_column", "classic_finish"} <= names
    for interval in (3, 4, 5):
        assert f"tilt{interval}_before" in names
        assert f"tilt{interval}_after" in names
    for case in cases:
        assert case["kind"] in ("encode", "mirror")  # tests dispatch on kind
        rows, cols = case["rows"], case["cols"]
        if case["kind"] == "encode":
            assert len(case["planes"]) == 4 * rows * cols
            assert len(case["legal_mask"]) == cols
            flat = _planes(case)
            assert set(flat[0] + flat[1]) <= {0.0, 1.0}  # the piece planes
            assert set(flat[2]) == {case["plies_until_tilt"] / 8}
            assert set(flat[3]) == {case["tilt_every"] / 8}
        else:
            assert (rows, cols, case["tilt_every"]) == (7, 7, 4)
            assert case["display_moves"] and case["internal_moves"]
            assert case["internal_moves"] == [cols - 1 - a for a in case["display_moves"]]
            assert len(case["display_boards"]) == len(case["display_moves"])
            assert len(case["display_settle"]) == len(case["display_moves"])
            for board in case["display_boards"]:
                assert len(board) == rows * cols


def _planes(case):
    flat = case["planes"]
    size = case["rows"] * case["cols"]
    return [flat[i * size:(i + 1) * size] for i in range(4)]
