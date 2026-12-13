"""Own unit tests for `scripts/run_local.py` beyond the M15 grader.

R80: SIGTERM (`kill <pid>`) and SIGHUP (a closing SSH session) must reach the
launcher and shut the run down through the interrupt path — STOP written,
grace wait, survivors killed, lock released — instead of killing the launcher
and leaving the trainer and workers running.
R81(a): two `_acquire_lock` contenders on the same dead-pid lock give exactly
one winner (the stale read/unlink/create is serialised by the directory flock).
R85: a hung-up controlling terminal (SSH session closing) must not skip the
shutdown path: every stderr write fails with EIO, and the messages are dropped
instead of raising, so STOP, the kill and the lock release still run.
R86: `_install_stop_signals` leaves an already-ignored signal ignored, so
`nohup`-launched launchers survive logout.
"""

import json
import os
import pty
import signal
import subprocess
import sys
import termios
import threading
import time
import fcntl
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


# --- R85: a hung-up terminal must not skip the shutdown --------------------------


def test_hung_up_terminal_does_not_skip_the_shutdown(tmp_path):
    """R85: when the controlling terminal hangs up (an SSH session closing),
    every write to stderr fails with EIO. The launcher must still run the
    whole interrupt path: STOP written, grace wait, children killed or
    exited, lock released — the undeliverable messages are dropped.

    The launcher subprocess becomes its own session leader, makes the pty
    slave its controlling terminal, and supervises the M15-style fake
    children. Closing the master hangs the terminal up: SIGHUP reaches the
    launcher (its stop-signal handler raises KeyboardInterrupt) and every
    later stderr write raises OSError.
    """
    run = tmp_path / "run"
    run.mkdir()
    trainer_pidfile = tmp_path / "trainer.pid"
    worker_pidfile = tmp_path / "worker.pid"
    cmds = [
        [sys.executable, "-c", FAKE_TRAINER, str(run), str(trainer_pidfile), "0.5"],
        [sys.executable, "-c", FAKE_WORKER, str(run), str(worker_pidfile)],
    ]
    master, slave = pty.openpty()
    slave_path = os.ttyname(slave)
    launcher = (
        "import os, sys\n"
        "os.setsid()\n"
        f"fd = os.open({slave_path!r}, os.O_RDWR)\n"
        "os.dup2(fd, 0); os.dup2(fd, 1); os.dup2(fd, 2)\n"
        "if fd > 2:\n"
        "    os.close(fd)\n"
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
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and not (run / "latest.json").exists():
            if proc.poll() is not None:
                pytest.fail("launcher died before the trainer got ready")
            time.sleep(0.05)
        assert (run / "latest.json").exists(), "the fake trainer never got ready"
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and not worker_pidfile.exists():
            if proc.poll() is not None:
                pytest.fail("launcher died before the worker started")
            time.sleep(0.05)
        assert worker_pidfile.exists(), "the worker never started"
        time.sleep(0.3)  # let the launcher settle in its run loop
        os.close(master)  # hang the terminal up: SIGHUP + EIO on every write
        try:
            rc = proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            pytest.fail("the launcher never exited after the hangup")
        # The real guarantees come first: STOP written, lock released, every
        # fake child exited on its own.
        assert (run / "STOP").exists(), "the hangup skipped the STOP path"
        assert not (run / "run_local.lock").exists(), "the lock was not released"
        for pidfile in (trainer_pidfile, worker_pidfile):
            pid = int(pidfile.read_text())
            assert _wait_gone(pid), f"fake child {pid} is still running"
        # rc is 0 when the orderly shutdown completed. It can also be 120:
        # Python's final flush of the now-dead stdout/stderr raises EIO at
        # interpreter exit, which is a tty artifact, not a launcher failure
        # (the shutdown path above already ran to completion).
        assert rc in (0, 120), f"launcher exited {rc}"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        try:
            os.close(master)
        except OSError:
            pass
        os.close(slave)


# --- R86: an ignored signal stays ignored (nohup) ---------------------------------


def test_install_stop_signals_keeps_an_ignored_signal_ignored():
    """R86: `nohup` starts the launcher with SIGHUP set to SIG_IGN. The stop
    handler must not overwrite that (it would stop the run at logout, the
    very thing nohup exists to prevent); SIGTERM is still handled."""
    prev = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGHUP)}
    try:
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        run_local._install_stop_signals()
        assert signal.getsignal(signal.SIGHUP) is signal.SIG_IGN, \
            "SIGHUP was SIG_IGN (nohup) and got overwritten"
        assert callable(signal.getsignal(signal.SIGTERM)), \
            "SIGTERM did not get the stop handler"
    finally:
        for sig, handler in prev.items():
            signal.signal(sig, handler)


# --- R87: main() installs the stop signals ----------------------------------------


def test_main_installs_the_stop_signals(tmp_path, monkeypatch):
    """R87 (nit): nothing checked that `main()` installs the stop signals at
    all. Monkeypatch `supervise` (which records the handlers it sees) and
    `build_commands`, run `main()` on a temp config, and assert both SIGTERM
    and SIGHUP carry the stop handler afterwards."""
    seen = {}

    def fake_supervise(cmds, run_dir, minutes, poll=1.0, grace=60, ready_timeout=120):
        seen["term"] = signal.getsignal(signal.SIGTERM)
        seen["hup"] = signal.getsignal(signal.SIGHUP)
        return 0

    monkeypatch.setattr(run_local, "supervise", fake_supervise)
    monkeypatch.setattr(run_local, "build_commands",
                        lambda config_path, run_dir, workers, device: [["fake"]])
    # Keep the run directory inside tmp_path, not the repo's runs/.
    monkeypatch.setattr(run_local, "__file__",
                        str(tmp_path / "scripts" / "run_local.py"))
    cfg = tmp_path / "m15sig.toml"
    cfg.write_text('run = "m15sig"\nrows = 4\ncols = 4\ntilt_intervals = [0]\n')
    prev = {sig: signal.getsignal(sig)
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
    try:
        rc = run_local.main(["--config", str(cfg), "--workers", "1",
                             "--device", "cpu"])
        assert rc == 0
        for key in ("term", "hup"):
            handler = seen[key]
            assert callable(handler) and handler not in (signal.SIG_IGN, signal.SIG_DFL), \
                f"signal {key} did not get the stop handler from main()"
    finally:
        for sig, handler in prev.items():
            signal.signal(sig, handler)