"""Unit tests for tiltaz.selfplay / tiltaz.farm (local) / runio.validate_latest
beyond the M12 grader: retry routing, extra shard rules, write_shard guards."""

import io
import json
import threading
from pathlib import Path

import numpy as np
import pytest

from tiltaz import runio
from tiltaz.config import save_config, validate_config
from tiltaz.farm import ChecksumError, HubError, LocalTransport
from tiltaz.mcts import StubEvaluator
from tiltaz.selfplay import (
    play_game,
    read_shard,
    validate_shard,
    worker_main,
    write_shard,
)


def _cfg(run="sp_t", **kw):
    base = {"run": run, "rows": 4, "cols": 4, "tilt_intervals": [2, 3], "blocks": 1,
            "channels": 8, "sims_selfplay": 6, "temp_moves": 2, "games_per_shard": 1,
            "leaf_batch": 2}
    base.update(kw)
    return validate_config(base)


def _games(cfg, seeds=((2, 1), (3, 2))):
    return [play_game(StubEvaluator(), (4, 4, te), cfg, np.random.default_rng(s))[0] for te, s in seeds]


def _shard(tmp_path, cfg):
    sid, path = write_shard(tmp_path, "w1", _games(cfg), {"run": cfg["run"], "ckpt_steps": [0, 0]})
    return read_shard(path)


def _run(fn, *args, timeout=60, **kwargs):
    out = {}

    def target():
        try:
            out["v"] = fn(*args, **kwargs)
        except BaseException as exc:
            out["e"] = exc

    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(timeout)
    assert not t.is_alive(), "worker_main hung"
    if "e" in out:
        raise out["e"]
    return out.get("v")


def test_validate_latest_returns_the_same_object():
    obj = {"step": 3, "file": "ckpt_0000003.pt", "sha256": "a" * 64, "rows": 7, "cols": 7}
    assert runio.validate_latest(obj, 7, 7) is obj


def test_validate_latest_rejects_bool_rows():
    obj = {"step": 3, "file": "ckpt_0000003.pt", "sha256": "a" * 64, "rows": True, "cols": 1}
    with pytest.raises(ValueError):
        runio.validate_latest(obj, 1, 1)


def test_play_game_draw_and_win_z_signs_follow_outcome():
    cfg = _cfg(tilt_intervals=[0], sims_selfplay=4)
    for seed in range(6):
        samples, record = play_game(StubEvaluator(), (4, 4, 0), cfg, np.random.default_rng(seed))
        z = samples["z"]
        if record["outcome"] == 0:
            assert np.all(z == 0)
        else:
            # P1 moves at even plies.
            want = np.array([1.0 if (t % 2 == 0) == (record["outcome"] == 1) else -1.0 for t in range(len(z))])
            np.testing.assert_array_equal(z, want)


def test_write_shard_rejects_meta_rows_disagreeing_with_games(tmp_path):
    cfg = _cfg()
    with pytest.raises(ValueError):
        write_shard(tmp_path, "w1", _games(cfg), {"run": "sp_t", "rows": 5, "ckpt_steps": [0, 0]})
    assert not list(tmp_path.iterdir())


def test_write_shard_rejects_empty_list(tmp_path):
    with pytest.raises(ValueError):
        write_shard(tmp_path, "w1", [], {"run": "sp_t", "ckpt_steps": []})


@pytest.mark.parametrize("edit", ["extra_meta_key", "shard_id_other_worker", "n_games_bool",
                                  "ckpt_steps_short", "run_other",
                                  "pi_nan", "missing_array"])
def test_validate_shard_extra_rules(tmp_path, edit):
    cfg = _cfg()
    arrays, meta = _shard(tmp_path, cfg)
    validate_shard(arrays, meta, cfg)
    arrays = {k: v.copy() for k, v in arrays.items()}
    meta = json.loads(json.dumps(meta))
    if edit == "extra_meta_key":
        meta["extra"] = 1
    elif edit == "shard_id_other_worker":
        meta["shard_id"] = "w2_" + meta["shard_id"].split("_", 1)[1]
    elif edit == "n_games_bool":
        meta["n_games"] = True
    elif edit == "ckpt_steps_short":
        meta["ckpt_steps"] = [0]
    elif edit == "run_other":
        meta["run"] = "other"
    elif edit == "pi_nan":
        arrays["pi"][0][0] = np.nan
    elif edit == "missing_array":
        del arrays["z"]
    with pytest.raises(ValueError):
        validate_shard(arrays, meta, cfg)


def test_read_shard_rejects_a_bare_npy(tmp_path):
    p = tmp_path / "x.npz"
    buf = io.BytesIO()
    np.save(buf, np.zeros(3))
    p.write_bytes(buf.getvalue())
    with pytest.raises(ValueError):
        read_shard(p)


def test_read_shard_missing_file_is_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_shard(tmp_path / "nope.npz")


def _run_dir(tmp_path, cfg):
    d = tmp_path / cfg["run"]
    (d / "ckpt").mkdir(parents=True)
    save_config(cfg, d / "config.toml")
    return d


def test_worker_main_refuses_run_dir_name_mismatch(tmp_path):
    cfg = _cfg(run="sp_a")
    d = tmp_path / "sp_b"
    d.mkdir()
    with pytest.raises(ValueError):
        worker_main(object(), d, "w1", cfg, max_shards=1)


def test_worker_main_retries_checksum_error_then_takes_newer_pointer(tmp_path):
    """A permanently bad checkpoint is superseded by a newer latest() after a retry."""
    import torch

    from tiltaz.model import make_net, save_checkpoint

    cfg = _cfg(run="sp_r", tilt_intervals=[3])
    d = _run_dir(tmp_path, cfg)
    net = make_net(cfg)
    opt = torch.optim.Adam(net.parameters())
    save_checkpoint(d / "ckpt" / runio.ckpt_name(2), net, opt, 2, cfg)
    good = {"step": 2, "file": runio.ckpt_name(2), "sha256": runio.sha256_file(d / "ckpt" / runio.ckpt_name(2)),
            "rows": 4, "cols": 4}
    bad = {"step": 1, "file": runio.ckpt_name(1), "sha256": "0" * 64, "rows": 4, "cols": 4}

    class T:
        def __init__(self):
            self.inner = LocalTransport(d)
            self.fetches = []
            self.latest_calls = 0
            self.pushes = 0

        def latest(self):
            self.latest_calls += 1
            return bad if self.latest_calls == 1 else good

        def fetch_checkpoint(self, info):
            self.fetches.append(info["step"])
            if info["step"] == 1:
                raise ChecksumError("bad")
            return self.inner.fetch_checkpoint(info)

        def push_shard(self, local, sid):
            self.pushes += 1
            if self.pushes == 1:
                raise HubError("transient")
            arrays, meta = read_shard(local)
            validate_shard(arrays, meta, cfg)
            self.meta = meta
            return "accepted"

    t = T()
    outbox = d / "workers" / "w1" / "outbox"
    _run(worker_main, t, d, "w1", cfg, outbox=outbox, seed=0, max_shards=1, retry_wait=0.01)
    assert t.fetches == [1, 2]
    assert t.pushes == 2, "a HubError push is retried"
    assert t.meta["ckpt_steps"] == [2]
    assert not list(outbox.glob("*.npz"))


def test_local_transport_fetch_missing_checkpoint_propagates(tmp_path):
    cfg = _cfg(run="sp_m")
    d = _run_dir(tmp_path, cfg)
    info = {"step": 4, "file": runio.ckpt_name(4), "sha256": "a" * 64, "rows": 4, "cols": 4}
    with pytest.raises(FileNotFoundError):
        LocalTransport(d).fetch_checkpoint(info)
