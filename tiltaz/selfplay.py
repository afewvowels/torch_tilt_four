"""Self-play and shards, single box (BRIEF M12; port of Hex M8, Hex commit 8069abc).

`play_game` plays one game from the empty board with noise-added MCTS and
records one sample per position, before the move: `rel = board * to_move`,
`until = plies_until_tilt()`, `interval = tilt_every`, `mask = legal_mask()`
and `pi = visits / sum(visits)` (columns, no canonical maps). At the end
`z = +1` for positions whose side to move won, -1 lost, 0 for a draw (a tilt
can win for the player who did NOT move; `z` follows `outcome`, never "the
last mover").

`write_shard` / `read_shard` / `validate_shard` implement the §2.5 shard
format: arrays `rel` int8 [T,R,C], `until` int8 [T], `interval` int8 [T],
`pi` float32 [T,C], `mask` uint8 [T,C], `z` float32 [T], and a 0-d str
`meta` holding JSON. Consumers always go `read_shard` -> `validate_shard`
-> only then any conversion.

`worker_main` drives a worker against a transport (Hex M8's loop): re-push
anything left in the outbox, then loop — wait for a checkpoint (poll every
10 s, checking STOP), fetch and load it when its step differs from the
loaded one (pinned for the whole game), play games (each with
`tilt_every = rng.choice(cfg["tilt_intervals"])`), and after
`games_per_shard` games write a shard to the outbox, push it and delete it
from the outbox after "accepted"/"duplicate". It stops after `max_shards`
shards or when `stop_path` exists (checked between games and during every
wait).

Error routing (checked in this order):
- `HubForbidden` anywhere -> raise (the shard stays in the outbox);
- `HubError` or `ChecksumError` -> keep the shard / the loaded checkpoint,
  wait `retry_wait`, retry; a retried fetch re-reads `latest()` first, so a
  newer commit supersedes a permanently bad one;
- any other `HubRejected` (incl. `ShardConflict`) on a push -> move the shard
  to `outbox/rejected/`, log, continue;
- any other `HubRejected` on latest/fetch -> raise;
- `ValueError` from `runio.validate_latest` (an invalid pointer) -> raise:
  fatal, never retried (§2.5 failure classes).

CLI (local form): `python -m tiltaz.selfplay runs/<run> --worker NAME
[--shards K] [--device cpu] [--seed S]`. The remote form comes in M19b.
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import re
import sys
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from tiltaz import runio
from tiltaz.config import WORKER_RE, load_config
from tiltaz.farm import ChecksumError, HubError, HubForbidden, HubRejected, LocalTransport
from tiltaz.game import TiltState
from tiltaz.mcts import MCTS, NetEvaluator, select_action

_log = logging.getLogger(__name__)

ARRAY_KEYS = ("rel", "until", "interval", "pi", "mask", "z")
_DTYPES = {
    "rel": np.int8,
    "until": np.int8,
    "interval": np.int8,
    "pi": np.float32,
    "mask": np.uint8,
    "z": np.float32,
}
_META_KEYS = frozenset({
    "shard_id", "run", "worker", "rows", "cols", "intervals", "game_lengths",
    "ckpt_steps", "n_games", "n_positions", "created",
})
_PI_SUM_TOL = 1e-4

_POLL_WAIT = 10.0  # worker_main: seconds between latest() polls
_CONFIG_POLL = 1.0  # CLI: seconds between config.toml existence checks
_STOP_CHECK_SLICE = 0.05  # longest single sleep inside a STOP-aware wait

# One CPU worker = one core (Hex R92): with PyTorch's default intra-op
# threads, K workers on K cores oversubscribe and run much slower.
WORKER_CPU_THREADS = 1


class _Stopped(Exception):
    """Internal: STOP appeared during a wait; unwinds worker_main to return."""


def _check_worker(worker):
    if not isinstance(worker, str) or re.fullmatch(WORKER_RE, worker) is None:
        raise ValueError(f"worker name must match {WORKER_RE}, got {worker!r}")


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


# --- one game ----------------------------------------------------------------


def play_game(evaluator, rules, cfg, rng):
    """Play one game from the empty board; return (samples, record).

    `rules = (rows, cols, tilt_every)`. MCTS runs with the cfg's
    c_puct/dirichlet/leaf_batch, `add_noise=True` and
    `sims = cfg["sims_selfplay"]`; the move is picked with `select_action`,
    temperature 1 for plies < `cfg["temp_moves"]`, else 0.

    samples: {"rel" int8 [T,R,C], "until" int8 [T], "interval" int8 [T],
    "pi" float32 [T,C], "mask" uint8 [T,C], "z" float32 [T]}.
    record: {"moves": [int], "outcome": P1 | P2 | 0, "tilt_every": int}.
    """
    rows, cols, tilt_every = (int(x) for x in rules)
    mcts = MCTS(
        evaluator,
        c_puct=cfg["c_puct"],
        dirichlet_alpha=cfg["dirichlet_alpha"],
        dirichlet_frac=cfg["dirichlet_frac"],
        leaf_batch=cfg["leaf_batch"],
    )
    sims = int(cfg["sims_selfplay"])
    temp_moves = int(cfg["temp_moves"])

    state = TiltState(rows, cols, tilt_every)
    rel, until, interval, pi, mask, movers = [], [], [], [], [], []
    moves = []
    while not state.is_terminal():
        result = mcts.search(state, sims, add_noise=True, rng=rng)
        visits = np.asarray(result.visits, dtype=np.float64)
        total = float(visits.sum())
        if not total > 0:
            raise ValueError("MCTS returned no root visits")
        rel.append((state.board * state.to_move).astype(np.int8))
        until.append(state.plies_until_tilt())
        interval.append(tilt_every)
        mask.append(state.legal_mask())
        pi.append(visits / total)
        movers.append(state.to_move)
        temperature = 1 if state.ply < temp_moves else 0
        action = int(select_action(visits, temperature, rng))
        state = state.play(action)
        moves.append(action)
    outcome = state.outcome

    if outcome == 0:
        z = [0.0] * len(movers)
    else:
        z = [1.0 if m == outcome else -1.0 for m in movers]
    samples = {
        "rel": np.stack(rel).astype(np.int8),
        "until": np.array(until, dtype=np.int8),
        "interval": np.array(interval, dtype=np.int8),
        "pi": np.stack(pi).astype(np.float32),
        "mask": np.stack(mask).astype(np.uint8),
        "z": np.array(z, dtype=np.float32),
    }
    record = {"moves": moves, "outcome": int(outcome), "tilt_every": tilt_every}
    return samples, record


# --- shards -------------------------------------------------------------------


def new_shard_id(worker):
    """A unique shard id `<worker>_<uuid4 hex>`; `worker` must match WORKER_RE."""
    _check_worker(worker)
    return f"{worker}_{uuid.uuid4().hex}"


def write_shard(out_dir, worker, samples_list, meta):
    """Concatenate games (in order) into one shard; write `<out_dir>/<id>.npz` atomically.

    `meta` carries the caller's fields (`run`, `ckpt_steps` one per game, and
    optionally `rows`/`cols`, which must then match the arrays). This
    function fills `shard_id`, `worker`, `rows`, `cols`, `intervals` (each
    game's interval), `game_lengths`, `n_games`, `n_positions` and `created`.
    ValueError for a worker name failing WORKER_RE or malformed games.
    Returns `(shard_id, path)`.
    """
    _check_worker(worker)
    if not samples_list:
        raise ValueError("samples_list must contain at least one game")
    shape = None
    intervals, lengths = [], []
    for i, g in enumerate(samples_list):
        if set(g) != set(ARRAY_KEYS):
            raise ValueError(f"game {i} must have keys {sorted(ARRAY_KEYS)}, got {sorted(g)}")
        rel = np.asarray(g["rel"])
        if rel.ndim != 3 or rel.shape[0] < 1:
            raise ValueError(f"game {i} rel must have shape [T>=1, rows, cols], got {rel.shape}")
        if shape is None:
            shape = rel.shape[1:]
        elif rel.shape[1:] != shape:
            raise ValueError(f"game {i} board shape {rel.shape[1:]} != {shape}")
        iv = np.asarray(g["interval"])
        if iv.shape != (rel.shape[0],) or not np.all(iv == iv[0]):
            raise ValueError(f"game {i} interval rows must be one value per position")
        intervals.append(int(iv[0]))
        lengths.append(int(rel.shape[0]))
    rows, cols = int(shape[0]), int(shape[1])
    for key, val in (("rows", rows), ("cols", cols)):
        if key in meta and meta[key] != val:
            raise ValueError(f"meta {key} {meta[key]!r} != the games' {val}")

    shard_id = new_shard_id(worker)
    full_meta = dict(meta)
    full_meta.update({
        "shard_id": shard_id,
        "worker": worker,
        "rows": rows,
        "cols": cols,
        "intervals": intervals,
        "game_lengths": lengths,
        "n_games": len(samples_list),
        "n_positions": sum(lengths),
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    full_meta["ckpt_steps"] = [int(s) for s in full_meta.get("ckpt_steps", [])]

    arrays = {
        key: np.concatenate([np.asarray(g[key]).astype(_DTYPES[key]) for g in samples_list])
        for key in ARRAY_KEYS
    }
    buf = io.BytesIO()
    np.savez_compressed(buf, **arrays, meta=np.array(json.dumps(full_meta)))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{shard_id}.npz"
    runio.atomic_write_bytes(path, buf.getvalue())
    return shard_id, path


def read_shard(path):
    """Read a shard; returns `(arrays, meta)` with the arrays exactly as on disk.

    `arrays` holds the six §2.5 arrays (same dtypes, no conversion, no
    `planes`); `meta` is the parsed JSON. ValueError if the file is not a
    readable npz with these names (a missing file raises FileNotFoundError).
    """
    name = Path(path).name
    try:
        with np.load(path, allow_pickle=False) as data:
            if not hasattr(data, "files"):
                raise ValueError("a single .npy array, not an npz archive")
            present = {k: data[k] for k in (*ARRAY_KEYS, "meta") if k in data.files}
    except FileNotFoundError:
        raise
    except (ValueError, TypeError, AttributeError, OSError, EOFError, KeyError, zipfile.BadZipFile) as exc:
        # TypeError/AttributeError: np.load returned a bare .npy array, which
        # is no context manager.
        raise ValueError(f"{name}: not a readable shard npz ({exc})") from exc
    missing = [k for k in (*ARRAY_KEYS, "meta") if k not in present]
    if missing:
        raise ValueError(f"{name}: shard lacks {missing}")
    arrays = {key: present[key] for key in ARRAY_KEYS}
    meta_raw = present["meta"]
    if meta_raw.shape != () or meta_raw.dtype.kind != "U":
        raise ValueError(f"{Path(path).name}: meta must be a 0-d str array")
    try:
        meta = json.loads(str(meta_raw))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{Path(path).name}: meta is not JSON ({exc})") from exc
    return arrays, meta


def validate_shard(arrays, meta, cfg):
    """The only shard check (§2.5); raises ValueError naming the first failed rule.

    `arrays` / `meta` are exactly what `read_shard` returned (no conversion).
    """
    # --- meta ---
    if not isinstance(meta, dict):
        raise ValueError("meta must be a JSON object")
    if set(meta) != _META_KEYS:
        raise ValueError(
            f"meta keys: missing {sorted(_META_KEYS - set(meta))}, "
            f"unexpected {sorted(map(str, set(meta) - _META_KEYS))}"
        )
    if meta["run"] != cfg["run"]:
        raise ValueError(f"meta.run {meta['run']!r} != config run {cfg['run']!r}")
    for key in ("rows", "cols"):
        if not _is_int(meta[key]) or meta[key] != cfg[key]:
            raise ValueError(f"meta.{key} {meta[key]!r} != config {key} {cfg[key]!r}")
    worker = meta["worker"]
    if not isinstance(worker, str) or re.fullmatch(WORKER_RE, worker) is None:
        raise ValueError(f"meta.worker {worker!r} does not match WORKER_RE")
    sid = meta["shard_id"]
    if not isinstance(sid, str) or re.fullmatch(re.escape(worker) + r"_[0-9a-f]{32}", sid) is None:
        raise ValueError(f"meta.shard_id {sid!r} is not <worker>_<32 hex>")
    n_games = meta["n_games"]
    lists = {k: meta[k] for k in ("intervals", "game_lengths", "ckpt_steps")}
    if not _is_int(n_games) or n_games < 1:
        raise ValueError(f"meta.n_games must be an int >= 1, got {n_games!r}")
    for key, val in lists.items():
        if not isinstance(val, list) or len(val) != n_games:
            raise ValueError(f"meta.{key} must be a list of n_games ({n_games}) entries")
        if not all(_is_int(v) for v in val):
            raise ValueError(f"meta.{key} entries must be ints")
    lengths = lists["game_lengths"]
    if any(n < 1 for n in lengths):
        raise ValueError("meta.game_lengths entries must be >= 1")
    n_positions = meta["n_positions"]
    if not _is_int(n_positions) or sum(lengths) != n_positions:
        raise ValueError(f"meta.game_lengths sum {sum(lengths)} != n_positions {n_positions!r}")
    allowed = cfg["tilt_intervals"]
    for g, iv in enumerate(lists["intervals"]):
        if iv not in allowed:
            raise ValueError(f"meta.intervals[{g}] = {iv} is not in tilt_intervals {allowed}")

    # --- array shapes and dtypes ---
    if not isinstance(arrays, dict) or any(k not in arrays for k in ARRAY_KEYS):
        raise ValueError(f"arrays must hold {list(ARRAY_KEYS)}")
    T, R, C = n_positions, cfg["rows"], cfg["cols"]
    shapes = {
        "rel": (T, R, C), "until": (T,), "interval": (T,),
        "pi": (T, C), "mask": (T, C), "z": (T,),
    }
    for key in ARRAY_KEYS:
        a = arrays[key]
        if not isinstance(a, np.ndarray) or a.dtype != _DTYPES[key]:
            raise ValueError(f"{key} must be {np.dtype(_DTYPES[key]).name}, got {getattr(a, 'dtype', type(a))}")
        if a.shape != shapes[key]:
            raise ValueError(f"{key} shape {a.shape} != {shapes[key]} (T = n_positions)")
    rel, until, interval = arrays["rel"], arrays["until"], arrays["interval"]
    pi, mask, z = arrays["pi"], arrays["mask"], arrays["z"]

    # --- per position (j = position index within its game = its ply) ---
    lengths_arr = np.array(lengths, dtype=np.int64)
    starts = np.concatenate([[0], np.cumsum(lengths_arr)[:-1]])
    j = np.arange(T, dtype=np.int64) - np.repeat(starts, lengths_arr)
    game_iv = np.repeat(np.array(lists["intervals"], dtype=np.int64), lengths_arr)
    iv64 = interval.astype(np.int64)
    bad = np.flatnonzero(iv64 != game_iv)
    if bad.size:
        raise ValueError(f"interval at position {bad[0]} is {iv64[bad[0]]}, meta.intervals says {game_iv[bad[0]]}")
    safe_iv = np.where(game_iv > 0, game_iv, 1)
    want_until = np.where(game_iv > 0, game_iv - (j % safe_iv), 0)
    bad = np.flatnonzero(until.astype(np.int64) != want_until)
    if bad.size:
        raise ValueError(f"until at position {bad[0]} is {until[bad[0]]}, expected {want_until[bad[0]]}")
    if not np.isin(rel, (-1, 0, 1)).all():
        raise ValueError("rel values must be in {-1, 0, 1}")
    counts = np.count_nonzero(rel.reshape(T, -1), axis=1)
    bad = np.flatnonzero(counts != j)
    if bad.size:
        raise ValueError(f"rel at position {bad[0]} has {counts[bad[0]]} pieces, its ply is {j[bad[0]]}")
    if not np.isin(mask, (0, 1)).all():
        raise ValueError("mask values must be 0 or 1")
    open_top = (rel[:, 0, :] == 0).astype(np.uint8)
    bad = np.flatnonzero((mask != open_top).any(axis=1))
    if bad.size:
        raise ValueError(f"mask at position {bad[0]} does not match the open columns of rel")
    bad = np.flatnonzero(~mask.astype(bool).any(axis=1))
    if bad.size:
        raise ValueError(f"mask at position {bad[0]} has no legal column")
    if not np.isfinite(pi).all():
        raise ValueError("pi values must be finite")
    if (pi < 0).any():
        raise ValueError("pi values must be >= 0")
    sums = pi.astype(np.float64).sum(axis=1)
    bad = np.flatnonzero(np.abs(sums - 1.0) > _PI_SUM_TOL)
    if bad.size:
        raise ValueError(f"pi at position {bad[0]} sums to {sums[bad[0]]}, not 1")
    bad = np.flatnonzero(((pi != 0) & (mask == 0)).any(axis=1))
    if bad.size:
        raise ValueError(f"pi at position {bad[0]} is non-zero on a masked column")
    if not np.isin(z, (-1.0, 0.0, 1.0)).all():
        raise ValueError("z values must be in {-1, 0, 1}")


# --- the worker ----------------------------------------------------------------


def worker_main(
    transport,
    run,
    worker,
    cfg,
    device="cpu",
    max_shards=None,
    outbox=None,
    seed=None,
    stop_path=None,
    retry_wait=15,
):
    """Run one self-play worker against `transport` until STOP / max_shards.

    `run` is the run directory; its basename must equal `cfg["run"]` (run
    identity, §2.4), else ValueError. `outbox` defaults to
    `<run>/workers/<worker>/outbox`. See the module docstring for the loop
    and the error routing.
    """
    from tiltaz.model import load_net  # torch is only needed once a net is loaded

    run_dir = Path(run)
    if run_dir.name != cfg["run"]:
        raise ValueError(f"run dir {run_dir.name!r} != config run {cfg['run']!r}")
    _check_worker(worker)
    if outbox is None:
        outbox = run_dir / "workers" / worker / "outbox"
    outbox = Path(outbox)
    outbox.mkdir(parents=True, exist_ok=True)
    stop_path = Path(stop_path) if stop_path is not None else None
    rows, cols = int(cfg["rows"]), int(cfg["cols"])
    intervals = list(cfg["tilt_intervals"])
    games_per_shard = int(cfg["games_per_shard"])
    rng = np.random.default_rng(seed)

    def stopped():
        return stop_path is not None and stop_path.exists()

    def _wait(seconds):
        """Sleep up to `seconds`, raising `_Stopped` as soon as STOP appears."""
        if stop_path is None:
            time.sleep(seconds)
            return
        deadline = time.monotonic() + seconds
        while True:
            if stop_path.exists():
                raise _Stopped
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(remaining, _STOP_CHECK_SLICE))

    def _latest():
        # ValueError (invalid pointer) and HubRejected/HubForbidden propagate.
        while True:
            try:
                return transport.latest()
            except (HubError, ChecksumError) as exc:
                _log.warning("latest() failed (%s); retrying in %ss", exc, retry_wait)
                _wait(retry_wait)

    def _fetch(info):
        """Fetch the checkpoint named by `info`, retrying retriable failures.

        Returns `(path, info)` with the info actually fetched: after a
        retriable failure `latest()` is re-read, so a newer commit
        supersedes a permanently bad checkpoint.
        """
        while True:
            try:
                return transport.fetch_checkpoint(info), info
            except (HubError, ChecksumError) as exc:
                _log.warning("fetch_checkpoint failed (%s); retrying in %ss", exc, retry_wait)
                _wait(retry_wait)
                try:
                    newer = transport.latest()
                except (HubError, ChecksumError):
                    newer = None  # the re-read failed too: retry the same info
                if newer is not None and newer["step"] != info["step"]:
                    info = newer

    def _push(local, shard_id):
        """Push one outbox shard; "accepted"/"duplicate", or None when it was
        moved to outbox/rejected/. HubForbidden propagates; `_Stopped` from a
        retry wait leaves the shard in the outbox."""
        while True:
            try:
                result = transport.push_shard(local, shard_id)
            except HubForbidden:
                raise
            except (HubError, ChecksumError) as exc:
                _log.warning("push_shard failed (%s); retrying in %ss", exc, retry_wait)
                _wait(retry_wait)
                continue
            except HubRejected as exc:
                rejected = outbox / "rejected"
                rejected.mkdir(parents=True, exist_ok=True)
                dest = rejected / local.name
                local.replace(dest)
                _log.warning("shard %s rejected (%s); moved to %s", shard_id, exc, dest)
                return None
            if result in ("accepted", "duplicate"):
                local.unlink()
                return result
            raise RuntimeError(f"push_shard returned an unexpected result: {result!r}")

    try:
        # 1. Re-push anything left in the outbox (STOP deliberately not
        #    checked: a stop request must not strand shards).
        for local in sorted(p for p in outbox.glob("*.npz") if not runio.is_tmp(p.name)):
            _push(local, local.stem)

        # 2. The game loop.
        evaluator = None
        loaded_step = None
        shards_done = 0
        games = []
        ckpt_steps = []
        while True:
            if stopped():
                return
            info = _latest()
            while info is None:
                # No checkpoint yet: poll, checking STOP.
                if stopped():
                    return
                _wait(_POLL_WAIT)
                info = _latest()
            if loaded_step is None or loaded_step != info["step"]:
                # Before each game: fetch and load the new checkpoint, pinned
                # for the whole game (a failed fetch keeps retrying).
                path, info = _fetch(info)
                net, _ckpt = load_net(path, device=device)
                evaluator = NetEvaluator(net, device=device)
                loaded_step = info["step"]
                _log.info("worker %s loaded checkpoint at step %s", worker, loaded_step)
            if stopped():
                return
            tilt_every = int(rng.choice(intervals))
            samples, _record = play_game(evaluator, (rows, cols, tilt_every), cfg, rng)
            games.append(samples)
            ckpt_steps.append(loaded_step)
            if len(games) >= games_per_shard:
                shard_id, shard_path = write_shard(
                    outbox, worker, games,
                    {"run": cfg["run"], "rows": rows, "cols": cols, "ckpt_steps": ckpt_steps},
                )
                _push(shard_path, shard_id)
                games = []
                ckpt_steps = []
                shards_done += 1
                _log.info("worker %s pushed shard %s (%d so far)", worker, shard_id, shards_done)
                if max_shards is not None and shards_done >= max_shards:
                    return
    except _Stopped:
        _log.info("worker %s: STOP during a wait; returning", worker)
        return


# --- CLI ---------------------------------------------------------------------


def _uses_cpu(device) -> bool:
    """True if the worker's net runs on the CPU (`cpu`, `cpu:0`, ...)."""
    return str(device).split(":", 1)[0].strip().lower() == "cpu"


def main(argv=None):
    """Run a local self-play worker (M19b adds the remote form)."""
    parser = argparse.ArgumentParser(prog="python -m tiltaz.selfplay", description="Local self-play worker.")
    parser.add_argument("run_dir", type=Path, help="the local runs/<run> directory")
    parser.add_argument("--worker", required=True, help=f"worker name, matching {WORKER_RE}")
    parser.add_argument("--shards", type=int, default=None, help="stop after this many shards")
    parser.add_argument("--device", default="cpu", help="torch device for the net (default cpu)")
    parser.add_argument("--seed", type=int, default=None, help="rng seed (default: entropy)")
    args = parser.parse_args(argv)
    if re.fullmatch(WORKER_RE, args.worker) is None:
        parser.error(f"--worker must match {WORKER_RE}, got {args.worker!r}")  # exit 2

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run_dir = args.run_dir
    config_path = run_dir / "config.toml"
    # The local launcher may create the run dir after starting the worker.
    while not config_path.exists():
        if (run_dir / "STOP").exists():
            _log.info("STOP present before the run config appeared; exiting")
            return 0
        time.sleep(_CONFIG_POLL)
    try:
        cfg = load_config(config_path)
    except (OSError, ValueError) as exc:
        print(f"config: {exc}", file=sys.stderr)
        return 1
    if cfg["run"] != run_dir.resolve().name:
        print(f"run identity: config.toml run {cfg['run']!r} != directory {run_dir.resolve().name!r}",
              file=sys.stderr)
        return 1
    transport = LocalTransport(run_dir)

    import torch

    threads_before = torch.get_num_threads()
    if _uses_cpu(args.device):
        torch.set_num_threads(WORKER_CPU_THREADS)
    try:
        worker_main(
            transport,
            run_dir.resolve(),  # R67: the same identity rule as the check above
            args.worker,
            cfg,
            device=args.device,
            max_shards=args.shards,
            outbox=run_dir / "workers" / args.worker / "outbox",
            seed=args.seed,
            stop_path=run_dir / "STOP",
        )
    except (ValueError, HubRejected) as exc:
        print(f"worker {args.worker}: fatal: {exc}", file=sys.stderr)
        return 1
    finally:
        torch.set_num_threads(threads_before)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
