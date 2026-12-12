"""Train a policy/value network on self-play shards (SPEC M13; adapted from
Hex M9, `hexaz/train.py`).

Storage protocol (§2.5):
- **Commit point:** `latest.json`. `save()` writes the checkpoint
  (`ckpt/ckpt_<step>.pt`, through `model.save_checkpoint` →
  `runio.atomic_write_bytes`), then `latest.json`, then the human-readable
  `ingested.json` mirror. The ledger (ingested shard ids in order, rejected
  ids, games ingested) lives inside the checkpoint, so it commits together
  with the weights.
- **Resume:** `latest.json` is parsed and checked with `runio.validate_latest`
  before any checkpoint is read; then the sha256, the exact checkpoint key
  set, and `rows`/`cols`/`tilt_intervals` against the config are checked.
  Any failure is fatal (an exception; the CLI exits 1) and leaves every file
  untouched. Only a MISSING `latest.json` means a fresh run.
- **After a valid resume:** the replay window is rebuilt from the ledger
  (newest shards back to `window_games`, re-added oldest to newest);
  checkpoints newer than the committed step are deleted (orphans of a crash
  between checkpoint and pointer), `train_log.csv` rows past the committed
  step are dropped, and `ingested.json` is rewritten from the ledger.
- **Ingest:** every new `games/*.npz` (not tmp, not yet in the ledger),
  oldest mtime first (ties by id), goes `read_shard` → `validate_shard` on the
  raw arrays → buffer. A `ValueError` from either puts the id in `rejected`,
  which is never read again, also after a resume.
"""

from __future__ import annotations

import argparse
import csv
import logging
import re
import time
from pathlib import Path

import numpy as np
import torch
from torch.nn import functional as F

from tiltaz import runio
from tiltaz.config import load_config, save_config
from tiltaz.game import augment_mirror, encode_arrays
from tiltaz.model import load_net, make_net, save_checkpoint
from tiltaz.selfplay import read_shard, validate_shard

_LOG = logging.getLogger(__name__)
_LOG_FIELDS = ("step", "policy_loss", "value_loss", "games_ingested", "unix_time")
_CHECKPOINT_NAME = re.compile(r"ckpt_(\d+)\.pt")
_CKPT_KEYS = frozenset({"model", "optimizer", "step", "config", "rows", "cols", "tilt_intervals", "ledger"})
_LEDGER_KEYS = frozenset({"shards", "rejected", "games_ingested"})
# Sentinel for runio.read_json: a missing latest.json (fresh run) versus a
# present one whose content is JSON null (invalid pointer, R63).
_MISSING = object()

TRAIN_CHUNK = 16


class ReplayBuffer:
    """A game-bounded window of whole shards with position-uniform sampling.

    Each shard keeps its six raw §2.5 arrays (`rel`, `until`, `interval`,
    `pi`, `mask`, `z`); planes are built with `encode_arrays` at sample time.
    """

    def __init__(self, window_games):
        self.window_games = window_games
        self.n_games = 0
        self.n_positions = 0
        self._shards = []

    def add_shard(self, shard_id, arrays, n_games):
        """Append a shard; evict whole oldest shards while over the window
        (the newest shard is always kept, even if it alone is over)."""
        self._shards.append((shard_id, arrays, n_games))
        self.n_games += n_games
        self.n_positions += len(arrays["z"])
        while self.n_games > self.window_games and len(self._shards) > 1:
            _, evicted, games = self._shards.pop(0)
            self.n_games -= games
            self.n_positions -= len(evicted["z"])

    def sample(self, batch_size, rng):
        """`batch_size` positions drawn uniformly with replacement.

        Returns `(planes float32 [B,4,R,C], pi float32 [B,C], mask bool [B,C],
        z float32 [B])`. Each sample whose `interval == 0` (tilt off) is
        mirrored with `augment_mirror` with probability 0.5; tilt-on samples
        are never mirrored (that would turn a CW game into a CCW one).
        """
        if self.n_positions == 0:
            raise ValueError("cannot sample from an empty replay buffer")
        ends = np.cumsum([len(arrays["z"]) for _, arrays, _ in self._shards])
        positions = rng.integers(self.n_positions, size=batch_size)
        coins = rng.random(batch_size) < 0.5
        shard_index = np.searchsorted(ends, positions, side="right")
        offsets = np.concatenate(([0], ends[:-1]))

        gathered = {key: [] for key in ("rel", "until", "interval", "pi", "mask", "z")}
        for position, index in zip(positions, shard_index):
            arrays = self._shards[index][1]
            row = position - offsets[index]
            for key, column in gathered.items():
                column.append(arrays[key][row])
        stacked = {key: np.stack(column) for key, column in gathered.items()}

        planes = encode_arrays(stacked["rel"], stacked["until"], stacked["interval"])
        pi = stacked["pi"].astype(np.float32)
        mask = stacked["mask"].astype(bool)
        z = stacked["z"].astype(np.float32)
        for k in np.flatnonzero(coins & (stacked["interval"] == 0)):
            planes[k], pi[k], mask[k] = augment_mirror(planes[k], pi[k], mask[k])
        return planes, pi, mask, z


def policy_value_loss(logits, value, pi, mask, z):
    """Masked policy cross-entropy plus value MSE; returns (total, policy, value).

    Illegal columns (`mask` False) are filled with -1e9 before the
    log-softmax, so they get no probability mass.
    """
    masked_logits = logits.masked_fill(~mask, -1e9)
    policy_loss = -(pi * F.log_softmax(masked_logits, dim=1)).sum(1).mean()
    value_loss = F.mse_loss(value.squeeze(1), z)
    return policy_loss + value_loss, policy_loss, value_loss


def _check_ckpt_keys(payload):
    """ValueError unless `payload` is a dict with exactly the §2.5 keys."""
    if not isinstance(payload, dict) or set(payload) != _CKPT_KEYS:
        keys = set(payload) if isinstance(payload, dict) else type(payload).__name__
        raise ValueError(f"checkpoint keys {keys} != {sorted(_CKPT_KEYS)}")


def _check_checkpoint(payload, cfg, step):
    """Fatal (ValueError) unless the checkpoint matches §2.5 and the config."""
    _check_ckpt_keys(payload)
    for key in ("rows", "cols", "tilt_intervals"):
        if payload[key] != cfg[key]:
            raise ValueError(f"checkpoint {key} {payload[key]!r} != config {key} {cfg[key]!r}")
    if payload["step"] != step:
        raise ValueError(f"checkpoint step {payload['step']!r} != latest.json step {step}")
    ledger = payload["ledger"]
    games = ledger.get("games_ingested") if isinstance(ledger, dict) else None
    if (not isinstance(ledger, dict) or set(ledger) != _LEDGER_KEYS
            or not isinstance(ledger["shards"], list) or not isinstance(ledger["rejected"], list)
            or isinstance(games, bool) or not isinstance(games, int) or games < 0):
        raise ValueError(f"checkpoint ledger is malformed: {ledger!r}")


class Trainer:
    """Own the model, optimizer, replay buffer and shard ledger of one run."""

    def __init__(self, run_dir, device="cpu"):
        self.paths = runio.run_paths(run_dir)
        self.cfg = load_config(self.paths.config)
        if self.paths.root.resolve().name != self.cfg["run"]:
            raise ValueError(
                f"run directory {self.paths.root.resolve().name!r} != config run {self.cfg['run']!r}"
            )
        self.device = device
        self.buffer = ReplayBuffer(self.cfg["window_games"])

        # Everything up to _restore_replay only reads: a failed resume
        # leaves every file as it was (no silent fresh start).
        latest = runio.read_json(self.paths.latest, _MISSING)
        fresh = latest is _MISSING
        self.committed_step = -1
        if fresh:
            self.step = 0
            self.ledger = {"shards": [], "rejected": [], "games_ingested": 0}
            torch.manual_seed(self.cfg["seed"])
            self.net = make_net(self.cfg).to(device)
        else:
            runio.validate_latest(latest, self.cfg["rows"], self.cfg["cols"])
            checkpoint = self.paths.ckpt_dir / latest["file"]
            if runio.sha256_file(checkpoint) != latest["sha256"]:
                raise RuntimeError(f"checkpoint checksum mismatch for {checkpoint}")
            # R71: the key set is checked on the raw payload before load_net
            # builds a net from ckpt["config"], so a checkpoint missing
            # "config"/"model" fails as a clean ValueError, not a KeyError
            # traceback from load_net's indexing.
            _check_ckpt_keys(torch.load(checkpoint, map_location=device, weights_only=True))
            self.net, payload = load_net(checkpoint, device=device)
            _check_checkpoint(payload, self.cfg, latest["step"])
            self.step = self.committed_step = latest["step"]
            self.ledger = {
                "shards": list(payload["ledger"]["shards"]),
                "rejected": list(payload["ledger"]["rejected"]),
                "games_ingested": payload["ledger"]["games_ingested"],
            }

        # The sampling rng depends on the resume step, so a restart does not
        # replay the index/mirror sequence from the beginning (Hex R79).
        self.rng = np.random.default_rng([self.cfg["seed"], self.step])
        self.net.train()
        self.optimizer = torch.optim.Adam(
            self.net.parameters(), lr=self.cfg["lr"], weight_decay=self.cfg["weight_decay"]
        )
        if not fresh:
            self.optimizer.load_state_dict(payload["optimizer"])
            self._restore_replay()

        # From here on, files change.
        self.paths.ensure()
        self._remove_orphans(fresh=fresh)
        self._truncate_log()
        if fresh:
            self.save()
        else:
            runio.atomic_write_json(self.paths.ingested, self.ledger)

    def _remove_orphans(self, *, fresh):
        for path in self.paths.ckpt_dir.glob("*.pt"):
            if runio.is_tmp(path.name) or not path.is_file():
                continue
            match = _CHECKPOINT_NAME.fullmatch(path.name)
            if fresh or (match and int(match[1]) > self.committed_step):
                path.unlink()

    def _truncate_log(self):
        path = self.paths.train_log
        if not path.exists():
            return
        with path.open(encoding="utf-8", newline="") as stream:
            header = stream.readline()
            rows = stream.readlines()
        keep = [
            row for row in rows
            if row.partition(",")[0].isdigit()
            and int(row.partition(",")[0]) <= self.committed_step
        ]
        if len(keep) != len(rows):
            runio.atomic_write_bytes(path, "".join([header, *keep]).encode("utf-8"))

    def _restore_replay(self):
        """Re-add the committed shards that fit the window, oldest to newest.

        Every committed shard must still exist (RuntimeError otherwise); only
        the newest ones up to `window_games` are read. They were validated
        when first ingested.
        """
        recent = []
        games = 0
        for shard_id in reversed(self.ledger["shards"]):
            path = self.paths.games_dir / f"{shard_id}.npz"
            if not path.is_file():
                raise RuntimeError(f"committed shard is missing: {path}")
            if games < self.buffer.window_games:
                arrays, meta = read_shard(path)
                recent.append((shard_id, arrays, meta["n_games"]))
                games += meta["n_games"]
        for shard in reversed(recent):
            self.buffer.add_shard(*shard)

    def ingest(self):
        """Ingest every new shard once; returns the number of games added."""
        seen = set(self.ledger["shards"]) | set(self.ledger["rejected"])
        pending = [
            (path.stat().st_mtime_ns, path.stem, path)
            for path in self.paths.games_dir.glob("*.npz")
            if not runio.is_tmp(path.name) and path.stem not in seen and path.is_file()
        ]
        games = 0
        for _, shard_id, path in sorted(pending):
            try:
                arrays, meta = read_shard(path)
                validate_shard(arrays, meta, self.cfg)
                if meta["shard_id"] != shard_id:
                    raise ValueError(f"meta shard_id {meta['shard_id']!r} != file name {shard_id!r}")
            except ValueError as exc:
                self.ledger["rejected"].append(shard_id)
                _LOG.warning("Rejected shard %s: %s", shard_id, exc)
                continue
            n_games = meta["n_games"]
            self.buffer.add_shard(shard_id, arrays, n_games)
            self.ledger["shards"].append(shard_id)
            self.ledger["games_ingested"] += n_games
            games += n_games
        return games

    def train_steps(self, k):
        """Run up to `k` steps; returns how many ran. None run below
        `min_buffer_games` in the buffer or past `steps_per_game × games
        ingested`."""
        games = self.ledger["games_ingested"]
        cap = self.cfg["steps_per_game"] * games
        count = min(k, cap - self.step)
        if count <= 0 or self.buffer.n_games < self.cfg["min_buffer_games"]:
            return 0

        with self.paths.train_log.open("a", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            if stream.tell() == 0:
                writer.writerow(_LOG_FIELDS)
            for _ in range(count):
                batch = self.buffer.sample(self.cfg["batch_size"], self.rng)
                planes, pi, mask, z = (torch.as_tensor(array, device=self.device) for array in batch)
                self.optimizer.zero_grad()
                logits, value = self.net(planes)
                loss, policy_loss, value_loss = policy_value_loss(logits, value, pi, mask, z)
                loss.backward()
                self.optimizer.step()
                self.step += 1
                writer.writerow((self.step, policy_loss.item(), value_loss.item(), games, time.time()))
                stream.flush()
        return count

    def save(self):
        """Commit the current step: checkpoint, then latest.json, then the
        ingested.json mirror. A no-op at the already committed step, so a
        committed checkpoint is never rewritten."""
        if self.step == self.committed_step:
            return
        path = self.paths.ckpt_dir / runio.ckpt_name(self.step)
        save_checkpoint(path, self.net, self.optimizer, self.step, self.cfg, ledger=self.ledger)
        runio.atomic_write_json(self.paths.latest, {
            "step": self.step,
            "file": path.name,
            "sha256": runio.sha256_file(path),
            "rows": self.cfg["rows"],
            "cols": self.cfg["cols"],
        })
        self.committed_step = self.step
        runio.atomic_write_json(self.paths.ingested, self.ledger)


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="python -m tiltaz.train", description=__doc__.splitlines()[0])
    parser.add_argument("run_dir")
    parser.add_argument("--init", help="config TOML to copy into a new run dir")
    parser.add_argument("--device", choices=("cpu", "cuda"),
                        help="default: cuda if available (also ROCm builds), else cpu")
    parser.add_argument("--max-steps", type=int, help="absolute step to stop at")
    parser.add_argument("--poll", type=float, default=5.0, help="seconds between scans when idle")
    args = parser.parse_args(argv)
    if args.max_steps is not None and args.max_steps < 0:
        parser.error("--max-steps must be non-negative")
    if not 0 <= args.poll < float("inf"):
        parser.error("--poll must be finite and non-negative")

    paths = runio.run_paths(args.run_dir)
    try:
        if args.init is not None:
            cfg = load_config(args.init)
            if Path(paths.root).resolve().name != cfg["run"]:
                raise ValueError(
                    f"run directory {Path(paths.root).resolve().name!r} != config run {cfg['run']!r}"
                )
            if paths.config.exists():
                if load_config(paths.config) != cfg:
                    raise ValueError("existing config.toml differs from the --init config")
            else:
                paths.root.mkdir(parents=True, exist_ok=True)
                save_config(cfg, paths.config)
        device = args.device or ("cuda" if torch.cuda.is_available() else "cpu")
        trainer = Trainer(paths.root, device=device)
    except (OSError, ValueError, RuntimeError) as exc:
        _LOG.error("%s", exc)
        return 1

    max_steps = args.max_steps
    interval = trainer.cfg["ckpt_every"]
    while True:
        if paths.stop.exists() or (max_steps is not None and trainer.step >= max_steps):
            trainer.save()
            return 0
        trainer.ingest()
        # At most TRAIN_CHUNK steps between STOP checks (Hex M11); saves
        # still land on ckpt_every boundaries.
        count = min(interval - trainer.step % interval, TRAIN_CHUNK)
        if max_steps is not None:
            count = min(count, max_steps - trainer.step)
        done = trainer.train_steps(count)
        if done and (trainer.step % interval == 0 or trainer.step == max_steps):
            trainer.save()
        if not done:
            deadline = time.monotonic() + args.poll
            while not paths.stop.exists():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(remaining, 0.5))


if __name__ == "__main__":
    raise SystemExit(main())
