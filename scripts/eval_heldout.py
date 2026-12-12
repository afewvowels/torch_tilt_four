"""Evaluate a held-out set against a run's checkpoint (M14).

    python scripts/eval_heldout.py --run runs/<run> --heldout PATH --sims K \
        (--step S | --latest | --untrained) [--split select|gate] [--append]

Builds a `NetEvaluator` from the checkpoint (--step / --latest) or from a
freshly initialised net of the run's config with `torch.manual_seed(config
seed)` (--untrained), runs `heldout_accuracy` over the chosen split (default
`select`), prints the result JSON on stdout (plus the evaluated `step` and
the `heldout` path), and with `--append` appends the same entry to
runs/<run>/arena/heldout.json, atomically through `runio`.

The held-out file must fit the run: its rows/cols equal the run's, and its
tilt_every is one of the run's tilt_intervals. Otherwise the script exits 2
without evaluating or appending. Exit 1 means the run or checkpoint could
not be used (missing config or latest.json, checksum mismatch, malformed
held-out file). The device is picked with torch.cuda.is_available(), falling
back to CPU.
"""

import argparse
import json
import sys

import torch

from tiltaz import runio
from tiltaz.arena import heldout_accuracy, load_heldout
from tiltaz.config import load_config
from tiltaz.mcts import NetEvaluator
from tiltaz.model import load_net, make_net

# Sentinel for runio.read_json: a missing latest.json versus a present null.
_MISSING = object()


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--run", required=True, help="the run directory (runs/<run>)")
    p.add_argument("--heldout", required=True, help="held-out JSON file to evaluate")
    p.add_argument("--sims", type=int, required=True, help="MCTS simulations per position")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--step", type=int, help="evaluate ckpt/ckpt_<step>.pt")
    source.add_argument("--latest", action="store_true", help="evaluate latest.json's checkpoint")
    source.add_argument("--untrained", action="store_true",
                        help="evaluate a fresh net of the run's config (no checkpoint)")
    p.add_argument("--split", choices=("select", "gate"), default="select")
    p.add_argument("--append", action="store_true",
                   help="append the result to runs/<run>/arena/heldout.json")
    args = p.parse_args(argv)
    if args.sims < 1:
        p.error("--sims must be >= 1")
    return args


def _build_net(args, cfg, device):
    """(net, step): the evaluator's net and the step it represents.

    --step / --latest load the checkpoint (the latest pointer is validated
    and its sha256 checked); --untrained rebuilds the net the trainer would
    start from: the run's config, seeded with the config seed, at step 0.
    """
    paths = runio.run_paths(args.run)
    if args.untrained:
        torch.manual_seed(cfg["seed"])
        return make_net(cfg), 0
    if args.latest:
        latest = runio.read_json(paths.latest, _MISSING)
        if latest is _MISSING:
            raise FileNotFoundError(f"no latest.json in {paths.root}: no checkpoint yet")
        latest = runio.validate_latest(latest, cfg["rows"], cfg["cols"])
        checkpoint = paths.ckpt_dir / latest["file"]
        if runio.sha256_file(checkpoint) != latest["sha256"]:
            raise RuntimeError(f"checkpoint checksum mismatch for {checkpoint}")
    else:
        checkpoint = paths.ckpt_dir / runio.ckpt_name(args.step)
    net, ckpt = load_net(checkpoint, device=device)
    return net, ckpt["step"]


def _evaluate(args) -> int:
    paths = runio.run_paths(args.run)
    cfg = load_config(paths.config)
    heldout = load_heldout(args.heldout)
    if heldout["rows"] != cfg["rows"] or heldout["cols"] != cfg["cols"]:
        print(f"eval_heldout: held-out {heldout['rows']}x{heldout['cols']} does not fit "
              f"the run's {cfg['rows']}x{cfg['cols']}", file=sys.stderr)
        return 2
    if heldout["tilt_every"] not in cfg["tilt_intervals"]:
        print(f"eval_heldout: held-out tilt_every {heldout['tilt_every']} is not one of the "
              f"run's tilt_intervals {cfg['tilt_intervals']}", file=sys.stderr)
        return 2
    device = "cuda" if torch.cuda.is_available() else "cpu"
    net, step = _build_net(args, cfg, device)
    result = heldout_accuracy(NetEvaluator(net, device), heldout, args.split, args.sims)
    result["heldout"] = args.heldout
    result["step"] = step
    print(json.dumps(result))
    if args.append:
        history = paths.arena_heldout
        history.parent.mkdir(parents=True, exist_ok=True)
        entries = runio.read_json(history, default=[])
        entries.append(result)
        runio.atomic_write_json(history, entries)
    return 0


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        return _evaluate(args)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"eval_heldout: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())