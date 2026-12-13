"""Local launcher (BRIEF M15): one trainer plus K self-play workers on this box.

    python scripts/run_local.py --config configs/<x>.toml [--workers K] \
        [--minutes M] [--device cpu|cuda]

The run directory is `runs/<run>/` next to this script's `scripts/` folder
(`<run>` = the config's `run`, i.e. its file stem unless set explicitly).
The trainer gets the source config with `--init`, so it writes the run's
`config.toml` and publishes step 0 before any worker starts.

`supervise` is the whole lifecycle (SPEC M15, steps 1-7):
  1. exclusive `run_local.lock` (O_CREAT | O_EXCL), stale locks replaced once;
  2. remove a leftover STOP;
  3. start the trainer (logs/0.log);
  4. wait for latest.json (trainer died / ready_timeout -> stop, return 1);
     then start the workers (logs/<i>.log);
  5. a child that fails to start is a child failure;
  6. run until the timer, Ctrl-C, SIGTERM, SIGHUP or a failed child; then
     STOP, wait `grace` seconds, kill survivors;
  7. remove our lock; 0 on a timer/interrupt stop with every child exiting 0,
     else 1 (the failed child is named on stderr). 2 = the run is locked.

Children run in their own session, so a terminal Ctrl-C reaches only the
launcher, which then stops them cleanly through STOP.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from tiltaz.config import load_config

LOCK_NAME = "run_local.lock"
# How long an unreadable lock is re-read before it counts as stale: another
# launcher may have created it and not yet written its pid.
_LOCK_READ_PATIENCE = 0.5
# Longest sleep while waiting for readiness / for children to exit.
_SLICE = 0.05


def _emit(msg):
    """One stderr status message, tolerating a dead terminal (R85).

    When a controlling tty hangs up — an SSH session closing — writes to it
    fail with EIO. That must never interrupt the shutdown path: a message
    that cannot be delivered is dropped, so STOP, the grace wait, the kill
    and the lock release always run."""
    try:
        print(msg, file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass


def build_commands(config_path, run_dir, workers, device):
    """[trainer, worker local0, ..., worker local<K-1>] as argv lists."""
    config_path, run_dir = str(config_path), str(run_dir)
    cmds = [[sys.executable, "-m", "tiltaz.train", run_dir, "--init", config_path,
             "--device", str(device)]]
    for i in range(int(workers)):
        cmds.append([sys.executable, "-m", "tiltaz.selfplay", run_dir,
                     "--worker", f"local{i}", "--seed", str(i)])
    return cmds


# --- lock -----------------------------------------------------------------------


def _create_lock(lock):
    """Exclusive create; True if we now hold the lock, False if it exists."""
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        return False
    try:
        os.write(fd, json.dumps({"pid": os.getpid()}).encode("utf-8"))
    finally:
        os.close(fd)
    return True


def _lock_pid(lock):
    """The pid in the lock file, or None if it is missing/unreadable.

    An empty or partial file is re-read for a moment (its creator may still
    be writing it) before it is reported unreadable."""
    deadline = time.monotonic() + _LOCK_READ_PATIENCE
    while True:
        try:
            with open(lock, encoding="utf-8") as f:
                data = json.loads(f.read())
            pid = data["pid"]
            if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
                return pid
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if time.monotonic() >= deadline:
            return None
        time.sleep(_SLICE)


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by someone else
    return True


def _acquire_lock(lock):
    """SPEC step 1. True if acquired; False means return 2."""
    # The run directory provides a stable inode while stale lock files are replaced.
    fd = os.open(lock.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if _create_lock(lock):
            return True
        pid = _lock_pid(lock)
        if pid is not None and _pid_alive(pid):
            return False
        try:
            os.unlink(lock)
        except FileNotFoundError:
            pass
        return _create_lock(lock)  # retried exactly once
    finally:
        os.close(fd)


def _release_lock(lock):
    try:
        with open(lock, encoding="utf-8") as f:
            data = json.loads(f.read())
    except (OSError, ValueError):
        return
    if data == {"pid": os.getpid()}:
        try:
            os.unlink(lock)
        except FileNotFoundError:
            pass


# --- children -------------------------------------------------------------------


def _role(i):
    return "trainer" if i == 0 else "worker"


# The signals that must stop the run: Ctrl-C plus the ones a remote launcher
# receives (R80: `kill <pid>` sends SIGTERM, a closing SSH session sends
# SIGHUP). The children run in their own session, so only these ever reach
# the launcher itself.
_STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def _install_stop_signals():
    """Route SIGTERM and SIGHUP into the KeyboardInterrupt shutdown path.

    Without this, SIGTERM/SIGHUP kill the launcher before `_stop_all` or the
    `finally` runs: the trainer and workers keep running with no STOP written,
    and the next launcher sees a dead lock pid and starts a second trainer on
    the same run dir (two trainers racing on checkpoints, latest.json and the
    ledger). Installed by `main()` only, never by `supervise`, so the threaded
    tests keep their behaviour. A deliberate divergence from Hex M10b.

    A signal that is already ignored is left ignored (R86: `nohup` starts the
    launcher with SIGHUP set to SIG_IGN, and overwriting that would defeat
    the very logout-survival nohup exists for). SIGTERM is handled whenever
    it is not ignored.
    """
    def _interrupt(signum, frame):
        raise KeyboardInterrupt

    for sig in (signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(sig) is not signal.SIG_IGN:
            signal.signal(sig, _interrupt)


def _start(cmd, log_path):
    with open(log_path, "ab") as log:
        return subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True)


def _start_tracked(procs, i, cmd, log_path):
    """Defer the main thread's stop signals until the child is tracked.

    A signal arriving mid-spawn would run the interrupt path before the new
    child is in `procs`, so it could never be stopped (R80: SIGTERM and SIGHUP
    on top of SIGINT). Whatever arrived is replayed to the previous handler
    after the restore.
    """
    if threading.current_thread() is not threading.main_thread():
        procs[i] = _start(cmd, log_path)
        return

    previous = {sig: signal.getsignal(sig) for sig in _STOP_SIGNALS}
    deferred = {sig: handler for sig, handler in previous.items()
                if callable(handler)}
    if not deferred:
        procs[i] = _start(cmd, log_path)
        return

    pending = []

    def defer(signum, frame):
        pending.append((signum, frame))

    try:
        for sig in deferred:
            signal.signal(sig, defer)
        procs[i] = _start(cmd, log_path)
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        for signum, frame in pending:
            handler = previous[signum]
            if callable(handler):  # only deferred signals can be pending
                handler(signum, frame)


def _touch_stop(stop):
    with open(stop, "w", encoding="utf-8") as f:
        f.write("run_local\n")


def _stop_all(procs, stop, grace):
    """SPEC step 6: STOP, wait up to `grace` s, then kill survivors."""
    _touch_stop(stop)
    deadline = time.monotonic() + grace
    try:
        while any(p.poll() is None for p in procs.values()):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(_SLICE, remaining))
    except KeyboardInterrupt:
        pass  # a second Ctrl-C: skip the rest of the grace period
    for i, p in procs.items():
        if p.poll() is None:
            _emit(f"run_local: child {i} ({_role(i)}) ignored STOP for {grace} s; killing it")
            p.kill()
    for p in procs.values():
        p.wait()


def _report(procs, cmds):
    """Name every child that did not exit 0; True if all exited 0."""
    ok = True
    for i, p in procs.items():
        if p.returncode != 0:
            ok = False
            _emit(f"run_local: child {i} ({_role(i)}) exited with code {p.returncode}: "
                  f"{' '.join(cmds[i])}")
    return ok


def supervise(cmds, run_dir, minutes, poll=1.0, grace=60, ready_timeout=120):
    """Run `cmds` (index 0 = trainer) under the SPEC M15 protocol.

    Returns 0 (timer / interrupt stop, all children exited 0), 1 (a child
    failed, could not start, or the trainer never got ready) or 2 (another
    live launcher holds the run's lock; nothing was touched).
    `minutes=None` runs until Ctrl-C or a child failure."""
    run = Path(run_dir)
    lock = run / LOCK_NAME
    if not _acquire_lock(lock):
        holder = _lock_pid(lock)
        _emit(f"run_local: {run} is locked by pid {holder}; not starting")
        return 2
    try:
        return _supervise_locked(cmds, run, minutes, poll, grace, ready_timeout)
    finally:
        _release_lock(lock)


def _supervise_locked(cmds, run, minutes, poll, grace, ready_timeout):
    stop = run / "STOP"
    latest = run / "latest.json"
    logs = run / "logs"
    try:
        stop.unlink()
    except FileNotFoundError:
        pass
    procs = {}  # index -> Popen, in start order

    # Step 3/5: the trainer.
    try:
        logs.mkdir(parents=True, exist_ok=True)
        _start_tracked(procs, 0, cmds[0], logs / "0.log")
    except KeyboardInterrupt:
        _stop_all(procs, stop, grace)
        return 0 if _report(procs, cmds) else 1
    except OSError as exc:
        _emit(f"run_local: child 0 (trainer) failed to start: {exc}")
        _touch_stop(stop)
        return 1

    # Step 4: readiness.
    interrupted = False
    t0 = time.monotonic()
    try:
        while not latest.exists():
            if procs[0].poll() is not None:
                _emit(f"run_local: child 0 (trainer) exited with code {procs[0].returncode} "
                      f"before publishing latest.json")
                _stop_all(procs, stop, grace)
                return 1
            if time.monotonic() - t0 >= ready_timeout:
                _emit(f"run_local: child 0 (trainer) not ready after {ready_timeout} s "
                      f"(no latest.json); stopping")
                _stop_all(procs, stop, grace)
                return 1
            time.sleep(min(_SLICE, poll))
    except KeyboardInterrupt:
        interrupted = True

    # Step 4 (cont.) / 5: the workers.
    failed = False
    if not interrupted:
        for i in range(1, len(cmds)):
            try:
                _start_tracked(procs, i, cmds[i], logs / f"{i}.log")
            except OSError as exc:
                _emit(f"run_local: child {i} ({_role(i)}) failed to start: {exc}: "
                      f"{' '.join(cmds[i])}")
                failed = True
                break
            except KeyboardInterrupt:
                interrupted = True
                break

    # Step 6: run.
    if not failed and not interrupted:
        deadline = None if minutes is None else time.monotonic() + float(minutes) * 60.0
        try:
            while True:
                codes = {i: p.poll() for i, p in procs.items()}
                if any(c not in (None, 0) for c in codes.values()):
                    failed = True
                    break
                if all(c is not None for c in codes.values()):
                    break  # everyone exited 0 on their own
                if deadline is None:
                    time.sleep(poll)
                    continue
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(poll, remaining))
        except KeyboardInterrupt:
            interrupted = True
        if interrupted:
            _emit("run_local: interrupted; stopping")

    _stop_all(procs, stop, grace)
    # Step 7.
    ok = _report(procs, cmds)
    return 0 if ok and not failed else 1


def _default_workers():
    return max(1, (os.cpu_count() or 2) - 1)


def main(argv=None):
    _install_stop_signals()  # R80: kill/SIGHUP must shut the run down cleanly
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True, help="configs/<x>.toml")
    parser.add_argument("--workers", type=int, default=None,
                        help="self-play workers (default: CPU count - 1, at least 1)")
    parser.add_argument("--minutes", type=float, default=None,
                        help="stop after this many minutes (default: run until Ctrl-C)")
    parser.add_argument("--device", choices=("cpu", "cuda"), default=None,
                        help="trainer device (default: cuda if available, else cpu)")
    args = parser.parse_args(argv)
    workers = _default_workers() if args.workers is None else args.workers
    if workers < 0:
        parser.error("--workers must be >= 0")
    if args.minutes is not None and not args.minutes > 0:
        parser.error("--minutes must be > 0")
    config_path = Path(args.config).resolve()
    try:
        cfg = load_config(config_path)
    except (OSError, ValueError) as exc:
        parser.error(f"bad config {config_path}: {exc}")
    device = args.device
    if device is None:
        import torch  # only needed to pick the default device

        device = "cuda" if torch.cuda.is_available() else "cpu"
    run_dir = Path(__file__).resolve().parents[1] / "runs" / cfg["run"]
    run_dir.mkdir(parents=True, exist_ok=True)
    cmds = build_commands(str(config_path), str(run_dir), workers, device)
    print(f"run_local: run {cfg['run']} in {run_dir}: trainer on {device}, {workers} worker(s)",
          flush=True)
    return supervise(cmds, str(run_dir), args.minutes)


if __name__ == "__main__":
    sys.exit(main())