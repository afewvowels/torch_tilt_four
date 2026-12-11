"""Run configuration: defaults, validation, TOML load/save (SPEC §2.4).

`validate_config` is the only place the validation rules live.
"""

from __future__ import annotations

import json
import math
import re
import tomllib
from pathlib import Path

from tiltaz import runio

RUN_NAME_RE = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"
# The only worker-name rule (CLI --worker, shard names, hub). No `_`, so a
# shard_id `<worker>_<uuid hex>` splits at its single `_`.
WORKER_RE = r"^[A-Za-z0-9][A-Za-z0-9-]{0,31}$"

# Every key except `run` (which has no default inside validate_config).
DEFAULTS = {
    "rows": 7,
    "cols": 7,
    "tilt_intervals": [4],
    "blocks": 6,
    "channels": 64,
    "sims_selfplay": 200,
    "c_puct": 1.5,
    "dirichlet_alpha": 1.0,
    "dirichlet_frac": 0.25,
    "leaf_batch": 8,
    "temp_moves": 8,
    "games_per_shard": 16,
    "batch_size": 256,
    "lr": 0.001,
    "weight_decay": 0.0001,
    "window_games": 10000,
    "min_buffer_games": 100,
    "steps_per_game": 2,
    "ckpt_every": 500,
    "seed": 0,
}

# Kept in step with tiltaz.game (MIN_SIZE, MAX_SIZE, MAX_INTERVAL), which comes in M1.
_MIN_SIZE = 4
_MAX_SIZE = 9
_MIN_INTERVAL = 2
_MAX_INTERVAL = 8

# key -> (lo, hi); None = unbounded on that side. Bounds are inclusive.
_INT_RULES = {
    "rows": (_MIN_SIZE, _MAX_SIZE),
    "cols": (_MIN_SIZE, _MAX_SIZE),
    "blocks": (1, None),
    "channels": (1, None),
    "sims_selfplay": (1, None),
    "leaf_batch": (1, None),
    "temp_moves": (0, None),
    "games_per_shard": (1, None),
    "batch_size": (1, None),
    "window_games": (1, None),
    "min_buffer_games": (1, None),
    "steps_per_game": (1, None),
    "ckpt_every": (1, None),
    "seed": (0, None),
}

# key -> (lo, lo_inclusive, hi); hi is always inclusive or None.
_FLOAT_RULES = {
    "c_puct": (0.0, False, None),
    "dirichlet_alpha": (0.0, False, None),
    "dirichlet_frac": (0.0, True, 1.0),
    "lr": (0.0, False, None),
    "weight_decay": (0.0, True, None),
}

_LIST_KEYS = {"tilt_intervals"}

assert set(_INT_RULES) | set(_FLOAT_RULES) | _LIST_KEYS == set(DEFAULTS)
_KNOWN_KEYS = {"run", *DEFAULTS}


def _check_int(key, v):
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"config key {key!r} must be an int, got {v!r}")
    lo, hi = _INT_RULES[key]
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        rng = f">= {lo}" if hi is None else f"in [{lo}, {hi}]"
        raise ValueError(f"config key {key!r} must be {rng}, got {v!r}")
    return v


def _check_float(key, v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"config key {key!r} must be a number, got {v!r}")
    try:
        f = float(v)
    except OverflowError as exc:
        raise ValueError(f"config key {key!r} must be finite") from exc
    if not math.isfinite(f):
        raise ValueError(f"config key {key!r} must be finite, got {v!r}")
    lo, lo_incl, hi = _FLOAT_RULES[key]
    if (f < lo) if lo_incl else (f <= lo):
        raise ValueError(f"config key {key!r} must be {'>=' if lo_incl else '>'} {lo}, got {v!r}")
    if hi is not None and f > hi:
        raise ValueError(f"config key {key!r} must be <= {hi}, got {v!r}")
    return f


def _check_tilt_intervals(v):
    key = "tilt_intervals"
    if not isinstance(v, list) or not v:
        raise ValueError(f"config key {key!r} must be a non-empty list of ints, got {v!r}")
    for x in v:
        if isinstance(x, bool) or not isinstance(x, int):
            raise ValueError(f"config key {key!r} must hold only ints, got {x!r}")
    if any(b <= a for a, b in zip(v, v[1:])):
        raise ValueError(f"config key {key!r} must be strictly ascending, got {v!r}")
    if v != [0] and any(not (_MIN_INTERVAL <= x <= _MAX_INTERVAL) for x in v):
        raise ValueError(
            f"config key {key!r} must be [0] or values in [{_MIN_INTERVAL}, {_MAX_INTERVAL}], got {v!r}"
        )
    return list(v)


def validate_config(d) -> dict:
    """Return a validated copy of `d`, with missing keys (except `run`) from DEFAULTS.

    Every failure is a ValueError whose message names the offending key.
    """
    if not isinstance(d, dict):
        raise ValueError(f"config must be a dict, got {type(d).__name__}")
    for key in d:
        if key not in _KNOWN_KEYS:
            raise ValueError(f"unknown config key {key!r}")
    if "run" not in d:
        raise ValueError("config key 'run' is missing")
    run = d["run"]
    if not isinstance(run, str) or re.fullmatch(RUN_NAME_RE, run) is None:
        raise ValueError(f"config key 'run' must be a string matching {RUN_NAME_RE}, got {run!r}")

    out = {"run": run}
    for key, default in DEFAULTS.items():
        v = d.get(key, default)
        if key in _INT_RULES:
            out[key] = _check_int(key, v)
        elif key in _FLOAT_RULES:
            out[key] = _check_float(key, v)
        else:
            out[key] = _check_tilt_intervals(v)

    if out["tilt_intervals"] != [0] and out["rows"] != out["cols"]:
        raise ValueError(
            f"config key 'tilt_intervals' ({out['tilt_intervals']}) needs a square board "
            f"(rows == cols), got rows={out['rows']}, cols={out['cols']}"
        )
    if out["min_buffer_games"] > out["window_games"]:
        raise ValueError(
            f"config key 'min_buffer_games' ({out['min_buffer_games']}) must be <= "
            f"'window_games' ({out['window_games']})"
        )
    return out


def load_config(path) -> dict:
    """Read a TOML config; `run` defaults to the file stem only if absent; validate."""
    path = Path(path)
    with open(path, "rb") as f:
        d = tomllib.load(f)
    if "run" not in d:
        d["run"] = path.stem
    return validate_config(d)


def _toml_value(key, v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, str):
        # A JSON string (ensure_ascii=False) is a valid TOML basic string.
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(key, x) for x in v) + "]"
    raise ValueError(f"config key {key!r} has an unsupported type {type(v).__name__}")


def save_config(cfg, path) -> None:
    """Validate `cfg` and write it as `key = value` TOML lines, atomically."""
    cfg = validate_config(cfg)
    lines = [f"{key} = {_toml_value(key, v)}" for key, v in cfg.items()]
    runio.atomic_write_bytes(Path(path), ("\n".join(lines) + "\n").encode("utf-8"))
