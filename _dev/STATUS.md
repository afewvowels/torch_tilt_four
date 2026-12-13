# STATUS.md (implementer notes)

## Milestones
| Milestone | State | Notes |
|---|---|---|
| M0: skeleton, config, storage helpers, referee | Passed | 87 Python tests and 1 Node test passed in the project checkout. The direct referee invocation passed. |
| M1: Rules | Done (attempt 1) | `tiltaz/game.py` written; grader `tests/milestones/test_M1.py` passes 82/82 unmodified; full command: 224 Python + 1 Node test passed. |
| M3: Exact solver for tiny boards | Done (attempt 1) | `tiltaz/solver.py` written; grader `tests/milestones/test_M3.py` passes unmodified (12 fast + 3 slow); own unit tests `tests/test_solver.py`; full command: 248 Python + 1 Node test passed; `./scripts/referee.sh M3` -> RESULT: PASS. Slow-test values/timings recorded below. |
| M4a: Rules fixtures (games, settle, encode) | Done (attempt 1) | Generator finished from the interrupted run's stub; stale `settle.json` regenerated; grader `tests/milestones/test_M4a.py` passes unmodified; full command: 351 Python + 1 Node test passed; `./scripts/referee.sh M0` and `M4a` -> RESULT: PASS; the overdue M0 test promise is delivered (`tests/milestones/test_M0.py`, committed). |
| M5a: Pons wrapper and position sampler | Fix round 1 done (R16, R21, R22, R23), NOT RUN here | `tiltaz/c4solver.py`, `scripts/make_c4_heldout.py`, own tests `tests/test_c4solver.py`. Attempt 1: orchestrator's run passed (279 Python passed, 3 deselected; Node 1 passed). Fix round: the permission layer again blocked `pytest` and `node`, so the new code and 4 new tests were checked by hand. The orchestrator's re-run is the real result. |
| M6a: Python serial MCTS and the search fixture | Done (attempt 1) | `tiltaz/mcts.py` (Hex M5 serial rules, Tilt evaluators); `make_search()` + committed `tests/fixtures/search.json` (16 cases); grader `tests/milestones/test_M6a.py` passes unmodified; own tests `tests/test_mcts.py` (11); full command: 406 Python passed, 3 deselected; 20 Node passed. |
| M4b: JS rules port | Done (attempt 1) | `web/tilt.js` written per §2.6; grader `web/test/M4b.test.js` passes unmodified (3 tests); own unit tests `web/test/tilt.test.js` (16 tests); full command: 351 Python + 20 Node tests passed; `./scripts/referee.sh M4b` -> RESULT: PASS (docs venv on PATH). |
| M6b: Batched leaf evaluation with virtual loss | Fix round 1 done (R42, R46, R47) | Virtual loss now lives in a separate `_Node.VL` array (R42). New regression tests are in `tests/test_mcts.py`. Full command: 461 Python passed, 3 deselected; 38 Node passed. |
| M7: JS MCTS | Done (attempt 1) | `web/mcts.js` written per §2.6, mirroring `tiltaz/mcts.py` (serial rules, column actions, no noise); grader `web/test/M7.test.js` passes unmodified (8 tests); own unit tests `web/test/mcts.test.js` (8 tests); full command: 406 Python passed, 3 deselected; 36 Node passed; `./scripts/referee.sh M7` -> RESULT: PASS. Also closed the two optional M6a review nits R35/R36. |
| M8: Rollouts, openings and matches | Fix round 1 done (R49/R50/R51) | `tiltaz/arena.py` written per BRIEF M8 in attempt 1 (grader passed unmodified, 28 tests). Fix round: every game now gets its own pickled copy of the players in both modes — pool `starmap(..., chunksize=1)`, serial path copies with `pickle.loads(pickle.dumps((a, b)))` before each game; `_play_one_game`/`run_match` docstrings updated; R51 regression test added to `tests/test_arena.py` (failed on the old code, passes now). Full command: 501 Python passed, 3 deselected; 38 Node passed; `./scripts/referee.sh M8` -> RESULT: PASS. Diagnostic a_score = 0.781 (printed, never asserted). |
| M9: Interval experiment tool | Done (attempt 1) | `tiltaz/experiment.py` written per BRIEF M9; grader `tests/milestones/test_M9.py` passes unmodified (8 tests, incl. the three M8 regression checks); own unit tests `tests/test_experiment.py` (13); full command: 522 Python passed, 3 deselected; 38 Node passed; `./scripts/referee.sh M9` -> RESULT: PASS. |
| M12: Self-play and shards (single box) | Done (attempt 1) | `tiltaz/selfplay.py`, local part of `tiltaz/farm.py`, `runio.validate_latest` (port of Hex M8, Hex commit `8069abc`); grader `tests/milestones/test_M12.py` passes unmodified (89 tests); own unit tests `tests/test_selfplay.py` (17); R62 fixed; full command: 652 Python passed, 3 deselected; 38 Node passed. Referee script not run (needed approval, see below). |
| M13: Trainer with exactly-once ingest and resume | Done (attempt 1) | `tiltaz/train.py` adapted from Hex M9 (`hexaz/train.py`, read from the Hex checkout on 2026-12-12); grader `tests/milestones/test_M13.py` passes unmodified (37 tests); own unit tests `tests/test_train.py` (6); R63 promise done (`LocalTransport.latest` + trainer resume); R67 fixed; full command: 695 Python passed, 3 deselected; 38 Node passed. |
| M11: Network | Done (attempt 1) | `tiltaz/model.py` written per BRIEF M11; grader `tests/milestones/test_M11.py` passes unmodified (13 tests, incl. the M9 experiment regressions); own unit tests `tests/test_model.py` (11); fixed the stale `tilt_7x7` pin in `tests/test_config.py` (pre-existing failure from M10, see UNSURE U26); M0 promise delivered (both install routes verified); full command: 546 Python passed, 3 deselected; 38 Node passed; `./scripts/referee.sh M11` -> RESULT: PASS. |
| M14: Held-out sets and accuracy | Done (attempt 1) | `scripts/make_heldout.py`, `scripts/eval_heldout.py`, `tiltaz/arena.py` M14 names; fixtures `tests/fixtures/heldout_4x4_t0.json` / `heldout_4x4_t3.json` generated (count 200, seed 7); grader `tests/milestones/test_M14.py` passes unmodified (15 tests, incl. the M13 read-spy promise); own unit tests `tests/test_heldout.py` (15); R71/R72/R73 closed; full command: 727 Python passed, 3 deselected; 38 Node passed. |
| M14b: Generate the 4×5 held-out set | Done (Keith) | `tests/fixtures/heldout_4x5_t0.json` generated with `--count 200 --seed 7` (no fallback needed) on the desktop in 1 min 12 s (cap 2 h). |
| M15: Local launcher and benchmark script | Fix round 2 done (R85, R86, R87) | `scripts/run_local.py` + `scripts/bench_selfplay.py` ported from Hex M10b (Hex commits `a7df597` / `8158f51`); grader `tests/milestones/test_M15.py` passes unmodified (22 tests, incl. the real clean-directory launch); `docs/BENCH.md` seeded with a real `tilt_4x4` measurement. Fix round 1: R80 (SIGTERM/SIGHUP stop signals, deliberate divergence from Hex M10b) + R81 (own tests for the two Codex test gaps). Fix round 2: R85 (every stderr message routed through `_emit`, which swallows `OSError`/`ValueError`, so a hung-up tty can never skip STOP/grace/kill/lock-release; pty hangup test), R86 (`_install_stop_signals` leaves an ignored signal ignored, so `nohup` keeps working), R87 (test that `main()` installs the handlers). Full command: 756 Python passed, 3 deselected; 38 Node passed. |

## Changes per milestone

### M14: Held-out sets and accuracy (attempt 1, 2026-12-12)

Not a port (BRIEF M14 has no Hex tag); built from the BRIEF section.

- **`scripts/make_heldout.py`** (`candidates`, `collect`, `heldout_document`, `document_bytes`, `parse_args`, `main`): one deterministic `random.Random(seed)` stream exactly as the BRIEF describes — each candidate draws a target piece count with `rng.randint(4, rows*cols - 4)` and is stopped there (discarded if the game ends first); a candidate whose `state.key()` was already seen is dropped **before** solving (the board counts as seen even when the position is later dropped for all-equal scores, same order as the grader's reference replay); kept when non-terminal and its legal `move_values` are not all equal; stops at exactly `count` kept. The kept sequence does not depend on `count`, so the count-10 output is the prefix of the count-20 output (pinned in my tests and by the grader). Document = the M5a format with `"source": "tiltaz.solver"`, `select` = even stream indexes, `gate` = odd, written sorted-keys/indent-1 through `runio.atomic_write_bytes` (same file form as `make_c4_heldout.py`). The stream is endless but the board space is finite: a stall guard (`_STALL_LIMIT = 100_000` consecutive duplicate candidates) raises `RuntimeError` instead of looping forever when no larger count is reachable. Plain `tiltaz` import (no sys.path fallback, per §2.1): the grader hands it `PYTHONPATH`, and the documented editable install provides it.
- **Fixtures:** `tests/fixtures/heldout_4x4_t0.json` (tilt 0, count 200, seed 7) and `heldout_4x4_t3.json` (tilt 3, count 200, seed 7) generated with the script above and committed with this milestone's tree (left unstaged for the pipeline's step commit, as the earlier fixture milestones landed). Each equals the grader's independent seeded replay byte-for-byte after parsing; the grader also re-generates both and checks the 10/20 prefix property. Generation takes ~5 s per file (well inside the grader's 30 s subprocess timeout).
- **`tiltaz/arena.py`** gained `GATE_SIMS = 200`, `load_heldout`, `score_choice`, `heldout_accuracy` (plus private `_HELDOUT_KEYS`, `_POSITION_KEYS`, `_MISSING`, `_check_position`, `_sign`). `load_heldout` validates exactly the BRIEF's list — keys exactly the six format keys, rules via `check_rules`, scores length `cols`, and nulls exactly on the full columns (the columns whose top cell is occupied after replaying `moves`, so illegal moves are rejected too) — and returns the parsed document unchanged. A missing file is `FileNotFoundError`; anything else malformed is `ValueError`. `score_choice` returns `(scores[action] == m, sign match)` with `m` the max over legal scores; a null score is `ValueError`. `heldout_accuracy` replays each position with `TiltState.from_moves`, runs `MCTS(evaluator, leaf_batch=1).search(state, sims)` and `select_action(visits, 0, None)` (temperature 0 needs no rng), and returns `{"best", "sign", "count", "sims", "split"}`. `BASELINE_SIMS` is promised for M20 (PROMISES.md).
- **`scripts/eval_heldout.py`** (`parse_args`, `_build_net`, `_evaluate`, `main`): `--run/--heldout/--sims` plus exactly one of `--step/--latest/--untrained`, `--split` (default `select`), `--append`. The held-out file must fit the run (rows/cols equal, `tilt_every` in the run's `tilt_intervals`) or it exits 2 without evaluating or appending. `--latest` goes through the `_MISSING` sentinel + `runio.validate_latest` + sha256 check (a present `null` pointer is invalid, only a missing file means "no checkpoint yet" — the R63 rule). `--untrained` rebuilds the trainer's fresh net (`torch.manual_seed(cfg["seed"])`, `make_net`) and reports `step: 0` (see U35). The result JSON (plus `step` and the `heldout` path as given) is the only stdout output; `--append` reads `runs/<run>/arena/heldout.json` (default `[]`, creating the directory) and rewrites the whole list through `runio.atomic_write_json`, so the runio spy in the grader sees one write per append. Device: `"cuda" if torch.cuda.is_available() else "cpu"` (see U36). Errors (missing config/pointer, checksum mismatch, malformed file) exit 1 with a stderr message.
- **Review nits closed:** R71 (`Trainer.__init__` checks the raw `torch.load` payload's key set via the new `_check_ckpt_keys` before `load_net` builds the net — a keyless checkpoint is now the clean "checkpoint keys ..." ValueError; the raw check costs one extra small `torch.load` on resume only), R72 (`_check_checkpoint` now requires `ledger["games_ingested"]` to be a non-negative int, bool rejected), R73 (Hex commit hash recorded above). Regression tests for R71/R72 are in `tests/test_train.py`; the M13 grader still passes unmodified.
- **Own tests `tests/test_heldout.py` (15):** generator determinism + prefix + solver re-check + unique boards + best-columns agreement; document split/format; bad count/oversized boards; `load_heldout` round-trip and every rejection class (keys, rules, split type, scores length, null placement both ways, moves after the game, missing/non-object file); `score_choice` ties/signs/illegal/all-full; `heldout_accuracy` perfect stub = 1.0, empty split = 0.0, bad split/sims, uniform determinism well below 1.0; the CLI's exit-2 mismatch paths (nothing appended), the `--untrained` JSON + one-history-entry-per-append + no-write-without-`--append`, and exit 1 on a malformed file.
- **Test run:** full command: 727 Python passed, 3 deselected (exit 0); 38 Node passed.

### M15: Local launcher and benchmark script (attempt 1, 2026-12-13)

A port (BRIEF M15 is tagged "port of Hex M10b"). Copied Hex's `scripts/run_local.py`
(from the Hex checkout at commit `a7df597` — the version that already carries the M13b
`fcntl.flock` hardening of the lock acquisition) and `scripts/bench_selfplay.py` (from
`8158f51`, unchanged since M10b), applied the §2.8 renames (`hexaz` → `tiltaz`) and the
M15 differences. The only other deltas are docstring milestone labels (M10b → M15) and
the bench's board-size handling (below). No Hex logic was changed.

- **`scripts/run_local.py`** (`build_commands`, `supervise`, `main`, plus the private
  lock/child helpers): byte-for-byte the Hex M10b launcher with `hexaz.train` →
  `tiltaz.train` and `hexaz.selfplay` → `tiltaz.selfplay` in `build_commands`, and
  `from tiltaz.config import load_config`. Lifecycle is exactly SPEC steps 1–7:
  exclusive `run_local.lock` via `os.open(O_CREAT|O_EXCL|O_WRONLY)` under a directory
  `flock` (stale locks removed and the create retried once, live foreign lock → return 2
  having touched nothing), stale STOP removed, trainer started (`logs/0.log`), readiness
  on `latest.json` (trainer death or `ready_timeout` → STOP + return 1), workers started
  (`logs/<i>.log`), spawn failure → STOP + return 1, run until timer/Ctrl-C/child failure
  then STOP + `grace` + kill survivors, lock removed in a `finally` only if it still holds
  our pid. Return codes: 0 timer/interrupt with all children 0, 1 a child failed/could not
  start/trainer never ready (the failed child is named on stderr), 2 the run is locked.
  `main` resolves the run dir from the script's own location (`parents[1]/runs/<run>`),
  picks the device with `torch.cuda.is_available()` (ROCm uses the same API) when
  `--device` is not given, and validates the config before building commands.
- **`scripts/bench_selfplay.py`** (`bench`, `main`, plus `cpu_name`, `format_rows`,
  `append_report`): port of the Hex bench with the Tilt rule contract. Differences from
  the Hex original, all forced by the port: `board_size` → `rows`/`cols` from the config;
  the per-game `swap_rule = rng.random() < swap_mix` draw → `tilt_every =
  int(rng.choice(run_cfg["tilt_intervals"]))`, mirroring how `worker_main` draws one
  interval per game (SPEC §2.3); `play_game(evaluator, n, swap_rule, cfg, rng)` →
  `play_game(evaluator, (rows, cols, tilt_every), run_cfg, rng)`; the report's config line
  prints `tilt_intervals` instead of `swap_mix`. Everything else is unchanged: untrained
  net seeded with the config's `seed` at the config's `sims_selfplay`, torch pinned to one
  intra-op thread while measuring (restored in a `finally`), one fresh
  `np.random.default_rng(cfg["seed"])` per leaf batch, `games_per_hour_per_core =
  games/seconds*3600`, and `main` appending a section (config path/name, `platform.node()`,
  CPU) to `docs/BENCH.md` next to the script's `scripts/` folder, printing the same table
  to stdout.
- **`docs/BENCH.md`** (§2.7 lists it as M15/M16 documentation): seeded with one real
  measurement of the delivered script — `tilt_4x4`, 2 games, leaf batches 1 and 4 — so the
  file exists with the script's own header before M16 appends farm numbers. The grader
  only ever reads/writes BENCH.md inside a temp tree, so this does not affect grading.
- **Own tests:** none added. The M15 grader is a full port of Hex M10b's acceptance checks
  (fake children; readiness, spawn failure, simultaneous acquisition, real launch, timer
  stop, child failure, grace kill, stale STOP and lock, `build_commands` lists, `bench` on
  `tilt_4x4` with `leaf_batches=[1, 4]` plus the CLI report checks), and the M15 test
  review (PROMISES.md last line) records "nothing new" for the test owner. I verified the
  port by running the grader unmodified rather than duplicating its checks.
- **API lookups** (offline docs, torch 2.15.0+cpu / numpy 2.5.5): `torch.set_num_threads`
  / `torch.get_num_threads` / `torch.manual_seed` / `torch.cuda.is_available` and
  `numpy.random.default_rng` + `Generator.choice` all exist as used. No new APIs beyond
  what the Hex originals used.

### M15: Local launcher and benchmark script (fix round 1, 2026-12-13)

Claude's CHANGES review (R80 blocking, R81 optional nit) — both fixed:

- **R80 — SIGTERM/SIGHUP reach the orderly shutdown** (`scripts/run_local.py`). New private
  `_install_stop_signals()`: handlers for SIGTERM and SIGHUP that raise `KeyboardInterrupt`,
  routing both signals down the existing interrupt path (STOP, grace, kill survivors,
  release the lock). Called from `main()` only — never from `supervise`, so the threaded
  grader tests keep their behaviour. `_start_tracked` now defers all three stop signals
  (SIGINT, SIGTERM, SIGHUP) while a child is being spawned, restoring the previous handlers
  and replaying whatever arrived (per-signal, so a default/ignored signal is never deferred).
  **Deliberate divergence from Hex M10b** (as R80 asked): without it, a multi-hour M16/M21
  run over SSH dies with the session — no STOP ever written, children orphaned, and the next
  launcher starts a *second* trainer on the same run dir racing on checkpoints, `latest.json`
  and the ledger. Hex should copy this back.
- **Tests** (`tests/test_run_local.py`, new; 3 tests):
  `test_launcher_stop_signal_runs_the_interrupt_path` (parametrised SIGTERM and SIGHUP) runs
  a launcher subprocess that calls `_install_stop_signals()` + `supervise` with fake children
  looping until STOP (M15-grader style), waits for `latest.json` and the worker start, signals
  the launcher, and asserts it exits 0, STOP exists, the lock is gone and both fake children
  have exited on their own (they are in their own session, so only STOP can end them).
  `test_two_acquire_contenders_on_a_stale_lock_give_exactly_one_winner` (R81a): two threads
  race `_acquire_lock` on a dead-pid lock with `_lock_pid` patched to block on a barrier (the
  test thread is the second party); the directory flock serialises the stale
  read/unlink/create, so exactly one `True`, and the lock ends up holding the winner's pid.
- **R81(b)** (`tests/test_bench.py`, new; 1 test): `bench` with a 7×7 config whose
  `tilt_intervals` is `[3, 4, 5]` and `play_game` spied at `scripts.bench_selfplay.play_game`
  (the spy consumes no randomness, so the comparison is against the real draws): the recorded
  `rules[2]` sequence equals successive `np.random.default_rng(seed).choice([3, 4, 5])` draws,
  repeated per leaf batch (fresh rng per batch), with `rules[:2] == (7, 7)`.
- **Test run (fix round 1):** full command passed here: 753 Python passed, 3 deselected
  (exit 0) and 38 Node tests passed. The M15 grader is untouched and still passes inside it.

### M15: Local launcher and benchmark script (fix round 2, 2026-12-13)

Claude's round-2 CHANGES review — R85 and R86 fixed, the optional R87 nit done too:

- **R85 — a dead terminal can never skip the shutdown** (`scripts/run_local.py`). Every
  stderr message now goes through one new private helper `_emit(msg)`, which swallows
  `OSError` (EIO on a hung-up tty, EBADF on a closed stream) and `ValueError` (closed
  stream). All eight `print(..., file=sys.stderr, flush=True)` call sites were converted:
  the locked-run message in `supervise`, the trainer spawn-failure / died-before-ready /
  not-ready messages in `_supervise_locked`, the worker spawn-failure message, the
  "interrupted; stopping" message, the "ignored STOP; killing it" message in `_stop_all`
  and the per-child report in `_report`. On a real SSH hangup the kernel hangs up the
  controlling tty before the SIGHUP handler runs; before this fix the first of those
  prints raised `OSError: [Errno 5]` out of `_supervise_locked` before `_stop_all`, so
  no STOP was written and the next launcher started a second trainer on the same run
  dir. Now the undeliverable message is simply dropped and STOP, the grace wait, the
  kill and the lock release always run. **Deliberate divergence from Hex M10b** (Hex
  should copy this back, like R80).
- **R86 — `nohup` keeps working** (`scripts/run_local.py::_install_stop_signals`): the
  handler is installed for each of SIGTERM/SIGHUP only when `signal.getsignal(sig)` is
  not `signal.SIG_IGN` (the same rule Python applies to SIGINT). A launcher started
  with `nohup` (SIGHUP already ignored) is no longer stopped by the shell's logout
  SIGHUP; SIGTERM is still handled whenever it isn't ignored.
- **Tests** (`tests/test_run_local.py`, 3 new, file now 6 tests):
  - `test_hung_up_terminal_does_not_skip_the_shutdown` (R85): the launcher subprocess
    becomes its own session leader, makes a `pty.openpty()` slave its controlling
    terminal (stdin/stdout/stderr) and supervises the M15-style fake children. Once
    latest.json and the worker pidfile exist, the test `os.close`s the master fd — a
    real hangup: SIGHUP to the launcher plus EIO on every later stderr write. Asserts
    STOP exists, the lock is gone and both fake children exited on their own. The exit
    code is asserted to be 0 or 120: 120 is Python's own "final flush of stdout/stderr
    failed" exit at interpreter shutdown (the tty is dead), a tty artifact — the
    shutdown guarantees above are checked first and are what R85 is about (see U40).
  - `test_install_stop_signals_keeps_an_ignored_signal_ignored` (R86): in-process,
    SIGHUP set to `SIG_IGN`, `_install_stop_signals()` called; SIGHUP stays `SIG_IGN`,
    SIGTERM gets the handler; both restored in a `finally`.
  - `test_main_installs_the_stop_signals` (R87): `supervise` (records
    `signal.getsignal(SIGTERM/SIGHUP)`, returns 0) and `build_commands` monkeypatched,
    `run_local.__file__` pointed into tmp_path so the run dir stays out of the repo,
    `main()` run on a temp 4×4 config; both handlers are the stop handler afterwards,
    restored in a `finally`.
- **Test run (fix round 2):** full command passed here: 756 Python passed, 3 deselected
  (exit 0) and 38 Node tests passed. The M15 grader is untouched and still passes.

## New names (not in SPEC §2)
- `runio.TMP_PREFIX = ".tmp_"` (internal constant, as in Hex).
- The referee's `RESULT: FAIL (missing root)` reason (a guard only, as in Hex). A malformed milestone argument (e.g. `m10`, `M10 M16`) gives `RESULT: FAIL (missing test)`.
- `config._MIN_SIZE/_MAX_SIZE/_MIN_INTERVAL/_MAX_INTERVAL` (private). `tiltaz.game` doesn't exist until M1; M1 may import them from `game` instead.
- `solver._CACHE` (the memo dict), `solver._check_cells`, `solver._child_value` (all private). The SPEC does not fix the cache's name; the grader measures its observable effect via `clear_cache()` instead.
- `tiltaz.mcts._Node` (private tree node; its `VL` virtual-loss array was added in the M6b fix round, the same name as Hex's); `scripts/make_fixtures.SEARCH_CASES` (the search.json case list).
- `web/tilt.js`: `MIN_SIZE`, `MAX_SIZE`, `N_PLANES` (module-private constants; §2.6 fixes only `MAX_INTERVAL` as exported). The internal `drop` helper is private too (see U15).
- `web/mcts.js`: `_Node` (private tree node, as in `tiltaz.mcts` and Hex's port) and the private helpers `rootVisits` / `rootQ` (same names as Hex's `web/mcts.js`). §2.6 fixes only the four exports.
- `tiltaz.arena._play_one_game` (private module-level worker task; the spawn pool needs it importable by name, and it is the one game-play entry point the serial path also uses).
- `tiltaz.experiment` (all module-private except `main`): `_GLYPHS`, `_PLAYER_NAME`, `_sweep_row`, `_intervals_arg`, `_markdown_table`, `_SWEEP_HEADERS`, `_BLIND_HEADERS`, `_write_out`, `_cmd_sweep`, `_cmd_blind`, `_cmd_play`, and `main` (the CLI entry point `python -m tiltaz.experiment` runs; §2.2 fixes the three public functions and the CLI, not the entry-point name).
- `tiltaz.model._ResidualBlock` (private, same name as Hex's); `TiltNet`'s submodules are named `stem`, `blocks`, `policy_conv`, `policy_bn`, `policy_mix`, `value_head` (Hex names its policy stack `policy_conv` as one Sequential; M11's head needs the row pooling between the 2D and 1D parts, so the pieces are separate). §2.2 fixes only the four public names.

- M12: `runio._LATEST_KEYS`, `runio._SHA256_RE`, `runio._is_int` (private). `tiltaz.selfplay.ARRAY_KEYS` (the six shard array names, in §2.5 order), `WORKER_CPU_THREADS` and `main` (as in Hex), plus the private `_DTYPES`, `_META_KEYS`, `_PI_SUM_TOL`, `_POLL_WAIT`, `_CONFIG_POLL`, `_STOP_CHECK_SLICE`, `_Stopped`, `_check_worker`, `_is_int` and `_uses_cpu`. `LocalTransport.rows` / `.cols` (read from config.toml).

- M13: `tiltaz.train.TRAIN_CHUNK` and `main` (as in Hex), plus the private `_LOG`, `_LOG_FIELDS`, `_CHECKPOINT_NAME`, `_CKPT_KEYS`, `_LEDGER_KEYS`, `_MISSING`, `_check_checkpoint`. `tiltaz.farm._MISSING` (private sentinel). M14 added `tiltaz.train._check_ckpt_keys` (private, R71).
- M14: `tiltaz.arena` private `_HELDOUT_KEYS`, `_POSITION_KEYS`, `_MISSING`, `_check_position`, `_sign` (the public names are the §2.2 ones plus `GATE_SIMS`). `scripts/make_heldout.py`: `SOURCE`, `MIN_PLY`, `_STALL_LIMIT` plus `candidates`, `collect`, `heldout_document`, `document_bytes`, `parse_args`, `main` (script-internal names follow the `make_c4_heldout.py` pattern; §2.2 fixes the script, not its functions). `scripts/eval_heldout.py`: `_MISSING`, `parse_args`, `_build_net`, `_evaluate`, `main`.
- M15: `scripts/run_local.py`: `LOCK_NAME`, `_LOCK_READ_PATIENCE`, `_SLICE`, `_create_lock`, `_lock_pid`, `_pid_alive`, `_acquire_lock`, `_release_lock`, `_role`, `_start`, `_start_tracked`, `_touch_stop`, `_stop_all`, `_report`, `_supervise_locked`, `_default_workers` (all as in Hex M10b; §2.2 fixes the script and its `main`, not the helper names). Fix round added `_STOP_SIGNALS` and `_install_stop_signals` (R80, private; the divergence from Hex M10b is noted above); fix round 2 added `_emit` (R85, private: the one stderr-message helper that swallows write failures on a dead terminal; also a deliberate divergence from Hex M10b, Hex should copy it back). `scripts/bench_selfplay.py`: `bench`, `cpu_name`, `format_rows`, `append_report`, `main` (Hex's names kept; `format_rows`/`append_report` are the only new-to-this-project names, both private to the script's report path).

## Test run
M15 (fix round 2): the full command passed here: 756 Python passed, 3 deselected (exit 0) and 38 Node tests passed. The three new tests are in `tests/test_run_local.py` (pty hangup, SIG_IGN preserved, main installs handlers); the M15 grader is untouched.

M15 (fix round 1): the full command passed here: 753 Python passed, 3 deselected (exit 0) and 38 Node tests passed. The four new tests are `tests/test_run_local.py` (2 signal parametrizations + the lock-contender race) and `tests/test_bench.py` (interval draws); the M15 grader is untouched.

M15 (attempt 1): the full command passed here: 749 Python passed, 3 deselected (exit 0) and 38 Node tests passed. The M15 grader alone: 22 passed in ~55 s (it includes the real clean-directory launch, which runs the real trainer + worker for ~30 s). `./scripts/referee.sh M15` → RESULT: PASS.

M14 (attempt 1): the full command passed here: 727 Python passed, 3 deselected (exit 0) and 38 Node tests passed. The M14 grader alone: 15 passed in ~21 s.

M13 (attempt 1): the full command passed here: 695 Python passed, 3 deselected (exit 0) and 38 Node tests passed.

M12 (attempt 1): the full command passed here: 652 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M12` was blocked by the permission layer (needs approval), so I didn't run it. The orchestrator's re-run of the test command is the real result.

**I couldn't run any test.** The permission layer blocked every command that runs code (`pytest`, `node --test`, `python3`, even `chmod +x scripts/referee.sh`) as "requires approval", and nobody was there to approve. A subagent hit the same block. Instead I read every test against the code by hand (assertion messages, key order, the TOML float formatting, the fake-tree interpreter rule). The orchestrator's re-run is the real result.

M1 (attempt 1): this session COULD run code. The full command passed here: 224 Python tests (`-m pytest -q`, exit 0) and 1 Node test (`node --test web/test/*.test.js`). `./scripts/referee.sh M1` prints `RESULT: PASS` with the docs venv on PATH (see the M1 changes above for the bare-`python3` fallback gap).

M7 (attempt 1): the full command passed here: 406 Python passed, 3 deselected (exit 0) and 36 Node tests passed (`web/test/*.test.js` = smoke + M4b + tilt + M7 + mcts). `./scripts/referee.sh M7` -> RESULT: PASS.

M8 (attempt 1): the full command passed here: 500 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M8` -> RESULT: PASS.

M8 (fix round 1): the full command passed here: 501 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M8` -> RESULT: PASS.

M9 (attempt 1): the full command passed here: 522 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M9` -> RESULT: PASS.

M11 (attempt 1): the full command passed here: 546 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M11` -> RESULT: PASS (exit 0). First run of the session: 545 passed, 1 failed — the pre-existing stale `tilt_7x7` pin in `tests/test_config.py` (M10 changed the config, nobody updated the test; see U26); after the pin fix everything is green.

## UNSURE
- U34 (M14): `heldout_accuracy` on an empty split returns `best = sign = 0.0, count = 0` instead of dividing by zero. The BRIEF doesn't define the empty case; a valid-but-empty split (e.g. a file whose `gate` is `[]`) then scores 0.0 rather than crashing the CLI. Pinned in `tests/test_heldout.py`.
- U35 (M14): `eval_heldout.py --untrained` reports `"step": 0` in its result (the fresh net is the step-0 net; there is no checkpoint). The grader only requires the key to be present; `null` was the alternative. The history file therefore mixes checkpoint steps with the untrained baseline's 0.
- U36 (M14): `eval_heldout.py` picks the device with `torch.cuda.is_available()` (hardware rule, never hard-coded), but the M14 grader computes its expected best/sign with a CPU `NetEvaluator`. This checkout's torch is CPU-only (2.15.0+cpu), so both sides are CPU and agree exactly. On a CUDA/ROCm box a last-bit forward difference could in principle flip an argmax tie; if the grader ever runs on GPU hardware and the CLI test goes flaky, the one-line fix is forcing CPU in the CLI (which would trade away the hardware rule).
- U37 (M15): I created `docs/BENCH.md` by running the delivered script once for real (`tilt_4x4`, 2 games, leaf batches 1 and 4). The BRIEF doesn't explicitly say the file must exist after M15 — §2.7 lists it as M15/M16 documentation and the script creates it on first append anyway — so the seed entry is a judgment call (it also proves the append path works before M16's farm numbers). Trivially removable if the reviewer prefers the tree without it; no test reads the checkout's copy.
- U38 (M15): `bench_selfplay.py` builds its net on `"cpu"` deliberately — the measured quantity is games per hour per *core* (one single-threaded worker on one core), so CPU is the measurement target, not a device choice (Hex's bench does the same, and the grader's fake-clock wrapper asserts one torch thread). `run_local.py` still follows the hardware rule: `--device` defaults to `cuda` if `torch.cuda.is_available()` else `cpu`. Flagging in case a reviewer reads the bench's `"cpu"` as a device-rule violation.
- U39 (M15): the lock's mutual exclusion uses `fcntl.flock` on the run directory plus the `O_EXCL` create, exactly as Hex M10b (post-M13b) does. `fcntl` is POSIX-only; the project's boxes are Linux, so this is fine here, but a Windows checkout could not run the launcher. No port was requested, so I did not add a fallback.
- U40 (M15): the R85 hangup test accepts exit code 0 or 120. On a real hangup the launcher's shutdown path completes (STOP, kill, lock release — all asserted), but Python's own interpreter-exit flush of the dead stdout/stderr raises EIO and Python exits 120 ("error flushing std streams"). That 120 is a tty artifact of the test setup, not a launcher defect; requiring exactly 0 would be testing the kernel's pty behaviour, not R85. If a reviewer prefers, the alternative is closing fd 1/2 to devnull inside the launcher subprocess before `sys.exit`, which hides the artifact but also hides any real late-write failure.

