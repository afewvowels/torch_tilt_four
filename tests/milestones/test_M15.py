"""M15 launcher and benchmark acceptance checks, ported from Hex M10b."""

import importlib.util
import itertools
import json
import math
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from tiltaz.config import load_config
from tiltaz.selfplay import read_shard, validate_shard

REPO = Path(__file__).resolve().parents[2]
TINY = REPO / "configs" / "tilt_4x4.toml"


_LOADED = itertools.count()


def _load_script(name, path=None, monkeypatch=None):
    """Load a script as a module under a unique name, registered in
    sys.modules while it executes and afterwards (module-level dataclasses
    need that). With ``monkeypatch`` the entry is removed at test teardown;
    otherwise the caller pops ``sys.modules[module.__name__]``."""
    path = Path(path) if path else REPO / "scripts" / f"{name}.py"
    assert path.is_file(), f"{path} does not exist"
    unique = f"_m15_{name}_{next(_LOADED)}"
    spec = importlib.util.spec_from_file_location(unique, path)
    module = importlib.util.module_from_spec(spec)
    if monkeypatch is not None:
        monkeypatch.setitem(sys.modules, unique, module)
    else:
        sys.modules[unique] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(unique, None)
        raise
    return module


@pytest.fixture(scope="module")
def run_local():
    module = _load_script("run_local")
    yield module
    sys.modules.pop(module.__name__, None)


@pytest.fixture
def lock_opens(monkeypatch):
    """Pass-through recorder of every ``os.open`` call on a run_local.lock:
    a list of (path, flags)."""
    calls = []
    real = os.open

    def recording(path, flags, *args, **kwargs):
        if os.path.basename(os.fspath(path)) == "run_local.lock":
            calls.append((os.fspath(path), flags))
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", recording)
    return calls


def _assert_exclusive_creates(calls):
    """SPEC step 1: the lock is created with os.open(O_CREAT | O_EXCL | O_WRONLY).
    Every os.open on the lock that creates or writes must be exclusive
    (read-only opens, e.g. to read a holder's pid, are fine)."""
    writing = [f for _, f in calls
               if f & (os.O_CREAT | os.O_WRONLY | os.O_RDWR | os.O_TRUNC)]
    assert writing, "the lock was never created with os.open"
    for flags in writing:
        assert flags & os.O_CREAT and flags & os.O_EXCL and flags & os.O_WRONLY, (
            f"a non-exclusive os.open on run_local.lock (flags {flags:#o})"
        )


# --- fake children --------------------------------------------------------------

FAKE_TRAINER = r"""
import json, os, sys, time
run, delay, log, mode = sys.argv[1], float(sys.argv[2]), sys.argv[3], sys.argv[4]
def note(text):
    with open(log, "a") as f:
        f.write(text + "\n")
stop = os.path.join(run, "STOP")
def stale():
    try:
        with open(stop) as f:
            return int(f.read() == "left over")
    except OSError:
        return 0
note("start %r %d %d" % (time.time(), os.getpid(), stale()))
if mode == "fail":
    sys.exit(1)
written = mode == "never"
t0 = time.time()
while True:
    if not written and time.time() - t0 >= delay:
        tmp = os.path.join(run, ".tmp_latest.json.fake")
        with open(tmp, "w") as f:
            json.dump({"step": 0, "file": "ckpt_0000000.pt", "sha256": "0" * 64,
                       "rows": 4, "cols": 4}, f)
        os.replace(tmp, os.path.join(run, "latest.json"))
        written = True
    if mode == "failafter" and written and time.time() - t0 >= delay + 2.0:
        sys.exit(1)
    if os.path.exists(stop) and mode != "ignore":
        note("stop %r" % time.time())
        sys.exit(0)
    time.sleep(0.02)
"""

FAKE_WORKER = r"""
import os, sys, time
run, log, mode = sys.argv[1], sys.argv[2], sys.argv[3]
def note(text):
    with open(log, "a") as f:
        f.write(text + "\n")
stop = os.path.join(run, "STOP")
def stale():
    try:
        with open(stop) as f:
            return int(f.read() == "left over")
    except OSError:
        return 0
note("start %r %d %d" % (time.time(), os.getpid(), stale()))
if mode == "fail":
    sys.exit(1)
if mode == "ignore":
    # Ignores STOP and SIGTERM, so only a SIGKILL ends it; writes a heartbeat
    # every 20 ms so the test can see how long it lived after STOP.
    import signal
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    while True:
        note("beat %r" % time.time())
        time.sleep(0.02)
while True:
    if os.path.exists(stop):
        note("stop %r" % time.time())
        sys.exit(0)
    time.sleep(0.02)
"""


def _trainer_cmd(run, log, delay=0.0, mode="ok"):
    return [sys.executable, "-c", FAKE_TRAINER, str(run), str(delay), str(log), mode]


def _worker_cmd(run, log, mode="ok"):
    return [sys.executable, "-c", FAKE_WORKER, str(run), str(log), mode]


def _events(log):
    """[(kind, time, pid-or-None, stop_flag-or-None)] from a fake child's log.

    ``start`` lines carry the pid and whether STOP existed at start (0/1)."""
    if not Path(log).exists():
        return []
    out = []
    for line in Path(log).read_text().splitlines():
        parts = line.split()
        out.append((parts[0], float(parts[1]),
                    int(parts[2]) if len(parts) > 2 else None,
                    int(parts[3]) if len(parts) > 3 else None))
    return out


def _starts(log):
    return [e for e in _events(log) if e[0] == "start"]


def _stops(log):
    return [e for e in _events(log) if e[0] == "stop"]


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


def _wait_gone(pid, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _pid_gone(pid):
            return True
        time.sleep(0.05)
    return _pid_gone(pid)


@pytest.fixture
def run(tmp_path):
    d = tmp_path / "fake"
    d.mkdir()
    yield d
    # Cleanup even when an assertion failed: stop every fake child that may
    # still be running (STOP first, then SIGKILL any pid from the logs).
    try:
        (d / "STOP").touch()
    except OSError:
        pass
    for log in tmp_path.glob("*.log"):
        for _, _, pid, _ in _starts(log):
            if pid and not _pid_gone(pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass


def _logs(tmp_path, k):
    return tmp_path / "trainer.log", [tmp_path / f"worker{i}.log" for i in range(k)]


# --- acceptance: readiness ------------------------------------------------------


def test_workers_start_only_after_latest_json_exists(run_local, run, tmp_path):
    tlog, wlogs = _logs(tmp_path, 2)
    cmds = [_trainer_cmd(run, tlog, delay=1.0)] + [_worker_cmd(run, w) for w in wlogs]
    rc = run_local.supervise(cmds, str(run), 0.02, poll=0.05, grace=5, ready_timeout=30)
    assert rc == 0
    latest_mtime = (run / "latest.json").stat().st_mtime
    trainer_start = _starts(tlog)[0][1]
    assert latest_mtime >= trainer_start + 0.9, "fake trainer delay not honoured"
    for w in wlogs:
        starts = _starts(w)
        assert len(starts) == 1, f"{w.name}: worker must start exactly once"
        assert starts[0][1] >= latest_mtime, (
            f"{w.name} started at {starts[0][1]} before latest.json "
            f"(mtime {latest_mtime})"
        )
        assert _stops(w), f"{w.name} never saw STOP"


def test_trainer_exiting_before_ready_returns_1_and_starts_no_worker(run_local, run, tmp_path):
    tlog, wlogs = _logs(tmp_path, 2)
    cmds = [_trainer_cmd(run, tlog, mode="fail")] + [_worker_cmd(run, w) for w in wlogs]
    t0 = time.monotonic()
    rc = run_local.supervise(cmds, str(run), 1.0, poll=0.1, grace=5, ready_timeout=30)
    assert rc == 1
    assert time.monotonic() - t0 < 20, "must not wait out ready_timeout after the trainer died"
    assert len(_starts(tlog)) == 1
    for w in wlogs:
        assert not _starts(w), f"{w.name} was started although the trainer never got ready"
    assert not (run / "run_local.lock").exists()


def test_ready_timeout_returns_1_and_stops_the_trainer(run_local, run, tmp_path):
    tlog, wlogs = _logs(tmp_path, 1)
    cmds = [_trainer_cmd(run, tlog, mode="never"), _worker_cmd(run, wlogs[0])]
    t0 = time.monotonic()
    rc = run_local.supervise(cmds, str(run), 1.0, poll=0.1, grace=5, ready_timeout=1)
    elapsed = time.monotonic() - t0
    assert rc == 1
    assert 0.9 <= elapsed < 15, f"ready_timeout=1 should end readiness in ~1 s, took {elapsed:.1f}"
    assert not _starts(wlogs[0]), "worker started without latest.json"
    (start,) = _starts(tlog)
    assert _wait_gone(start[2], 2.0), "trainer still running after supervise returned"
    assert (run / "STOP").exists(), "the trainer is stopped as in step 6 (STOP created)"
    assert len(_stops(tlog)) == 1, "trainer should exit cooperatively on STOP"
    assert not (run / "run_local.lock").exists()


# --- acceptance: spawn failure --------------------------------------------------


def test_spawn_failure_returns_1_creates_stop_and_stops_trainer(run_local, run, tmp_path):
    tlog, wlogs = _logs(tmp_path, 1)
    missing = str(tmp_path / "no-such-dir" / "no-such-executable")
    cmds = [_trainer_cmd(run, tlog), [missing, "--worker", "x"], _worker_cmd(run, wlogs[0])]
    t0 = time.monotonic()
    rc = run_local.supervise(cmds, str(run), 1.0, poll=0.1, grace=5, ready_timeout=30)
    assert rc == 1
    assert time.monotonic() - t0 < 20, "a spawn failure must stop the run, not wait for the timer"
    assert (run / "STOP").exists()
    (start,) = _starts(tlog)
    assert _wait_gone(start[2], 2.0), "trainer still running"
    assert _stops(tlog), "trainer should have seen STOP and exited"
    assert not (run / "run_local.lock").exists()
    # Whatever started after the failure (if anything) must be stopped too.
    for _, _, pid, _ in _starts(wlogs[0]):
        assert _wait_gone(pid, 2.0)


# --- acceptance: lock ------------------------------------------------------------


def test_simultaneous_supervise_exactly_one_runs(run_local, run, tmp_path, lock_opens):
    tlog, wlogs = _logs(tmp_path, 1)
    cmds = [_trainer_cmd(run, tlog), _worker_cmd(run, wlogs[0])]
    barrier = threading.Barrier(2)
    results = [None, None]
    errors = []

    def go(i):
        try:
            barrier.wait()
            results[i] = run_local.supervise(cmds, str(run), 0.02, poll=0.05,
                                             grace=5, ready_timeout=30)
        except BaseException as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert not errors, errors
    assert sorted(results) == [0, 2], f"expected one 0 and one 2, got {results}"
    assert len(_starts(tlog)) == 1, "the trainer must be started exactly once"
    assert len(_starts(wlogs[0])) == 1, "the worker must be started exactly once"
    assert not (run / "run_local.lock").exists()
    # One race can pass by luck with a check-then-create lock; the SPEC fixes
    # an exclusive create, so require it on every creating open.
    _assert_exclusive_creates(lock_opens)
    assert sum(1 for _, f in lock_opens if f & os.O_EXCL) >= 2, (
        "both launchers must try the exclusive create"
    )


def test_second_supervise_while_first_runs_returns_2_and_starts_nothing(run_local, run, tmp_path):
    tlog, wlogs = _logs(tmp_path, 1)
    cmds = [_trainer_cmd(run, tlog), _worker_cmd(run, wlogs[0])]
    first = {}
    t = threading.Thread(target=lambda: first.setdefault(
        "rc", run_local.supervise(cmds, str(run), 0.02, poll=0.05, grace=5, ready_timeout=30)))
    t.start()
    try:
        deadline = time.monotonic() + 20
        while not _starts(wlogs[0]) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert _starts(wlogs[0]), "first launcher never started its worker"
        lock = run / "run_local.lock"
        assert json.loads(lock.read_text()) == {"pid": os.getpid()}
        tlog2, wlogs2 = tmp_path / "t2.log", [tmp_path / "w2.log"]
        cmds2 = [_trainer_cmd(run, tlog2), _worker_cmd(run, wlogs2[0])]
        rc2 = run_local.supervise(cmds2, str(run), 0.02, poll=0.1, grace=5, ready_timeout=30)
        assert rc2 == 2
        assert not _starts(tlog2) and not _starts(wlogs2[0])
        assert json.loads(lock.read_text()) == {"pid": os.getpid()}
        assert not (run / "STOP").exists(), "the refused launcher must not touch STOP"
    finally:
        t.join(60)
    assert first.get("rc") == 0
    assert len(_starts(tlog)) == 1


def test_live_foreign_lock_returns_2_and_changes_nothing(run_local, run, tmp_path):
    tlog, wlogs = _logs(tmp_path, 1)
    holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        lock = run / "run_local.lock"
        lock.write_text(json.dumps({"pid": holder.pid}))
        (run / "STOP").write_text("stale")
        before = sorted(p.name for p in run.iterdir())
        rc = run_local.supervise([_trainer_cmd(run, tlog), _worker_cmd(run, wlogs[0])],
                                 str(run), 0.02, poll=0.1, grace=5, ready_timeout=30)
        assert rc == 2
        assert json.loads(lock.read_text()) == {"pid": holder.pid}
        assert (run / "STOP").read_text() == "stale", "step 2 must not run without the lock"
        assert sorted(p.name for p in run.iterdir()) == before
        assert not _starts(tlog) and not _starts(wlogs[0])
    finally:
        holder.kill()
        holder.wait()


@pytest.mark.parametrize("content", ["dead-pid", "garbage"])
def test_stale_lock_is_replaced(run_local, run, tmp_path, content, lock_opens):
    tlog, wlogs = _logs(tmp_path, 1)
    lock = run / "run_local.lock"
    if content == "dead-pid":
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        lock.write_text(json.dumps({"pid": dead.pid}))
    else:
        lock.write_text("not json {")
    seen = {}

    def watch():
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and "lock" not in seen:
            if _starts(wlogs[0]):
                try:
                    seen["lock"] = json.loads(lock.read_text())
                except (OSError, ValueError):
                    pass
            time.sleep(0.02)

    watcher = threading.Thread(target=watch)
    watcher.start()
    rc = run_local.supervise([_trainer_cmd(run, tlog), _worker_cmd(run, wlogs[0])],
                             str(run), 0.02, poll=0.05, grace=5, ready_timeout=30)
    watcher.join(30)
    assert rc == 0
    assert len(_starts(tlog)) == 1 and len(_starts(wlogs[0])) == 1
    assert seen.get("lock") == {"pid": os.getpid()}, "lock must hold our pid while running"
    assert not lock.exists()
    _assert_exclusive_creates(lock_opens)
    # The first exclusive create meets the stale lock; the one retry wins.
    assert sum(1 for _, f in lock_opens if f & os.O_EXCL) == 2, lock_opens


def test_stale_lock_retry_that_loses_returns_2(run_local, run, tmp_path, monkeypatch):
    """SPEC step 1: a dead-pid lock is removed and the O_EXCL create retried
    once; if another launcher takes the lock in between, return 2."""
    tlog, wlogs = _logs(tmp_path, 1)
    lock = run / "run_local.lock"
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    lock.write_text(json.dumps({"pid": dead.pid}))
    (run / "STOP").write_text("stale")
    holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    real = os.open
    excl_calls = []

    def racing(path, flags, *args, **kwargs):
        if os.path.basename(os.fspath(path)) == "run_local.lock" and flags & os.O_EXCL:
            excl_calls.append(flags)
            if len(excl_calls) == 2:
                # Another launcher wins the race just before our retry.
                lock.write_text(json.dumps({"pid": holder.pid}))
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", racing)
    try:
        rc = run_local.supervise([_trainer_cmd(run, tlog), _worker_cmd(run, wlogs[0])],
                                 str(run), 0.02, poll=0.1, grace=5, ready_timeout=30)
        monkeypatch.undo()
        assert len(excl_calls) == 2, f"expected one create and one retry, got {len(excl_calls)}"
        assert rc == 2
        assert not _starts(tlog) and not _starts(wlogs[0]), "a launcher without the lock started children"
        assert json.loads(lock.read_text()) == {"pid": holder.pid}, "the winner's lock was changed"
        assert (run / "STOP").read_text() == "stale", "step 2 must not run without the lock"
    finally:
        monkeypatch.undo()
        holder.kill()
        holder.wait()


def test_lock_not_removed_if_no_longer_ours(run_local, run, tmp_path):
    tlog, wlogs = _logs(tmp_path, 1)
    lock = run / "run_local.lock"
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        swapped = {}

        def swap_lock():
            # Swap only once the worker is seen running (supervise is then in
            # its run loop) and record when, so a late write can't recreate
            # the lock and hide an implementation that removes it regardless.
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if _starts(wlogs[0]):
                    lock.write_text(json.dumps({"pid": other.pid}))
                    swapped["at"] = time.monotonic()
                    return
                time.sleep(0.02)

        t = threading.Thread(target=swap_lock)
        t.start()
        run_local.supervise([_trainer_cmd(run, tlog), _worker_cmd(run, wlogs[0])],
                            str(run), 0.02, poll=0.05, grace=5, ready_timeout=30)
        returned = time.monotonic()
        t.join(30)
        assert "at" in swapped, "the worker never started, so the lock was never swapped"
        assert swapped["at"] < returned, "the lock was swapped only after supervise returned"
        assert lock.exists(), "a lock holding someone else's pid must not be removed"
        assert json.loads(lock.read_text()) == {"pid": other.pid}
    finally:
        other.kill()
        other.wait()


# --- acceptance: stopping ---------------------------------------------------------


def test_timer_stop_all_children_see_stop_and_return_0(run_local, run, tmp_path):
    tlog, wlogs = _logs(tmp_path, 2)
    cmds = [_trainer_cmd(run, tlog)] + [_worker_cmd(run, w) for w in wlogs]
    t0 = time.monotonic()
    rc = run_local.supervise(cmds, str(run), 0.02, poll=0.1, grace=5, ready_timeout=30)
    elapsed = time.monotonic() - t0
    assert rc == 0
    assert 1.0 <= elapsed < 15, f"minutes=0.02 is 1.2 s; supervise took {elapsed:.2f} s"
    assert (run / "STOP").exists()
    for log in [tlog, *wlogs]:
        assert len(_starts(log)) == 1, f"{log.name} must start once"
        assert len(_stops(log)) == 1, f"{log.name} must exit on STOP"
        assert _pid_gone(_starts(log)[0][2])
    assert not (run / "run_local.lock").exists()


@pytest.mark.parametrize("failing", ["worker", "trainer-after-ready"])
def test_child_failure_creates_stop_and_returns_1(run_local, run, tmp_path, failing, capfd):
    tlog, wlogs = _logs(tmp_path, 2)
    if failing == "worker":
        cmds = [_trainer_cmd(run, tlog), _worker_cmd(run, wlogs[0]),
                _worker_cmd(run, wlogs[1], mode="fail")]
        survivors = [tlog, wlogs[0]]
        failed_index, failed_log = 2, wlogs[1]
    else:
        # The trainer publishes latest.json, then exits 1 two seconds later
        # (well after readiness, so this is a run-time failure, not step 4).
        cmds = [_trainer_cmd(run, tlog, mode="failafter"), _worker_cmd(run, wlogs[0]),
                _worker_cmd(run, wlogs[1])]
        survivors = wlogs
        failed_index, failed_log = 0, tlog
    capfd.readouterr()
    t0 = time.monotonic()
    rc = run_local.supervise(cmds, str(run), 1.0, poll=0.1, grace=5, ready_timeout=30)
    elapsed = time.monotonic() - t0
    out = "".join(capfd.readouterr())
    assert rc == 1
    assert elapsed < 20, f"a failed child must end the run early (minutes=1), took {elapsed:.1f}"
    assert (run / "STOP").exists()
    for log in survivors:
        assert _stops(log), f"{log.name} did not see STOP"
        assert _pid_gone(_starts(log)[0][2])
    assert not (run / "run_local.lock").exists()
    # SPEC step 7: "name the failed child" (its index or its command; for the
    # trainer its role name counts too).
    # The index must sit next to a word that marks it as a child index (e.g.
    # "child 2", "worker #2", "cmds[2]", "index=2"); a bare "2" is not enough.
    # Printing the failed command counts too: its arguments include the log path.
    word = r"(?:child|worker|cmd|cmds|command|commands|index|idx|process|proc)"
    named = (
        re.search(rf"\b{word}\s*(?:\[|#|=|:|no\.?)?\s*{failed_index}\b", out, re.IGNORECASE)
        or str(failed_log) in out
    )
    if failing != "worker":
        named = named or re.search("trainer", out, re.IGNORECASE)
    assert named, (
        f"the failed child (index {failed_index}) is not named in the output: {out!r}"
    )


def test_keyboard_interrupt_stops_children_and_returns_0(run_local, run, tmp_path):
    tlog, wlogs = _logs(tmp_path, 2)
    cmds = [_trainer_cmd(run, tlog)] + [_worker_cmd(run, w) for w in wlogs]
    done = threading.Event()
    sent = threading.Event()

    def interrupt():
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not done.is_set():
            if all(_starts(w) for w in wlogs):
                time.sleep(0.3)
                if not done.is_set():
                    sent.set()
                    signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)
                return
            time.sleep(0.05)

    helper = threading.Thread(target=interrupt)
    helper.start()
    t0 = time.monotonic()
    try:
        rc = run_local.supervise(cmds, str(run), 1.0, poll=0.1, grace=5, ready_timeout=30)
    except KeyboardInterrupt:
        pytest.fail("supervise let KeyboardInterrupt escape instead of stopping the run")
    finally:
        done.set()
        helper.join(30)
    elapsed = time.monotonic() - t0
    assert sent.is_set(), "the workers never started, so no interrupt was sent"
    assert rc == 0
    assert elapsed < 20, f"an interrupt must end the run early (minutes=1), took {elapsed:.1f}"
    assert (run / "STOP").exists()
    for log in [tlog, *wlogs]:
        assert len(_stops(log)) == 1, f"{log.name} did not see STOP"
        assert _pid_gone(_starts(log)[0][2])
    assert not (run / "run_local.lock").exists()


def test_child_ignoring_stop_is_killed_after_grace(run_local, run, tmp_path):
    tlog, wlogs = _logs(tmp_path, 2)
    # wlogs[1] ignores STOP and SIGTERM and writes a heartbeat every 20 ms.
    cmds = [_trainer_cmd(run, tlog), _worker_cmd(run, wlogs[0]),
            _worker_cmd(run, wlogs[1], mode="ignore")]
    stop_seen = {}
    done = threading.Event()

    def watch_stop():
        while not done.is_set():
            if (run / "STOP").exists():
                stop_seen["t"] = time.time()
                return
            time.sleep(0.005)

    watcher = threading.Thread(target=watch_stop)
    watcher.start()
    t0 = time.monotonic()
    try:
        rc = run_local.supervise(cmds, str(run), 0.02, poll=0.1, grace=1, ready_timeout=30)
    finally:
        done.set()
        watcher.join(10)
    elapsed = time.monotonic() - t0
    (start,) = _starts(wlogs[1])
    assert _wait_gone(start[2], 2.0), (
        "the STOP/SIGTERM-ignoring child is still alive 2 s after supervise returned "
        "(it must be killed, not only terminated)"
    )
    assert not _stops(wlogs[1])
    assert _stops(wlogs[0]) and _stops(tlog)
    # When STOP appeared: the earliest of the watcher's sighting and its mtime.
    assert (run / "STOP").exists()
    stop_t = min(stop_seen.get("t", float("inf")), (run / "STOP").stat().st_mtime)
    beats = [e[1] for e in _events(wlogs[1]) if e[0] == "beat"]
    assert beats, "the ignoring child never wrote a heartbeat"
    assert beats[-1] >= stop_t + 0.8, (
        f"the ignoring child was killed {beats[-1] - stop_t:.2f} s after STOP; "
        "grace=1 means it gets about 1 s first"
    )
    assert elapsed < 15, f"took {elapsed:.2f} s"
    # A killed child did not exit 0, so by step 7 the result is 1.
    assert rc == 1
    assert not (run / "run_local.lock").exists()


def test_stale_stop_is_removed_at_start(run_local, run, tmp_path):
    tlog, wlogs = _logs(tmp_path, 1)
    (run / "STOP").write_text("left over")
    cmds = [_trainer_cmd(run, tlog), _worker_cmd(run, wlogs[0])]
    rc = run_local.supervise(cmds, str(run), 0.02, poll=0.05, grace=5, ready_timeout=30)
    assert rc == 0
    for log in (tlog, wlogs[0]):
        (start,) = _starts(log)
        assert start[3] == 0, f"{log.name} started while the stale STOP still existed"
        assert len(_stops(log)) == 1, f"{log.name} must exit exactly once, on the new STOP"


# --- acceptance: build_commands and the real launch -------------------------------


def test_build_commands_gives_the_exact_lists(run_local):
    cfg, rd = "/x/configs/smoke.toml", "/y/runs/smoke"
    for workers in (0, 1, 3):
        for device in ("cpu", "cuda"):
            cmds = run_local.build_commands(cfg, rd, workers, device)
            assert cmds[0] == [sys.executable, "-m", "tiltaz.train", rd, "--init", cfg,
                               "--device", device]
            assert len(cmds) == 1 + workers
            # SPEC names the worker f"local{i}" with seed str(i) but does not
            # fix where i starts; accept 0..K-1 or 1..K, consistently.
            for base in (0, 1):
                expected = [[sys.executable, "-m", "tiltaz.selfplay", rd,
                             "--worker", f"local{i}", "--seed", str(i)]
                            for i in range(base, base + workers)]
                if cmds[1:] == expected:
                    break
            else:
                pytest.fail(f"worker commands are not the SPEC lists: {cmds[1:]}")
            assert all(isinstance(a, str) for c in cmds for a in c)


def test_real_clean_directory_launch_produces_a_shard(run_local, tmp_path, monkeypatch):
    import torch

    # The shared test interpreter does not necessarily have tiltaz installed.
    monkeypatch.setenv("PYTHONPATH", str(REPO))
    monkeypatch.setenv("OMP_NUM_THREADS", "1")
    monkeypatch.chdir(tmp_path)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    src = tmp_path / "smoke.toml"
    shutil.copy(TINY, src)
    lines = [line for line in src.read_text().splitlines()
             if line.split("=")[0].strip() not in ("sims_selfplay", "games_per_shard")]
    src.write_text("\n".join(lines + ["sims_selfplay = 4", "games_per_shard = 1"]) + "\n")
    cfg = load_config(src)
    assert cfg["sims_selfplay"] == 4 and cfg["games_per_shard"] == 1 and cfg["run"] == "smoke"
    rd = tmp_path / "runs" / "smoke"
    rd.mkdir(parents=True)
    cmds = run_local.build_commands(str(src), str(rd), 1, device)
    rc = run_local.supervise(cmds, str(rd), 0.5, poll=1.0, grace=60, ready_timeout=120)
    logs = {p.name: p.read_text(errors="replace")[-2000:]
            for p in (rd / "logs").glob("*.log")} if (rd / "logs").is_dir() else {}
    assert rc == 0, logs
    shards = [p for p in (rd / "games").glob("*.npz") if not p.name.startswith(".tmp_")]
    assert shards, f"no shard in games/: {logs}"
    arrays, meta = read_shard(shards[0])
    validate_shard(arrays, meta, cfg)
    assert meta["run"] == "smoke"
    assert meta["n_games"] == 1
    assert meta["intervals"] == [3]
    assert (rd / "config.toml").is_file() and (rd / "latest.json").is_file()
    assert (rd / "logs" / "0.log").is_file() and (rd / "logs" / "1.log").is_file()
    assert not (rd / "run_local.lock").exists()


def test_run_local_command_line_calls_supervise_with_built_commands(tmp_path, monkeypatch):
    # A copy of the script in a temp tree, run with cwd = tree: whether main()
    # resolves runs/ from the cwd or from its own location, it lands in
    # tree/runs, never in the checkout.
    tree = tmp_path / "tree"
    (tree / "scripts").mkdir(parents=True)
    (tree / "configs").mkdir()
    script_src = REPO / "scripts" / "run_local.py"
    assert script_src.is_file(), f"{script_src} does not exist"
    script = tree / "scripts" / "run_local.py"
    shutil.copy(script_src, script)
    mod = _load_script("run_local", script, monkeypatch)  # a fresh module: the stub never leaks
    # File stem "smoke", but the config names its run explicitly.
    src = tree / "configs" / "smoke.toml"
    src.write_text('run = "explicit_run"\n' + TINY.read_text())
    assert load_config(src)["run"] == "explicit_run"
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return 0

    monkeypatch.setattr(mod, "supervise", stub)
    monkeypatch.chdir(tree)
    monkeypatch.setattr(sys, "argv", ["run_local.py", "--config", str(src), "--workers", "2",
                                      "--minutes", "0.5", "--device", "cpu"])
    try:
        mod.main()
    except SystemExit as exc:
        assert exc.code in (0, None), f"main() exited with {exc.code!r}"
    assert len(calls) == 1, f"supervise must be called exactly once, got {len(calls)}"
    args, kwargs = calls[0]
    names = ["cmds", "run_dir", "minutes"]
    bound = dict(zip(names, args))
    bound.update({k: v for k, v in kwargs.items() if k in names})
    assert set(names) <= set(bound), f"supervise called without {names}: {args} {kwargs}"
    cmds, run_dir, minutes = bound["cmds"], str(bound["run_dir"]), bound["minutes"]
    assert Path(run_dir).resolve() == (tree / "runs" / "explicit_run").resolve(), run_dir
    assert float(minutes) == 0.5
    assert len(cmds) == 3, "trainer + 2 workers"
    cmds = [[str(a) for a in c] for c in cmds]
    trainer = cmds[0]
    assert trainer[:4] == [sys.executable, "-m", "tiltaz.train", run_dir]
    assert trainer[4] == "--init" and Path(trainer[5]).resolve() == src.resolve()
    assert trainer[6:] == ["--device", "cpu"]
    for base in (0, 1):
        expected = [[sys.executable, "-m", "tiltaz.selfplay", run_dir,
                     "--worker", f"local{i}", "--seed", str(i)] for i in (base, base + 1)]
        if cmds[1:] == expected:
            break
    else:
        pytest.fail(f"worker commands are not the SPEC lists: {cmds[1:]}")


# --- acceptance: benchmark ------------------------------------------------------


@pytest.fixture
def benchmark(tmp_path, monkeypatch):
    tree = tmp_path / "bench"
    (tree / "scripts").mkdir(parents=True)
    script = tree / "scripts" / "bench_selfplay.py"
    shutil.copyfile(REPO / "scripts" / script.name, script)
    monkeypatch.chdir(tree)
    return _load_script("bench_selfplay", script, monkeypatch), tree


def test_bench_times_real_games_at_each_requested_leaf_batch(benchmark, monkeypatch):
    import torch

    from tiltaz import selfplay

    module, tree = benchmark
    config = load_config(TINY)
    play_game = selfplay.play_game
    calls = []
    elapsed = 0.0
    original_threads = torch.get_num_threads()

    def timed_game(evaluator, rules, cfg, rng):
        nonlocal elapsed
        assert torch.get_num_threads() == 1
        samples, record = play_game(evaluator, rules, cfg, rng)
        calls.append((tuple(rules), cfg["sims_selfplay"], cfg["leaf_batch"]))
        assert 7 <= len(record["moves"]) <= 16
        batch = cfg["leaf_batch"]
        game_number = sum(call[2] == batch for call in calls)
        elapsed += {1: (2.5, 3.5), 4: (8.0, 10.0)}[batch][game_number - 1]
        return samples, record

    # Observe the existing self-play entry point regardless of import style.
    monkeypatch.setattr(selfplay, "play_game", timed_game)
    if getattr(module, "play_game", None) is play_game:
        monkeypatch.setattr(module, "play_game", timed_game)

    def clock():
        return elapsed

    # Only the benchmark reads synthetic time. The games run on real clocks.
    monkeypatch.setattr(module, "time", SimpleNamespace(perf_counter=clock))

    for games, expected_rates in ((1, (1440.0, 450.0)), (2, (1200.0, 400.0))):
        calls.clear()
        rows = module.bench(config, games, [1, 4])
        assert torch.get_num_threads() == original_threads
        assert isinstance(rows, list) and len(rows) == 2
        assert calls == [((4, 4, 3), 64, batch) for batch in (1, 4)
                         for _ in range(games)]
        for row, expected in zip(rows, expected_rates):
            assert isinstance(row, dict)
            rate = row["games_per_hour_per_core"]
            assert math.isfinite(rate) and rate == pytest.approx(expected)
    assert not (tree / "docs" / "BENCH.md").exists()


def test_bench_cli_appends_config_machine_cpu_and_rates(benchmark, monkeypatch, capsys):
    module, tree = benchmark
    report = tree / "docs" / "BENCH.md"
    report.parent.mkdir()
    before = "# Previous measurements\n"
    report.write_text(before)
    original = module.bench
    calls = []

    def measured(cfg, games, leaf_batches):
        calls.append((cfg["run"], cfg["rows"], cfg["cols"],
                      cfg["tilt_intervals"], games, list(leaf_batches)))
        # Keep the real result schema and limit the work in the report check.
        rows = original(dict(cfg, blocks=1, channels=4, sims_selfplay=1),
                        1, leaf_batches)
        first_rate = 12345.6 if cfg["run"] == "tilt_7x7" else 54321.0
        for index, row in enumerate(rows):
            row["games_per_hour_per_core"] = first_rate + 10000 * index
        return rows

    monkeypatch.setattr(module, "bench", measured)
    cpus = [platform.processor(), platform.machine()]
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        cpus.extend(line.split(":", 1)[1].strip()
                    for line in cpuinfo.read_text().splitlines()
                    if line.lower().startswith("model name") and ":" in line)
    for name, options, expected_rates in (
        ("tilt_7x7", [], (12345.6, 22345.6, 32345.6)),
        ("c4_6x7", ["--games", "2", "--leaf-batch", "4,1"], (54321.0, 64321.0)),
    ):
        config_path = REPO / "configs" / f"{name}.toml"
        monkeypatch.setattr(sys, "argv", ["bench_selfplay.py", "--config",
                                          str(config_path), *options])
        try:
            result = module.main()
        except SystemExit as exc:
            result = exc.code
        assert result in (None, 0)
        output = capsys.readouterr().out
        text = report.read_text()
        assert text.startswith(before)
        added = text[len(before):]
        assert name in added and platform.node() in added
        assert any(cpu and cpu in added for cpu in cpus)
        for content in (added, output):
            numbers = [float(value) for value in re.findall(
                r"\d+(?:\.\d+)?", content.replace(",", "").replace("_", "")
            )]
            for expected in expected_rates:
                assert any(value == pytest.approx(expected, rel=0.002)
                           for value in numbers), content
        before = text

    assert calls == [
        ("tilt_7x7", 7, 7, load_config(REPO / "configs" / "tilt_7x7.toml")["tilt_intervals"],
         4, [1, 8, 16]),
        ("c4_6x7", 6, 7, [0], 2, [4, 1]),
    ]
