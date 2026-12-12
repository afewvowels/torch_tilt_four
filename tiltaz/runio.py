"""Storage helpers for run directories (SPEC §2.5).

Atomic writes go through a `.tmp_<basename>.<uuid4hex>` file in the same
directory, which is fsync'd and then `os.replace`d onto the target. Directory
scans must skip names for which `is_tmp(name)` is true.

Callers use these through the module (`from tiltaz import runio`), so tests can
patch `tiltaz.runio` to inject failures.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

TMP_PREFIX = ".tmp_"
_CHUNK = 1 << 20


def is_tmp(name) -> bool:
    """True if `name` (a basename or path) is an in-progress temp file."""
    return os.path.basename(os.fspath(name)).startswith(TMP_PREFIX)


def _tmp_path(path: Path) -> Path:
    return path.parent / f"{TMP_PREFIX}{path.name}.{uuid.uuid4().hex}"


def _fsync_dir(directory: Path) -> None:
    # Best effort: makes the rename/link durable on POSIX; not supported everywhere.
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _unlink_quiet(path: Path) -> None:
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def _write_tmp(path: Path, data: bytes) -> Path:
    """Write `data` to a fresh, fsync'd temp file next to `path`; return its path."""
    tmp = _tmp_path(path)
    f = open(tmp, "xb")
    try:
        with f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        _unlink_quiet(tmp)
        raise
    return tmp


def atomic_write_bytes(path, data: bytes) -> None:
    """Atomically replace `path` with `data` (tmp file + fsync + os.replace)."""
    path = Path(path)
    tmp = _write_tmp(path, bytes(data))
    try:
        os.replace(tmp, path)
    except BaseException:
        _unlink_quiet(tmp)
        raise
    _fsync_dir(path.parent)


def atomic_write_json(path, obj) -> None:
    """Atomically write `obj` as UTF-8 JSON (indent 2, trailing newline)."""
    text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
    atomic_write_bytes(path, text.encode("utf-8"))


def publish_no_replace(path, data: bytes) -> str:
    """Publish `data` at `path` without ever replacing an existing file.

    Returns "created" if this call created the file, "same" if the file already
    existed with identical bytes, "conflict" if it existed with different bytes.
    Uses os.link(tmp, path), which is atomic and fails if `path` exists.
    """
    path = Path(path)
    data = bytes(data)
    tmp = _write_tmp(path, data)
    try:
        try:
            os.link(tmp, path)
        except FileExistsError:
            existing = sha256_file(path)
            return "same" if existing == hashlib.sha256(data).hexdigest() else "conflict"
        _fsync_dir(path.parent)
        return "created"
    finally:
        _unlink_quiet(tmp)


def read_json(path, default=None):
    """Load JSON from `path`; return `default` if the file doesn't exist."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return default
    return json.loads(raw.decode("utf-8"))


def sha256_file(path) -> str:
    """Lowercase hex sha256 of a file's bytes."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(_CHUNK)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def ckpt_name(step: int) -> str:
    """Checkpoint basename for `step`, e.g. ckpt_name(1500) == "ckpt_0001500.pt"."""
    if isinstance(step, bool) or not isinstance(step, int) or step < 0:
        raise ValueError(f"step must be a non-negative int, got {step!r}")
    return f"ckpt_{step:07d}.pt"


_LATEST_KEYS = frozenset({"step", "file", "sha256", "rows", "cols"})
_SHA256_RE = re.compile(r"[0-9a-f]{64}")


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def validate_latest(obj, rows, cols) -> dict:
    """The only `latest.json` check (§2.5, M12); returns `obj` unchanged.

    ValueError unless `obj` is a dict with exactly the keys step, file,
    sha256, rows, cols; `step` an int >= 0 (not bool); `file ==
    ckpt_name(step)`; `sha256` 64 lowercase hex chars; `rows`/`cols` ints
    equal to the given ones.
    """
    if not isinstance(obj, dict):
        raise ValueError(f"latest.json must be an object, got {type(obj).__name__}")
    keys = set(obj)
    if keys != _LATEST_KEYS:
        missing = sorted(_LATEST_KEYS - keys)
        extra = sorted(map(str, keys - _LATEST_KEYS))
        raise ValueError(f"latest.json keys: missing {missing}, unexpected {extra}")
    step = obj["step"]
    if not _is_int(step) or step < 0:
        raise ValueError(f"latest.json step must be an int >= 0, got {step!r}")
    if obj["file"] != ckpt_name(step):
        raise ValueError(f"latest.json file {obj['file']!r} != {ckpt_name(step)!r}")
    sha = obj["sha256"]
    if not isinstance(sha, str) or _SHA256_RE.fullmatch(sha) is None:
        raise ValueError(f"latest.json sha256 must be 64 lowercase hex chars, got {sha!r}")
    for key, want in (("rows", rows), ("cols", cols)):
        got = obj[key]
        if not _is_int(got) or got != want:
            raise ValueError(f"latest.json {key} {got!r} != {want!r}")
    return obj


@dataclass(frozen=True)
class RunPaths:
    """Every path inside `runs/<run>/` (SPEC §2.5). Nothing is created on construction."""

    root: Path
    config: Path
    token: Path
    latest: Path
    ingested: Path
    train_log: Path
    stop: Path
    run_local_lock: Path
    logs_dir: Path
    ckpt_dir: Path
    games_dir: Path
    workers_dir: Path
    arena_dir: Path
    arena_results: Path
    arena_heldout: Path

    def ensure(self) -> "RunPaths":
        """Create the run's subdirectories (and the root) if missing; returns self."""
        for d in (self.ckpt_dir, self.games_dir, self.workers_dir, self.arena_dir, self.logs_dir):
            d.mkdir(parents=True, exist_ok=True)
        return self


def run_paths(run_dir) -> RunPaths:
    """The RunPaths for `run_dir`. Doesn't touch the filesystem."""
    root = Path(run_dir)
    arena_dir = root / "arena"
    return RunPaths(
        root=root,
        config=root / "config.toml",
        token=root / "token.txt",
        latest=root / "latest.json",
        ingested=root / "ingested.json",
        train_log=root / "train_log.csv",
        stop=root / "STOP",
        run_local_lock=root / "run_local.lock",
        logs_dir=root / "logs",
        ckpt_dir=root / "ckpt",
        games_dir=root / "games",
        workers_dir=root / "workers",
        arena_dir=arena_dir,
        arena_results=arena_dir / "results.json",
        arena_heldout=arena_dir / "heldout.json",
    )
