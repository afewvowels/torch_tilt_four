"""Unit tests for tiltaz.config (SPEC §2.4, M0 acceptance checks)."""

import shutil
from pathlib import Path

import pytest

from tiltaz import config
from tiltaz.config import DEFAULTS, load_config, save_config, validate_config

REPO = Path(__file__).resolve().parent.parent
CONFIGS = REPO / "configs"

SMALL = dict(blocks=2, channels=32, sims_selfplay=64, batch_size=128,
             window_games=2000, min_buffer_games=20, ckpt_every=200)
EXPECTED = {
    "c4_4x5": dict(rows=4, cols=5, tilt_intervals=[0], **SMALL),
    "tilt_4x4": dict(rows=4, cols=4, tilt_intervals=[3], **SMALL),
    "farm_4x4": dict(rows=4, cols=4, tilt_intervals=[3], **SMALL),
    "c4_6x7": dict(rows=6, cols=7, tilt_intervals=[0]),
    # M10 replaced the offered set per DECISIONS.md ("default tilt interval 6;
    # offered set [4, 6, 8]"); M0 pinned [4]. Updated in M11, which found the
    # stale pin failing (M10 was tests: none, so no test-writer refreshed it).
    "tilt_7x7": dict(rows=7, cols=7, tilt_intervals=[4, 6, 8]),
}


def test_defaults_exact():
    assert DEFAULTS == {
        "rows": 7, "cols": 7, "tilt_intervals": [4], "blocks": 6, "channels": 64,
        "sims_selfplay": 200, "c_puct": 1.5, "dirichlet_alpha": 1.0, "dirichlet_frac": 0.25,
        "leaf_batch": 8, "temp_moves": 8, "games_per_shard": 16, "batch_size": 256,
        "lr": 0.001, "weight_decay": 0.0001, "window_games": 10000, "min_buffer_games": 100,
        "steps_per_game": 2, "ckpt_every": 500, "seed": 0,
    }
    assert config.RUN_NAME_RE == r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"
    assert config.WORKER_RE == r"^[A-Za-z0-9][A-Za-z0-9-]{0,31}$"


@pytest.mark.parametrize("stem", sorted(EXPECTED))
def test_committed_configs(stem):
    cfg = load_config(CONFIGS / f"{stem}.toml")
    want = {**DEFAULTS, "run": stem, **EXPECTED[stem]}
    assert cfg == want
    assert all(type(cfg[k]) is type(want[k]) for k in want)


def test_five_m0_configs_committed():
    # Later milestones add presets (c4_4x5_t<k>, levels_<preset>), so check a subset (R3 / M0).
    assert set(EXPECTED) <= {p.stem for p in CONFIGS.glob("*.toml")}


def test_validate_minimal_and_run_required():
    assert validate_config({"run": "x"}) == {**DEFAULTS, "run": "x"}
    with pytest.raises(ValueError, match="run"):
        validate_config({})


def test_defaults_lists_are_copied():
    cfg = validate_config({"run": "x"})
    cfg["tilt_intervals"].append(5)
    assert DEFAULTS["tilt_intervals"] == [4]


def test_int_given_for_float_is_stored_as_float():
    cfg = validate_config({"run": "x", "c_puct": 2, "weight_decay": 0})
    assert cfg["c_puct"] == 2.0 and type(cfg["c_puct"]) is float
    assert type(cfg["weight_decay"]) is float


BAD = [
    ({"bogus": 1}, "bogus"),
    ({"sims_selfplay": 0}, "sims_selfplay"),
    ({"rows": 3}, "rows"),
    ({"cols": 10}, "cols"),
    ({"rows": True}, "rows"),
    ({"lr": float("nan")}, "lr"),
    ({"lr": float("inf")}, "lr"),
    ({"lr": 0.0}, "lr"),
    ({"c_puct": 0}, "c_puct"),
    ({"dirichlet_alpha": -1.0}, "dirichlet_alpha"),
    ({"weight_decay": -0.1}, "weight_decay"),
    ({"dirichlet_frac": 1.5}, "dirichlet_frac"),
    ({"dirichlet_frac": -0.1}, "dirichlet_frac"),
    ({"temp_moves": -1}, "temp_moves"),
    ({"seed": -1}, "seed"),
    ({"blocks": 2.0}, "blocks"),
    ({"tilt_intervals": []}, "tilt_intervals"),
    ({"tilt_intervals": [1]}, "tilt_intervals"),
    ({"tilt_intervals": [9]}, "tilt_intervals"),
    ({"tilt_intervals": [4, 3]}, "tilt_intervals"),
    ({"tilt_intervals": [3, 3]}, "tilt_intervals"),
    ({"tilt_intervals": [0, 4]}, "tilt_intervals"),
    ({"tilt_intervals": "4"}, "tilt_intervals"),
    ({"tilt_intervals": 4}, "tilt_intervals"),
    ({"tilt_intervals": [True]}, "tilt_intervals"),
    ({"tilt_intervals": [4.0]}, "tilt_intervals"),
    ({"tilt_intervals": [4], "rows": 6, "cols": 7}, "tilt_intervals"),
    ({"min_buffer_games": 100, "window_games": 50}, "min_buffer_games"),
    ({"run": "../x"}, "run"),
    ({"run": "a/b"}, "run"),
    ({"run": ""}, "run"),
    ({"run": "_x"}, "run"),
    ({"run": 5}, "run"),
]


@pytest.mark.parametrize("patch,key", BAD, ids=[repr(p) for p, _ in BAD])
def test_invalid_raises_naming_key(patch, key):
    d = {"run": "x", **patch}
    with pytest.raises(ValueError, match=key):
        validate_config(d)


def test_non_dict_raises():
    with pytest.raises(ValueError):
        validate_config(["run"])


def test_tilt_off_on_non_square_is_valid():
    cfg = validate_config({"run": "x", "rows": 6, "cols": 7, "tilt_intervals": [0]})
    assert cfg["tilt_intervals"] == [0]


def test_valid_interval_sets():
    for iv in ([2], [8], [2, 3, 8], [3, 4, 5]):
        assert validate_config({"run": "x", "tilt_intervals": iv})["tilt_intervals"] == iv


def test_load_config_bad_toml_values(tmp_path):
    for text, key in [("rows = true\n", "rows"), ('tilt_intervals = "4"\n', "tilt_intervals"),
                      ("lr = nan\n", "lr"), ("tilt_intervals = [true]\n", "tilt_intervals")]:
        p = tmp_path / "bad.toml"
        p.write_text(text)
        with pytest.raises(ValueError, match=key):
            load_config(p)


def test_save_load_roundtrip(tmp_path):
    cfg = validate_config({"run": "rt", "tilt_intervals": [3, 4, 5], "lr": 0.0003,
                           "dirichlet_frac": 0.0, "seed": 7})
    p = tmp_path / "rt.toml"
    save_config(cfg, p)
    assert load_config(p) == cfg
    assert "tilt_intervals = [3, 4, 5]" in p.read_text()
    assert [x.name for x in tmp_path.iterdir()] == ["rt.toml"]


def test_save_rejects_invalid(tmp_path):
    with pytest.raises(ValueError, match="rows"):
        save_config({"run": "x", "rows": 3}, tmp_path / "x.toml")
    assert not (tmp_path / "x.toml").exists()


def test_run_name_from_stem_only_if_absent(tmp_path):
    other = tmp_path / "other.toml"
    shutil.copy(CONFIGS / "tilt_4x4.toml", other)
    cfg = load_config(other)
    assert cfg["run"] == "other"

    saved = tmp_path / "runs" / "other" / "config.toml"
    saved.parent.mkdir(parents=True)
    save_config(cfg, saved)
    assert load_config(saved)["run"] == "other"

    third = tmp_path / "runs" / "third" / "config.toml"
    third.parent.mkdir(parents=True)
    shutil.move(saved, third)
    assert load_config(third)["run"] == "other"
    assert load_config(third) == cfg
