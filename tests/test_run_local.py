"""Own unit tests for `scripts/run_local.py` beyond the M15 grader.

R80: SIGTERM (`kill <pid>`) and SIGHUP (a closing SSH session) must reach the
launcher and shut the run down through the interrupt path — STOP written,
grace wait, survivors killed, lock released — instead of killing the launcher
and leaving the trainer and workers running.
R81(a): two `_acquire_lock` contenders on the same dead-pid lock give exactly
one winner (the stale read/unlink/create is serialised by the directory flock).
"""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from scripts import run_local

REPO = Path(__file__).resolve().parents[1]


# --- R80: a stop signal to the launcher shuts the run down -----------------------

FAKE_TRAINER = r"""
import json, os, sys, time
run, pidfile, delay = sys.argv[1], sys.argv[2], float(sys.argv[3])
with open(pidfile, "w") as f:
    f.write(str(os.getpid()))
t0 = time.time()
while time.time() - t0 < delay:
    time.sleep(0.02)
tmp = os.path.join(run, ".tmp_latest.json.fake")
with open(tmp, "w") as f:
    json.dump({"step": 0, "file": "ckpt_0000000.pt", "sha256": "0" * 64,
               "rows": 4, "cols": 4}, f)
os.replace(tmp, os.path.join(run, "latest.json"))
stop = os.path.join(run, "STOP")
while not os.path.exists(stop):
    time.sleep(0.02)
"""

FAKE_WORKER = r"""
import os, sys, time
run, pidfile = sys.argv[1], sys.argv[2]
with open(pidfile, "w") as f:
    f.write(str(os.getpid()))
stop = os.path.join(run, "STOP")
while not os.path.exists(stop):
    time.sleep(0.02)
"""


def _pid_gone(pid):
    """True when the process no longer runs (a zombie counts as gone)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    try:
        status = Path(f"/proc/{pid}/status").read_text()
    except OSError:
        return True
    return any(line.startswith("State:") and "Z" in line.split()[1]
               for line in status.splitlines())


def _wait_gone(pid, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _pid_gone(pid):
            return True
        time.sleep(0.05)
    return _pid_gone(pid)


@pytest.mark.parametrize("stop_signal", [signal.SIGTERM, signal.SIGHUP])
def test_launcher_stop_signal_runs_the_interrupt_path(tmp_path, stop_signal):
    """R80: SIGTERM/SIGHUP to the launcher must stop everything cleanly.

    The launcher subprocess installs the stop signals (as `main()` does) and
    supervises fake children that loop until STOP. Once the trainer has
    published latest.json and the worker has started, the test signals the
    launcher: it must exit 0, write STOP, release the lock, and every fake
    child must have exited on its own (they are in their own session, so only
    STOP can end them).
    """
    run = tmp_path / "run"
    run.mkdir()
    trainer_pidfile = tmp_path / "trainer.pid"
    worker_pidfile = tmp_path / "worker.pid"
    cmds = [
        [sys.executable, "-c", FAKE_TRAINER, str(run), str(trainer_pidfile), "0.5"],
        [sys.executable, "-c", FAKE_WORKER, str(run), str(worker_pidfile)],
    ]
    launcher = (
        "import sys\n"
        f"sys.path.insert(0, {str(REPO)!r})\n"
        "from scripts import run_local\n"
        "run_local._install_stop_signals()\n"
        f"cmds = {cmds!r}\n"
        f"rc = run_local.supervise(cmds, {str(run)!r}, None, poll=0.05,"
        " grace=10, ready_timeout=60)\n"
        "sys.exit(rc)\n"
    )
    env = dict(os.environ, PYTHONPATH=str(REPO))
    proc = subprocess.Popen([sys.executable, "-c", launcher], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and not (run / "latest.json").exists():
            if proc.poll() is not None:
                out, err = proc.communicate()
                pytest.fail(f"launcher died before ready: {err.decode(errors='replace')}")
            time.sleep(0.05)
        assert (run / "latest.json").exists(), "the fake trainer never got ready"
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and not worker_pidfile.exists():
            if proc.poll() is not None:
                out, err = proc.communicate()
                pytest.fail(f"launcher died before the worker started: "
                            f"{err.decode(errors='replace')}")
            time.sleep(0.05)
        assert worker_pidfile.exists(), "the worker never started"
        time.sleep(0.3)  # let the launcher settle in its run loop
        proc.send_signal(stop_signal)
        _, err = proc.communicate(timeout=60)
        assert proc.returncode == 0, f"launcher exited {proc.returncode}: {err.decode()}"
        assert (run / "STOP").exists(), "the stop signal never reached the STOP path"
        assert not (run / "run_local.lock").exists(), "the lock was not released"
        for pidfile in (trainer_pidfile, worker_pidfile):
            pid = int(pidfile.read_text())
            assert _wait_gone(pid), f"fake child {pid} is still running"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


# --- R81(a): two lock contenders on a stale lock ---------------------------------


def test_two_acquire_contenders_on_a_stale_lock_give_exactly_one_winner(tmp_path, monkeypatch):
    """Two threads race `_acquire_lock` on a lock whose pid is dead. The first
    caller is held inside `_lock_pid` by a barrier (the test thread is its
    second party), so the stale read/unlink/create of both contenders is
    serialised by the directory flock: exactly one gets True, and the lock
    ends up holding the winner's (the test process's) pid."""
    lock = tmp_path / run_local.LOCK_NAME
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    lock.write_text(json.dumps({"pid": dead.pid}))

    barrier = threading.Barrier(2, timeout=30)
    real_lock_pid = run_local._lock_pid
    gated = []

    def slow_pid(path):
        if not gated:
            gated.append(True)
            barrier.wait()
        return real_lock_pid(path)

    monkeypatch.setattr(run_local, "_lock_pid", slow_pid)
    results: list = [None, None]

    def go(i):
        results[i] = run_local._acquire_lock(lock)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    barrier.wait()  # release the contender held inside the stale path
    for t in threads:
        t.join(60)
    assert not any(t.is_alive() for t in threads), "a contender never returned"
    assert results.count(True) == 1 and results.count(False) == 1, results
    assert json.loads(lock.read_text()) == {"pid": os.getpid()}