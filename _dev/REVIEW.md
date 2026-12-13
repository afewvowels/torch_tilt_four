

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

## Claude — 2026-12-12 — after M14

I read `scripts/make_heldout.py`, `scripts/eval_heldout.py`, the M14 part of `tiltaz/arena.py`, the R71/R72 changes in `tiltaz/train.py` and the STATUS notes, and checked them against SPEC M14, §2.2, §2.5 and DECISIONS. The test command passes here: 727 Python passed, 3 deselected; 38 Node passed.

What I checked and found correct:
- **Generator stream.** One `random.Random(seed)`. Each candidate draws `randint(4, R*C-4)` and stops at that ply, or is discarded if the game ends first. A duplicate board is dropped before `move_values` is called, and a board counts as seen even when it isn't kept for having all-equal scores. Nothing depends on `count`, so the prefix property holds by construction. Kept position i goes to `select` when i is even and to `gate` when it is odd. `source` is `tiltaz.solver`, and the file is written through `runio.atomic_write_bytes`.
- **`load_heldout`.** Checks exactly the six keys, runs `check_rules`, checks the per-position keys and that `scores` has length `cols`. It replays `moves` (an illegal move or a move after the game ended is a `ValueError`), and `null` must sit exactly on the columns whose top cell is occupied.
- **`score_choice` / `heldout_accuracy`.** These follow the SPEC formulas. The search is `MCTS(evaluator, leaf_batch=1).search(state, sims)` with no root noise (`add_noise` defaults to False), followed by `select_action(visits, 0, None)` (argmax, no rng needed). The requested `sims` reaches the search.
- **`eval_heldout.py`.** `--latest` goes through the missing-file sentinel, then `validate_latest`, then the sha256 check, so it never picks the newest file on disk. `--untrained` uses `torch.manual_seed(cfg["seed"])` + `make_net`, which builds exactly the trainer's fresh net. A mismatch in rows/cols or tilt exits 2 before any evaluation or write. `--append` does a read-modify-write of the whole list through `runio.atomic_write_json`. The device comes from `torch.cuda.is_available()`, and `NetEvaluator`/`load_net` move the net there and call `eval()`.
- **Promises due by M14.** The only one is the M14 (tests) read-spy line, which is ticked and covered by the grader. I also checked R71/R72/R73 (DONE) in the code and in STATUS.

Codex first pass: R74 and R75 are both `(test, for Claude)` items. I agree that both are real gaps in the tests. Reading the code, `heldout_accuracy` passes the requested `sims` through unchanged, and `--latest` evaluates only the committed pointer's checkpoint. So neither is a defect in the implementation, and neither blocks. Both are now in PROMISES.md as M20 (tests) lines (M20 is the arena CLI milestone with a test-writer, and M14b's test only reads the committed file).

UNSURE answers:
- U34: keep it. A count of 0 alongside 0.0 is unambiguous in the result, and no file the project produces has an empty split.
- U35: keep `step: 0`. The trainer's fresh start is the same `manual_seed(seed)` + `make_net` net, so the untrained baseline really is the step-0 net.
- U36: keep the `torch.cuda.is_available()` choice; the hardware rule wins. If the CLI test ever flakes on a GPU box, the fix belongs in the test (pass a CPU-only environment, e.g. `CUDA_VISIBLE_DEVICES=""`), not in forcing CPU in the script.

- **R76** (nit, optional): `scripts/eval_heldout.py::_build_net` with `--step S` loads `ckpt_<S>.pt` without checking that the payload's `step`/`rows`/`cols`/`tilt_intervals` match `S` and the run's config. It also skips sha256, which is fine because there is no pointer for that file. The trainer never writes such a file, so this only guards against hand-copied checkpoints. If you touch the file anyway, compare `ckpt["step"] == args.step` and the rows/cols with the config, and exit 1 on a mismatch.

VERDICT: APPROVED

## Test ideas for later — M15 (from the test review, not blocking; for the test owner)
nothing new.

## Claude — 2026-12-13 — after M15

I read `scripts/run_local.py`, `scripts/bench_selfplay.py`, `docs/BENCH.md` and the STATUS notes, and checked them against SPEC M15, Hex SPEC M10b, §2.2, §2.5, §2.7 and DECISIONS. I compared both scripts with Hex's `scripts/run_local.py` / `scripts/bench_selfplay.py`. `run_local.py` matches Hex apart from the `hexaz` → `tiltaz` renames and docstring labels. The bench changes are only the ones §2.8 calls for: `rows`/`cols`, a per-game `tilt_every = rng.choice(tilt_intervals)` drawn the same way `worker_main` draws it, and `play_game(evaluator, (rows, cols, tilt_every), cfg, rng)`. The test command passes here: 749 Python passed, 3 deselected; 38 Node passed.

What I checked and found correct:
- **Lock.** The `flock` on the run directory is held across create → read pid → unlink → retry-once, so two contenders on a stale lock can't both win. A live foreign lock returns 2 with nothing touched. Release happens only if the file still holds our pid.
- **Lifecycle.** The order is lock, remove stale STOP, trainer, readiness on `latest.json` (trainer death or timeout → stop + 1), workers, spawn failure → STOP + 1, then timer, Ctrl-C or child failure → STOP + grace + kill. Return codes are 0/1/2 as specified. SIGINT is deferred while a child is being spawned (Hex R89).
- **`build_commands`.** The lists are exactly the §2.2/M15 ones (`tiltaz.train ... --init cfg --device d`, `tiltaz.selfplay ... --worker local<i> --seed <i>`). The device default uses `torch.cuda.is_available()`.
- **Bench.** It builds an untrained net seeded with `seed`, uses one torch thread (restored in `finally`), draws intervals from the full configured list, and appends the config path/name, `platform.node()` and CPU to `docs/BENCH.md` next to `scripts/`.
- **Promises due by M15.** There are none for the implementer. "M16 (tests): nothing new" is a test-owner line.

Codex first pass:
- R77: partly agree. The signal-routing half is a real, likely problem: a multi-hour M16/M21 run started over SSH dies when the session closes. I've made it R80 below. The stale-lock child verification is deferred to PROMISES (see the note on R77).
- R78 (test, for Claude): agree that it's a gap in the test, not a defect. I read `_acquire_lock` and the `flock` serialises the stale read/unlink/create. Optional own test: see R81.
- R79 (test, for Claude): agree that it's a gap in the test, not a defect. `bench` draws each game's interval from the full `tilt_intervals`. Optional own test: see R81.

UNSURE answers:
- U37: keep the seeded `docs/BENCH.md`. §2.7 names it as M15 documentation, and a real measurement made by the delivered script is the right first entry.
- U38: `"cpu"` in the bench is correct. The quantity measured is games per hour per CPU core, so it isn't a device choice. `run_local.py` follows the hardware rule.
- U39: POSIX-only `fcntl` is fine. Every box in the project is Linux.

- **R80**: `scripts/run_local.py::main` (and `_start_tracked`): only SIGINT reaches the orderly shutdown. Children run in their own session (`start_new_session=True`). If the launcher gets SIGTERM (`kill <pid>`) or SIGHUP (the SSH session or terminal running a long M16/M21 training closes), Python dies without running `_stop_all` or the `finally`. The trainer and workers then keep running with no STOP ever written. The next `run_local.py` sees a dead lock pid, takes the lock, deletes STOP and starts a **second trainer** on the same run directory, and the two race on checkpoints, `latest.json` and the ledger (Codex reproduced this). Fix: in `main()` (not in `supervise`, so the threaded tests keep their behaviour), install handlers for `SIGTERM` and `SIGHUP` that raise `KeyboardInterrupt`, e.g. a small `_install_stop_signals()` helper. That sends both signals down the existing interrupt path: STOP, grace, kill survivors, release the lock. Also make `_start_tracked` defer those two signals the same way it defers SIGINT. Add a test in `tests/test_run_local.py`: start a subprocess that calls `_install_stop_signals()` and then `supervise` with the M15-style fake children (loop until STOP), wait for `latest.json`, send SIGTERM to that subprocess, and assert that it exits, STOP exists, the fake children have exited and the lock is gone. Do the same for SIGHUP. Note it in STATUS as a deliberate divergence from Hex M10b, so Hex can copy it. — DONE (M15)
- **R81** (nit, optional): own tests in `tests/test_run_local.py` / `tests/test_bench.py` for the two test gaps Codex found. (a) Two `_acquire_lock` contenders on the same dead-pid lock, with `_lock_pid` patched to block on a barrier, give exactly one `True`. (b) `bench` with a 7×7 config whose `tilt_intervals` is `[3, 4, 5]`, with `tiltaz.selfplay`'s `play_game` spied at `scripts.bench_selfplay.play_game`: the recorded `rules[2]` sequence equals successive `np.random.default_rng(seed).choice([3, 4, 5])` draws. Make sure the spy consumes the rng the same way, or compare against the real draws. — DONE (M15)

VERDICT: CHANGES

## Claude — 2026-12-13 — after M15

Round 2. I read the fix-round diff (`scripts/run_local.py`: `_STOP_SIGNALS`, `_install_stop_signals`, the multi-signal `_start_tracked`, and the `main()` call) and the new `tests/test_run_local.py` / `tests/test_bench.py`. The test command passes here: 753 Python passed, 3 deselected; 38 Node passed.

What I checked and found correct:
- **R81** is done. (a) is the two-contender stale-lock test. (b) is the bench interval-draw spy, which compares against real `default_rng(seed).choice` draws with a fresh rng per leaf batch.
- **`_start_tracked`** defers only signals with callable handlers, restores every previous handler, and replays what was pending, in order. SIGINT behaves as it did before.
- **R80 for `kill <pid>`** (SIGTERM, with stderr going to a file or pipe) works: STOP, grace, the children exit, the lock is released, and the launcher returns 0.

R80 is only half done, though. Its motivating case, an SSH session closing on a long M16/M21 run, still leaves the trainer running (R85). The fix also breaks the usual `nohup` way of surviving a logout (R86).

Codex first pass:
- R82: not needed (see the note on the item).
- R83 (test, for Claude): partly agree. A test that would pass if `main()` stopped calling `_install_stop_signals` is a real gap. The startup-transition part depends on R82, which I'm not requiring. R87 below asks for the `main()` half.
- R84 (test, for Claude) (nit, optional): agree. The barrier lets the second contender read the winner's live pid, so the test passes without the flock. That's optional for the implementer. The flock code itself is correct; I read it in round 1.

- **R85**: `scripts/run_local.py::_supervise_locked`, `_stop_all`, `_report`: on a real SSH hangup, the shutdown path crashes before it writes STOP. When an SSH session closes, the kernel hangs up the launcher's controlling tty before the SIGHUP handler runs. From then on, every write to that tty fails with `EIO`. The run loop catches the `KeyboardInterrupt`, then runs `print("run_local: interrupted; stopping", file=sys.stderr, flush=True)`. That raises `OSError: [Errno 5]` and propagates out of `_supervise_locked` before `_stop_all` runs. The `finally` releases the lock, no STOP is written, and the trainer and workers (own session, logging to files) keep running. The next `run_local.py` takes the free lock and starts a second trainer, which is exactly what R80 was meant to prevent. The same applies to the "ignored STOP; killing it" print in `_stop_all` and the prints in `_report` and in the readiness branches. The new test can't see this because it uses pipes, not a tty. Fix: route every stderr message in `run_local.py` through one small helper that swallows `OSError` (and `ValueError` for a closed stream), so a dead terminal can never skip STOP, the grace period, the kill or the lock release. Test: in `tests/test_run_local.py`, start the launcher subprocess from the R80 test under `pty.fork()` (or `pty.openpty()` with `start_new_session=True` and the slave as stdin/stdout/stderr and controlling tty). Wait for the worker pidfile, `os.close` the master fd and wait for the launcher. Assert that STOP exists, both fake children exit, and the lock is gone. — DONE (M15)
- **R86**: `scripts/run_local.py::_install_stop_signals`: it replaces SIGHUP even when it is ignored, which defeats `nohup`. `nohup .venv/bin/python scripts/run_local.py ... &` (the standard way to keep an M16 two-hour run or an M21 run alive after logout) starts Python with SIGHUP set to `SIG_IGN`. `_install_stop_signals` overwrites that with the stop handler, so the shell's SIGHUP at logout now cleanly stops the run the user asked to keep alive. Fix: install the handler for each signal only if `signal.getsignal(sig)` is not `signal.SIG_IGN` (the same rule Python applies to SIGINT). Leave SIGTERM handled whenever it isn't ignored. Test: in-process, set SIGHUP to `SIG_IGN`, call `_install_stop_signals()`, assert `signal.getsignal(signal.SIGHUP) is signal.SIG_IGN` and that SIGTERM got the handler, then restore both in a `finally`. — DONE (M15)
- **R87** (nit, optional): `tests/test_run_local.py`: nothing checks that `main()` installs the stop signals. Add a check that calls `main()` with `supervise` and `build_commands` monkeypatched (the `supervise` stub records `signal.getsignal(signal.SIGTERM)`/`SIGHUP` and returns 0), runs on a temp config, and asserts both are the stop handler. Restore the handlers afterwards. — DONE (M15)

Promises due by M15: none open.

VERDICT: CHANGES

## Codex — 2026-12-13 — after M15 (first pass)

Reviewed the latest M15 fixes against the Tilt and Hex milestone contracts. R85 is fixed in the launcher. In a separate controlling-terminal hangup check with a worker that ignored STOP, the launcher wrote STOP, killed the worker after grace, exited with code 1 and released its lock. Both children were gone. R86 preserves an inherited ignored SIGHUP, and `main()` installs the stop handlers before supervision. The offline PyTorch and NumPy lookups confirmed the API calls in the test environment. No promises are open through M15.

- **R90** (test, for Claude) (nit, optional) — `tests/test_run_local.py::test_hung_up_terminal_does_not_skip_the_shutdown` uses two children that exit cooperatively. It would still pass if `scripts/run_local.py::_stop_all` used a direct stderr write before killing a survivor, which would raise on the dead PTY and leave that child alive. Add a STOP-ignoring worker and short grace to a PTY case. Check that the worker dies, the trainer exits and the lock is removed. In failure cleanup, stop or kill the detached fake children by their recorded PIDs so a regression cannot leak them.
- **R91** (test, for Claude) (nit, optional) — `tests/test_run_local.py::test_main_installs_the_stop_signals` accepts pre-existing callable handlers. I ran it after `tests/milestones/test_M15.py::test_run_local_command_line_calls_supervise_with_built_commands` with `_install_stop_signals` stubbed to a no-op for the second test. Both passed because the first test had already installed handlers in the pytest process. Explicitly set SIGTERM and SIGHUP to SIG_DFL before calling `main()` and restore the original dispositions in the existing `finally`.

The requested test command exited 0. Pytest reported 756 passed and 3 deselected. Node 22.6.0 reported all five test files passed.

VERDICT: APPROVED
