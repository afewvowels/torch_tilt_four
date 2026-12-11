"""Unit tests for tiltaz.runio (SPEC §2.5, M0 acceptance checks)."""

import dataclasses
import hashlib
import threading
from pathlib import Path

import pytest

from tiltaz import runio


def _leftovers(d):
    return [p.name for p in Path(d).iterdir() if runio.is_tmp(p.name)]


def test_atomic_write_json_roundtrip(tmp_path):
    p = tmp_path / "x.json"
    obj = {"a": [1, 2, 3], "b": "ü", "c": None, "d": 1.5}
    runio.atomic_write_json(p, obj)
    assert runio.read_json(p) == obj
    runio.atomic_write_json(p, {"a": 2})
    assert runio.read_json(p) == {"a": 2}
    assert _leftovers(tmp_path) == []
    assert [x.name for x in tmp_path.iterdir()] == ["x.json"]


def test_atomic_write_bytes(tmp_path):
    p = tmp_path / "b.bin"
    runio.atomic_write_bytes(p, b"\x00\x01")
    assert p.read_bytes() == b"\x00\x01"
    runio.atomic_write_bytes(str(p), bytearray(b"zz"))
    assert p.read_bytes() == b"zz"
    assert _leftovers(tmp_path) == []


def test_atomic_write_failure_cleans_tmp(tmp_path, monkeypatch):
    p = tmp_path / "f.json"
    runio.atomic_write_json(p, {"old": 1})

    def boom(*a, **k):
        raise OSError("replace failed")

    monkeypatch.setattr(runio.os, "replace", boom)
    with pytest.raises(OSError):
        runio.atomic_write_json(p, {"new": 1})
    assert runio.read_json(p) == {"old": 1}
    assert _leftovers(tmp_path) == []


def test_read_json_default(tmp_path):
    assert runio.read_json(tmp_path / "missing.json") is None
    assert runio.read_json(tmp_path / "missing.json", default={"k": 1}) == {"k": 1}


def test_is_tmp():
    assert runio.is_tmp(".tmp_x.json.ab12")
    assert not runio.is_tmp("x.json")
    assert runio.is_tmp(Path("/a/b/.tmp_y.npz.ff"))
    assert not runio.is_tmp("/a/.tmp_dir/x.json")


def test_publish_no_replace(tmp_path):
    p = tmp_path / "s.npz"
    assert runio.publish_no_replace(p, b"one") == "created"
    assert runio.publish_no_replace(p, b"one") == "same"
    assert runio.publish_no_replace(p, b"two") == "conflict"
    assert p.read_bytes() == b"one"
    assert _leftovers(tmp_path) == []


def test_publish_no_replace_concurrent(tmp_path):
    p = tmp_path / "race.bin"
    n = 8
    barrier = threading.Barrier(n)
    results = [None] * n

    def worker(i):
        barrier.wait()
        results[i] = runio.publish_no_replace(p, f"payload-{i}".encode())

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("created") == 1
    assert results.count("conflict") == n - 1
    winner = results.index("created")
    assert p.read_bytes() == f"payload-{winner}".encode()
    assert [x.name for x in tmp_path.iterdir()] == ["race.bin"]


def test_ckpt_name():
    assert runio.ckpt_name(1500) == "ckpt_0001500.pt"
    assert runio.ckpt_name(0) == "ckpt_0000000.pt"
    for bad in (-1, True, 1.0, "5"):
        with pytest.raises(ValueError):
            runio.ckpt_name(bad)


def test_sha256_file(tmp_path):
    p = tmp_path / "h.bin"
    data = bytes(range(256)) * 9000  # > 1 chunk
    p.write_bytes(data)
    assert runio.sha256_file(p) == hashlib.sha256(data).hexdigest()


FIELDS = ["root", "config", "token", "latest", "ingested", "train_log", "stop",
          "run_local_lock", "logs_dir", "ckpt_dir", "games_dir", "workers_dir",
          "arena_dir", "arena_results", "arena_heldout"]


def test_run_paths(tmp_path):
    root = tmp_path / "runs" / "r1"
    rp = runio.run_paths(root)
    assert [f.name for f in dataclasses.fields(rp)] == FIELDS
    assert rp.root == root
    assert rp.config == root / "config.toml"
    assert rp.token == root / "token.txt"
    assert rp.latest == root / "latest.json"
    assert rp.ingested == root / "ingested.json"
    assert rp.train_log == root / "train_log.csv"
    assert rp.stop == root / "STOP"
    assert rp.run_local_lock == root / "run_local.lock"
    assert rp.logs_dir == root / "logs"
    assert rp.ckpt_dir == root / "ckpt"
    assert rp.games_dir == root / "games"
    assert rp.workers_dir == root / "workers"
    assert rp.arena_dir == root / "arena"
    assert rp.arena_results == root / "arena" / "results.json"
    assert rp.arena_heldout == root / "arena" / "heldout.json"
    assert not (tmp_path / "runs").exists()

    assert rp.ensure() is rp
    for d in (rp.ckpt_dir, rp.games_dir, rp.workers_dir, rp.arena_dir, rp.logs_dir):
        assert d.is_dir()
    assert sorted(p.name for p in root.iterdir()) == ["arena", "ckpt", "games", "logs", "workers"]
    rp.ensure()  # idempotent
