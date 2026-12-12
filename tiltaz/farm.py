"""Farm transports, local part (BRIEF M12; port of Hex M8, Hex commit 8069abc).

Exception hierarchy (§2.2):
- ``ChecksumError``: a checkpoint file's sha256 does not match the pointer
  (retriable for a worker).
- ``HubError``: a retriable transport/hub failure (sleep, then retry).
- ``HubRejected``: a permanent rejection; never retried as-is. Subclasses:
  - ``ShardConflict``: the shard id is already published with different bytes.
  - ``HubForbidden``: a bad or missing token (403); fatal everywhere.

``LocalTransport`` speaks the §2.5 run-directory layout directly (single
box): ``latest()`` reads ``latest.json`` and checks it with
``runio.validate_latest`` against the run config's rows/cols;
``fetch_checkpoint`` re-checks the pointer before reading any file, verifies
the sha256 and returns ``ckpt/<file>``; ``push_shard`` publishes
``games/<id>.npz`` through ``runio.publish_no_replace`` (never replacing).

An invalid pointer is a ``ValueError`` (fatal for a worker, §2.5 failure
classes); a missing ``latest.json`` means "no checkpoint yet" (None).

All storage goes through the ``tiltaz.runio`` module (module-style calls),
so tests can patch ``tiltaz.runio``. The HTTP hub and client come in M19a.
"""

from __future__ import annotations

from pathlib import Path

from tiltaz import runio
from tiltaz.config import load_config

# Sentinel for runio.read_json: distinguishes a missing latest.json from a
# present one holding JSON null (R63).
_MISSING = object()

class ChecksumError(Exception):
    """A checkpoint file does not match the sha256 in its pointer."""


class HubError(Exception):
    """Retriable transport/hub failure: sleep ``retry_wait`` and retry."""


class HubRejected(Exception):
    """Permanent rejection: do not retry the same request."""


class ShardConflict(HubRejected):
    """The shard id is already published in ``games/`` with different bytes."""


class HubForbidden(HubRejected):
    """403: bad or missing token. Fatal everywhere (the worker exits)."""


class LocalTransport:
    """The §2.5 run-directory layout as a transport (single box).

    Reads ``config.toml`` once, at construction, for the rows/cols every
    pointer is checked against.
    """

    def __init__(self, run_dir):
        self.run_dir = Path(run_dir)
        cfg = load_config(self.run_dir / "config.toml")
        self.rows = cfg["rows"]
        self.cols = cfg["cols"]

    def latest(self):
        """The validated ``latest.json`` dict, or None when it is absent.

        ValueError (from ``runio.validate_latest``) for an invalid pointer.
        """
        # R63: only a MISSING file means "no checkpoint yet"; a present file
        # whose content is JSON null (or any non-pointer) is a ValueError.
        obj = runio.read_json(self.run_dir / "latest.json", _MISSING)
        if obj is _MISSING:
            return None
        return runio.validate_latest(obj, self.rows, self.cols)

    def fetch_checkpoint(self, info):
        """Verify ``ckpt/<info["file"]>`` against ``info["sha256"]``; return the path.

        ``info`` is validated first (ValueError before any file is read);
        ``ChecksumError`` when the file's sha256 differs (a
        ``FileNotFoundError`` propagates when the file is absent).
        """
        runio.validate_latest(info, self.rows, self.cols)
        path = self.run_dir / "ckpt" / info["file"]
        actual = runio.sha256_file(path)
        if actual != info["sha256"]:
            raise ChecksumError(
                f"{path.name}: sha256 {actual} != latest.json sha256 {info['sha256']}"
            )
        return path

    def push_shard(self, local_path, shard_id):
        """Publish a shard into ``games/`` without ever replacing.

        Returns "accepted" when this call created the file and "duplicate"
        when it already existed with identical bytes; raises
        ``ShardConflict`` when it existed with different bytes (the stored
        file is left untouched either way). A missing ``games/`` is created.
        """
        data = Path(local_path).read_bytes()
        games_dir = self.run_dir / "games"
        games_dir.mkdir(parents=True, exist_ok=True)
        result = runio.publish_no_replace(games_dir / f"{shard_id}.npz", data)
        if result == "created":
            return "accepted"
        if result == "same":
            return "duplicate"
        raise ShardConflict(f"shard {shard_id} is already in games/ with different bytes")
