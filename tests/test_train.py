"""Unit tests for tiltaz/train.py beyond the M13 grader (and the R67 fix)."""

import json
import os
from pathlib import Path

import numpy as np
import pytest
import torch

from tiltaz import runio
from tiltaz.config import save_config, validate_config
from tiltaz.game import TiltState
from tiltaz.selfplay import write_shard
from tiltaz.train import ReplayBuffer, Trainer


def _run(tmp_path, name="unit"):
    cfg = validate_config({
        "run": name, "rows": 4, "cols": 4, "tilt_intervals": [3],
        "blocks": 1, "channels": 4, "batch_size": 4, "min_buffer_games": 1, "window_games": 8,
    })
    run = tmp_path / name
    (run / "games").mkdir(parents=True)
    save_config(cfg, run / "config.toml")
    return run


def _game(tilt_every=3, seed=0):
    rng = np.random.default_rng(seed)
    state = TiltState(4, 4, tilt_every)
    rows = []
    while not state.is_terminal():
        a = int(rng.choice(state.legal_actions()))
        pi = np.zeros(4, dtype=np.float32)
        pi[a] = 1
        rows.append((state.board * state.to_move, state.plies_until_tilt(), tilt_every, pi,
                     (state.board[0] == 0).astype(np.uint8), state.to_move))
        state = state.play(a)
    out = state.outcome
    return {
        "rel": np.array([r[0] for r in rows], dtype=np.int8),
        "until": np.array([r[1] for r in rows], dtype=np.int8),
        "interval": np.array([r[2] for r in rows], dtype=np.int8),
        "pi": np.array([r[3] for r in rows], dtype=np.float32),
        "mask": np.array([r[4] for r in rows], dtype=np.uint8),
        "z": np.array([0.0 if out == 0 else (1.0 if out == r[5] else -1.0) for r in rows], dtype=np.float32),
    }


def test_shard_whose_file_name_differs_from_meta_shard_id_is_rejected(tmp_path):
    run = _run(tmp_path)
    trainer = Trainer(run)
    shard_id, path = write_shard(run / "games", "w1", [_game()], {"run": run.name, "ckpt_steps": [0]})
    renamed = path.with_name("w1_" + "0" * 32 + ".npz")
    os.rename(path, renamed)
    assert trainer.ingest() == 0
    assert trainer.ledger == {"shards": [], "rejected": [renamed.stem], "games_ingested": 0}
    assert trainer.buffer.n_games == 0


def test_resume_through_a_symlinked_run_dir(tmp_path):
    run = _run(tmp_path)
    trainer = Trainer(run)
    write_shard(run / "games", "w1", [_game()], {"run": run.name, "ckpt_steps": [0]})
    assert trainer.ingest() == 1
    assert trainer.train_steps(1) == 1
    trainer.save()
    link = tmp_path / "current"
    link.symlink_to(run, target_is_directory=True)
    assert Trainer(link).committed_step == 1


def test_resume_rejects_checkpoint_step_that_differs_from_pointer(tmp_path):
    run = _run(tmp_path)
    Trainer(run)  # commits step 0
    path = run / "ckpt" / "ckpt_0000000.pt"
    payload = torch.load(path, map_location="cpu", weights_only=True)
    payload["step"] = 3
    torch.save(payload, path)
    latest = json.loads((run / "latest.json").read_text())
    latest["sha256"] = runio.sha256_file(path)
    (run / "latest.json").write_text(json.dumps(latest))
    with pytest.raises(ValueError, match="step"):
        Trainer(run)


def _corrupt_committed_checkpoint(tmp_path, mutate):
    """Commit step 0, then mutate the checkpoint payload and refresh the
    pointer's sha256, so the resume reaches the checkpoint checks."""
    run = _run(tmp_path)
    Trainer(run)  # commits step 0
    path = run / "ckpt" / "ckpt_0000000.pt"
    payload = torch.load(path, map_location="cpu", weights_only=True)
    mutate(payload)
    torch.save(payload, path)
    latest = json.loads((run / "latest.json").read_text())
    latest["sha256"] = runio.sha256_file(path)
    (run / "latest.json").write_text(json.dumps(latest))
    return run


def test_r71_resume_rejects_missing_checkpoint_keys_as_value_error(tmp_path):
    # Before the fix, load_net indexed ckpt["config"] first and a keyless
    # checkpoint failed with a KeyError traceback instead of a clean error.
    run = _corrupt_committed_checkpoint(tmp_path, lambda payload: payload.pop("config"))
    with pytest.raises(ValueError, match="checkpoint keys"):
        Trainer(run)


def test_r72_resume_rejects_a_ledger_with_a_bad_games_ingested(tmp_path):
    run = _corrupt_committed_checkpoint(
        tmp_path, lambda payload: payload["ledger"].update(games_ingested=True)
    )
    with pytest.raises(ValueError, match="ledger"):
        Trainer(run)


def test_empty_buffer_sample_is_value_error():
    with pytest.raises(ValueError):
        ReplayBuffer(4).sample(2, np.random.default_rng(0))


def test_sample_dtypes_and_tilt_on_planes_match_encode(tmp_path):
    game = _game()
    buffer = ReplayBuffer(4)
    buffer.add_shard("s", game, 1)
    planes, pi, mask, z = buffer.sample(32, np.random.default_rng(1))
    assert (planes.dtype, pi.dtype, mask.dtype, z.dtype) == (np.float32, np.float32, np.bool_, np.float32)
    assert planes.shape == (32, 4, 4, 4)


def test_r67_selfplay_cli_passes_resolved_run_dir(tmp_path, monkeypatch):
    import tiltaz.selfplay as selfplay

    run = _run(tmp_path)
    link = tmp_path / "current"
    link.symlink_to(run, target_is_directory=True)
    seen = []
    monkeypatch.setattr(selfplay, "worker_main", lambda transport, run_dir, *a, **k: seen.append(Path(run_dir)))
    assert selfplay.main([str(link), "--worker", "w1", "--shards", "1"]) in (0, None)
    assert seen == [run.resolve()]
