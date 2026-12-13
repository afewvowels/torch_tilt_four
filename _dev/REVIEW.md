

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

## Codex — 2026-12-13 — after M15 (first pass)

- **R82**: R80 still leaves a detached trainer running if SIGTERM or SIGHUP lands between the interrupt handlers in `scripts/run_local.py::_supervise_locked`. For example, after `latest.json` appears and before the worker loop enters its `try`, the new handler raises `KeyboardInterrupt` outside either protected block. I delivered a real SIGHUP at that transition with a line-trace hook and a fake trainer. The launcher exited with an uncaught interrupt, removed its lock, and left no STOP. The trainer was still running. A relaunch can then start a second trainer on the same run. Make shutdown cover the entire period from the first spawn through the last child reap. A stop request recorded by the signal handler and checked by the supervisor is one way to close the gaps. Preserve child tracking during spawn and keep the lock until shutdown finishes.
- **R83** (test, for Claude): `tests/test_run_local.py::test_launcher_stop_signal_runs_the_interrupt_path` calls `_install_stop_signals` directly and sends the signal only after the worker starts. It would pass if `scripts/run_local.py::main` stopped installing handlers and already passes with the R82 startup gap. Drive `main` in the subprocess with fake child commands, and synchronize signal delivery at a startup transition as well as during steady state. Assert STOP, child exit and lock release. Reap any surviving fake children in failure cleanup so a failing regression does not leave processes behind.
- **R84** (test, for Claude) (nit, optional): `tests/test_run_local.py::test_two_acquire_contenders_on_a_stale_lock_give_exactly_one_winner` can pass without the directory flock. I replaced `flock` with a no-op in memory and the test passed. The barrier releases the first contender before it reads the stale PID, so the second may observe the new owner's PID and return 2 even without serialization. Hold the first contender after its stale read and observe the second attempting acquisition before releasing the first. Verify that removing the serialization fails the check.

The benchmark's multi-interval test covers R81(b), and the offline PyTorch and NumPy lookups confirm the reviewed calls against the test environment. There are no open promises due by M15.

The requested test command exited 0 with 753 Python tests passed, 3 deselected, and all five Node test files passed on Node 22.6.0.

VERDICT: CHANGES
