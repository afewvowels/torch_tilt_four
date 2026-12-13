"""Self-play throughput benchmark (BRIEF M15).

    python scripts/bench_selfplay.py --config configs/tilt_7x7.toml \
        [--games 4] [--leaf-batch 1,8,16]

Plays `--games` self-play games per leaf batch with an untrained net (the
config's architecture, seeded with its `seed`) at the config's
`sims_selfplay`, on the CPU, exactly as a self-play worker does
(`tiltaz.selfplay.play_game`, the tilt interval drawn per game from the
config's `tilt_intervals`). Torch is pinned to one intra-op thread while
measuring, so the wall-clock rate is games per hour per core: what one
single-threaded worker process on one core produces. The rates are printed
and appended to `docs/BENCH.md` (next to this script's `scripts/` folder)
with the config name, the machine name and the CPU.
"""

from __future__ import annotations

import argparse
import datetime
import os
import platform
import sys
import time
from pathlib import Path

import numpy as np
import torch

from tiltaz.config import load_config, validate_config
from tiltaz.mcts import NetEvaluator
from tiltaz.model import make_net
from tiltaz.selfplay import play_game


def bench(cfg, games, leaf_batches):
    """One dict per leaf batch: games, positions, seconds, threads and
    `games_per_hour_per_core` (wall clock, torch pinned to one thread)."""
    if int(games) < 1:
        raise ValueError("games must be >= 1")
    torch.manual_seed(cfg["seed"])
    net = make_net(cfg)
    evaluator = NetEvaluator(net, "cpu")
    rows_n, cols_n = int(cfg["rows"]), int(cfg["cols"])
    results = []
    for lb in leaf_batches:
        run_cfg = validate_config(dict(cfg, leaf_batch=int(lb)))
        rng = np.random.default_rng(cfg["seed"])
        threads_before = torch.get_num_threads()
        torch.set_num_threads(1)
        try:
            positions = 0
            t0 = time.perf_counter()
            for _ in range(int(games)):
                # One interval per game, drawn like a worker does (SPEC §2.3).
                tilt_every = int(rng.choice(run_cfg["tilt_intervals"]))
                samples, _record = play_game(evaluator, (rows_n, cols_n, tilt_every),
                                             run_cfg, rng)
                positions += len(samples["z"])
            seconds = time.perf_counter() - t0
        finally:
            torch.set_num_threads(threads_before)
        results.append({
            "rows": rows_n,
            "cols": cols_n,
            "sims": run_cfg["sims_selfplay"],
            "leaf_batch": run_cfg["leaf_batch"],
            "games": int(games),
            "positions": positions,
            "seconds": seconds,
            "threads": 1,
            "games_per_hour_per_core": int(games) / seconds * 3600.0,
        })
    return results


def cpu_name():
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            for line in f:
                if line.lower().startswith("model name") and ":" in line:
                    name = line.split(":", 1)[1].strip()
                    if name:
                        return name
    except OSError:
        pass
    return platform.processor() or platform.machine() or "unknown CPU"


def format_rows(rows):
    lines = ["| leaf batch | games | positions | seconds | games/hour/core |",
             "|---:|---:|---:|---:|---:|"]
    for r in rows:
        lines.append(f"| {r['leaf_batch']} | {r['games']} | {r['positions']} | "
                     f"{r['seconds']:.2f} | {r['games_per_hour_per_core']:.1f} |")
    return lines


def append_report(md_path, cfg, config_path, rows):
    md_path = Path(md_path)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    section = [
        "",
        f"## {stamp} · {platform.node()} · {cpu_name()}",
        "",
        f"- config: `{config_path}` (run {cfg['run']}, {cfg['rows']}x{cfg['cols']}, "
        f"{cfg['blocks']} blocks x {cfg['channels']} channels, sims_selfplay {cfg['sims_selfplay']}, "
        f"tilt_intervals {cfg['tilt_intervals']})",
        f"- machine: {platform.node()}, CPU: {cpu_name()}, {os.cpu_count()} logical CPUs, "
        f"torch {torch.__version__}, untrained net, 1 torch thread",
        "",
        *format_rows(rows),
        "",
    ]
    new = not md_path.exists() or md_path.stat().st_size == 0
    with open(md_path, "a", encoding="utf-8") as f:
        if new:
            f.write("# Self-play benchmark\n\nAppended by `scripts/bench_selfplay.py`; "
                    "rates are games per hour per core (one single-threaded worker).\n")
        f.write("\n".join(section))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True)
    parser.add_argument("--games", type=int, default=4)
    parser.add_argument("--leaf-batch", default="1,8,16",
                        help="comma-separated leaf batch sizes")
    args = parser.parse_args(argv)
    if args.games < 1:
        parser.error("--games must be >= 1")
    try:
        leaf_batches = [int(x) for x in args.leaf_batch.split(",") if x.strip()]
    except ValueError:
        parser.error(f"--leaf-batch must be comma-separated ints, got {args.leaf_batch!r}")
    if not leaf_batches or min(leaf_batches) < 1:
        parser.error("--leaf-batch needs at least one value, all >= 1")
    cfg = load_config(args.config)
    rows = bench(cfg, args.games, leaf_batches)
    print(f"{platform.node()} · {cpu_name()} · {cfg['run']} "
          f"(rows={cfg['rows']}, cols={cfg['cols']}, sims={cfg['sims_selfplay']})")
    print("\n".join(format_rows(rows)))
    md = Path(__file__).resolve().parents[1] / "docs" / "BENCH.md"
    append_report(md, cfg, args.config, rows)
    print(f"appended to {md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())