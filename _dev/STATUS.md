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
| M11: Network | Done (attempt 1) | `tiltaz/model.py` written per BRIEF M11; grader `tests/milestones/test_M11.py` passes unmodified (13 tests, incl. the M9 experiment regressions); own unit tests `tests/test_model.py` (11); fixed the stale `tilt_7x7` pin in `tests/test_config.py` (pre-existing failure from M10, see UNSURE U26); M0 promise delivered (both install routes verified); full command: 546 Python passed, 3 deselected; 38 Node passed; `./scripts/referee.sh M11` -> RESULT: PASS. |

## Changes per milestone

### M12: Self-play and shards (attempt 1, 2026-12-12)

Port of Hex M8 from Hex commit `8069abc` (`hexaz/selfplay.py`, `hexaz/farm.py`), with the §2.8 renames and the M12 differences. I left out anything Hex added after its M8: the remote CLI form, the pid file, `HubClient`, `serve_hub` and the hub CLI (M19a/M19b).
- **`tiltaz/runio.py`:** added `validate_latest(obj, rows, cols)` per §2.5. It needs a dict with exactly the 5 keys; `step` an int ≥ 0 (not bool); `file == ckpt_name(step)`; `sha256` matching `[0-9a-f]{64}`; `rows`/`cols` ints equal to the given ones. It returns `obj`.
- **`tiltaz/farm.py` (new, local part):** `ChecksumError`, `HubError`, `HubRejected`, `ShardConflict(HubRejected)`, `HubForbidden(HubRejected)`. `LocalTransport(run_dir)` reads `config.toml` once, at construction, for rows/cols. `latest()` returns None when `latest.json` is missing; otherwise it returns the result of `validate_latest`. `fetch_checkpoint(info)` calls `validate_latest(info, ...)` before reading any file, then checks the sha256 (`ChecksumError`). `push_shard` publishes through `runio.publish_no_replace`: created → "accepted", same → "duplicate", conflict → `ShardConflict`.
- **`tiltaz/selfplay.py` (new):**
  - `play_game(evaluator, rules, cfg, rng)` records `rel`/`until`/`interval`/`mask`/`pi` before each move. `pi = visits/sum`. The temperature is 1 for plies < `temp_moves`, else 0. `z` comes from `outcome` (0 for a draw), never from "the last mover", so a tilt win for the non-mover scores correctly. It calls `MCTS` and `select_action` through module-level names, so the grader can patch them.
  - `new_shard_id`, `write_shard` (fills `rows`/`cols`/`intervals`/`game_lengths`/`n_games`/`n_positions`/`created`/`shard_id`/`worker`; ValueError for a bad worker name before anything is written), `read_shard` (raw arrays, no conversion; ValueError for a non-npz, a bare `.npy` or missing names; a missing file stays `FileNotFoundError`), and `validate_shard`.
  - `validate_shard` checks the §2.5 rules in order: meta key set (exact), run/rows/cols, worker/shard_id, list lengths, game_lengths, the meta intervals inside `tilt_intervals`, array dtypes/shapes, then the per-position rules (interval vs meta, until, rel values and piece count, mask values and the open top row, at least one legal column, pi finite/≥0/sum within 1e-4/0 on masked columns, z ∈ {-1,0,1}).
  - `worker_main` is Hex M8's loop and error routing, with `tilt_every = int(rng.choice(cfg["tilt_intervals"]))` for each game. A `ValueError` from an invalid pointer is never caught, so the worker raises (fatal); the CLI turns it into exit 1.
  - CLI (local form): a bad `--worker` exits 2 via `parser.error`, before anything is created. A run-identity mismatch exits 1. CPU workers use one torch thread, as Hex does (`WORKER_CPU_THREADS = 1`).
- **R62 (`tiltaz/model.py`):** `load_net` now calls `make_net(ckpt["config"])`.
- **Own unit tests `tests/test_selfplay.py` (17):**
  - `validate_latest` returns the same object and rejects bool rows.
  - `z` signs follow the outcome on tilt-off games.
  - `write_shard` guards: meta rows that disagree with the games, an empty list.
  - Extra `validate_shard` rules: extra meta key, shard_id of another worker, bool `n_games`, short `ckpt_steps`, other run, NaN in pi, missing array.
  - `read_shard` on a bare `.npy` and on a missing file.
  - `worker_main`: refuses a run-dir name mismatch; retries a `ChecksumError`, then switches to the newer pointer (so a permanently bad checkpoint does not block); retries a `HubError` push.
  - `LocalTransport`: a missing checkpoint file propagates `FileNotFoundError`.
- **API lookup:** `docs.py` was broken in this session. It printed NOT FOUND for every query, even `torch.nn.Linear` and `numpy -s argmax`; the system `python3` that runs it apparently cannot see the doc venv, and running the venv python directly needed approval. The only numpy/torch calls I used are `np.savez_compressed`, `np.load(allow_pickle=False)`, `np.repeat`, `np.cumsum`, `np.isin`, `np.count_nonzero`, `np.isfinite`, `Generator.choice`/`dirichlet` and `torch.get/set_num_threads`. Hex's identical code and the grader use the same calls, and the passing tests exercise all of them on numpy 2.5.5 / torch 2.15.0+cpu. See U27.
- **Hardware rule:** no device is hard-coded. `worker_main` and the CLI take `device` (default "cpu", from the command line).
- **Test run:** full command: 652 Python passed, 3 deselected (exit 0); 38 Node passed, 0 failed.

### M11: Network (attempt 1, 2026-12-12)

- **`tiltaz/model.py` (new):** the M11 part of §2.2 —
  - `TiltNet(blocks=6, channels=64)`: stem `Conv2d(4, C, 3, padding=1)` →
    `BatchNorm2d` → ReLU; `blocks` residual blocks (conv3x3-BN-ReLU-conv3x3-BN,
    add the input, ReLU); policy head `Conv2d(C, 2, 1)` → `BatchNorm2d(2)` →
    ReLU → `[B,2,R,C]`, then the mean and the max over rows concatenated →
    `[B,4,C]` → `Conv1d(4, 1, 1)` → `[B, C]` logits; value head global-average
    pool → `Linear(C, 64)` → ReLU → `Linear(64, 1)` → `tanh` → `[B, 1]`.
    `forward(x)` returns `(policy_logits, value)`; no layer depends on `rows`
    or `cols` (own test checks every size 4..9 x 4..9 with one weight set).
    Structure mirrors Hex's `hexaz/model.py` (Hex commit `8069abc`) with the
    §2.8 renames and the M11 column-policy head.
  - `make_net(cfg)` uses `cfg["blocks"]`, `cfg["channels"]`.
  - `save_checkpoint(path, net, optimizer, step, cfg, *, ledger=None)`: the
    §2.5 dict with exactly the keys `{"model", "optimizer", "step", "config",
    "rows", "cols", "tilt_intervals", "ledger"}`; `rows`/`cols`/
    `tilt_intervals` from `cfg`; `torch.save` into a `BytesIO`, written through
    `runio.atomic_write_bytes` (module-style call, §2.5). `ledger=None` stores
    the empty ledger; a given ledger is stored with its lists copied, so later
    mutation of the caller's ledger cannot reach the file.
  - `load_net(path, device="cpu")`: `torch.load(..., map_location=device,
    weights_only=True)`, rebuilds the net from the stored config, loads the
    weights (incl. BatchNorm running stats), `.to(device)`, `eval()`, returns
    `(net, ckpt_dict)`.
- **Own unit tests `tests/test_model.py` (11):** size invariance over the whole
  legal range (every rows/cols 4..9, one weight set); extreme-input value
  bounds; `make_net` depth/width from cfg; tanh-after-final-linear hook check
  (the grader's structure, on a small net); gradients reach every parameter
  (M13's trainer needs this); parameter budgets (default 451,532 < 600k;
  `tilt_4x4` net 40,748 < 60k); checkpoint roundtrip incl. BN buffers updated
  by a train-mode forward, exact key set, nested target dir, no `.tmp_`
  residue; ledger copy semantics (mutate the original after saving);
  `save_checkpoint` writes through `runio.atomic_write_bytes` (spy, real
  bytes re-loadable with `weights_only=True`); `load_net` honours the device
  argument; `NetEvaluator(TiltNet)` drives a real search and terminal roots
  are rejected.
- **`tests/test_config.py` (one pin updated, see U26):** M10's merge changed
  `configs/tilt_7x7.toml` to `tilt_intervals = [4, 6, 8]` per DECISIONS.md but
  M0's `EXPECTED` still pinned `[4]`, so `test_committed_configs[tilt_7x7]`
  failed before any M11 change (verified at HEAD `b457141`). Updated the pin
  to `[4, 6, 8]` with a comment citing DECISIONS.md; the test still pins the
  exact config content and types. `test_config.py` is the implementer's own
  unit test (M0 review history, R3 precedent), not a grader; the M11 grader
  was not touched.
- **M0 promise delivered (ticked in PROMISES.md):** "Verify the documented
  dependency install and editable import from outside the checkout with an
  index that provides torch." Verified twice, both from fresh venvs outside
  the checkout:
  1. CPU torch index `https://download.pytorch.org/whl/cpu` (the index the
     team's own `docs/fetch.sh` standardises on): `python3 -m venv` →
     `pip install torch --index-url <cpu>` → `pip install -r
     requirements.txt` (torch satisfied; numpy 2.5.5, onnx 1.23.2, onnxruntime
     1.32.0, pytest 9.2.0 from PyPI) → `pip install -e <checkout>`.
  2. The literal documented commands against the default index (PyPI):
     `python3 -m venv .venv` → `.venv/bin/pip install -r requirements.txt`
     (resolves torch 2.15.0 + the full CUDA stack; a `--dry-run` first proved
     PyPI provides torch) → `.venv/bin/pip install -e .`.
  In both venvs, from cwd `/tmp` with `PYTHONPATH` unset: `import tiltaz`
  resolves to `<checkout>/tiltaz/__init__.py`, `tiltaz.__version__ == "0.1.0"`,
  `tiltaz.model.TiltNet()` builds and a 7x7 forward returns the right shapes
  with values in [-1, 1]. (The verification venvs lived in the scratch dir and
  were left to the 24h prune; scripts were scratch-local, nothing added to the
  repo.)
- **API lookup:** `torch.nn.Conv2d/Conv1d/Linear/BatchNorm2d/ReLU/Tanh/
  Sequential/ModuleList`, `torch.save`, `torch.load` (weights_only), `torch.max`
  (dim form), `torch.relu`, `torch.optim.SGD` looked up with `docs.py` against
  torch 2.15.0+cpu before writing; nothing NOT FOUND.
- **Hardware rule:** no device hard-coded — `model.py` never picks a device
  (callers pass it); `load_net` takes `device` (default "cpu"); own device test
  picks with `torch.cuda.is_available()`. This box is CPU-only.
- **Test run:** full command: 546 Python passed, 3 deselected (exit 0);
  38 Node passed, 0 failed. `./scripts/referee.sh M11` -> RESULT: PASS (exit 0).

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

## Test run
M12 (attempt 1): the full command passed here: 652 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M12` was blocked by the permission layer (needs approval), so I didn't run it. The orchestrator's re-run of the test command is the real result.

**I couldn't run any test.** The permission layer blocked every command that runs code (`pytest`, `node --test`, `python3`, even `chmod +x scripts/referee.sh`) as "requires approval", and nobody was there to approve. A subagent hit the same block. Instead I read every test against the code by hand (assertion messages, key order, the TOML float formatting, the fake-tree interpreter rule). The orchestrator's re-run is the real result.

M1 (attempt 1): this session COULD run code. The full command passed here: 224 Python tests (`-m pytest -q`, exit 0) and 1 Node test (`node --test web/test/*.test.js`). `./scripts/referee.sh M1` prints `RESULT: PASS` with the docs venv on PATH (see the M1 changes above for the bare-`python3` fallback gap).

M7 (attempt 1): the full command passed here: 406 Python passed, 3 deselected (exit 0) and 36 Node tests passed (`web/test/*.test.js` = smoke + M4b + tilt + M7 + mcts). `./scripts/referee.sh M7` -> RESULT: PASS.

M8 (attempt 1): the full command passed here: 500 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M8` -> RESULT: PASS.

M8 (fix round 1): the full command passed here: 501 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M8` -> RESULT: PASS.

M9 (attempt 1): the full command passed here: 522 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M9` -> RESULT: PASS.

M11 (attempt 1): the full command passed here: 546 Python passed, 3 deselected (exit 0) and 38 Node tests passed. `./scripts/referee.sh M11` -> RESULT: PASS (exit 0). First run of the session: 545 passed, 1 failed — the pre-existing stale `tilt_7x7` pin in `tests/test_config.py` (M10 changed the config, nobody updated the test; see U26); after the pin fix everything is green.

## UNSURE
- U27 (M12): `python3 /home/keith/ai-projects/docs/docs.py py ...` printed NOT FOUND for everything in this session, even known APIs (`torch.nn.Linear`, `numpy -s argmax`; `docs.py list` still lists numpy 2.5.5 / torch 2.15.0+cpu). Running it with the venv python needed approval I couldn't get. I used only numpy/torch calls that Hex's M8 code and the grader already use, and the passing tests exercise every one on the installed versions. A reviewer with a working `docs.py` may want to re-check them (list under M12 changes).
- U28 (M12): `validate_shard` requires meta's key set to be **exactly** the 11 §2.5 keys (an extra key is rejected). §2.5 lists the meta keys but does not say "exactly". I chose strict, as for `latest.json` and the checkpoint keys. M13/M19a inherit this.
- U29 (M12): `LocalTransport(run_dir)` reads `config.toml` in its constructor, so it can check pointers against the config's rows/cols. Building one for a run dir without a config raises at construction. The CLI already waits for `config.toml` before building it, as Hex does.
- U30 (M12): the CLI turns a fatal `ValueError` (invalid pointer) or `HubRejected`/`HubForbidden` from `worker_main` into exit 1 with a message on stderr, instead of a traceback. The grader only needs a non-zero exit.
- U26 (M11): I updated one stale pin in `tests/test_config.py` (`EXPECTED["tilt_7x7"]`: `[4]` -> `[4, 6, 8]`). M10's merge (`bf8e7b7`, tests: none) changed `configs/tilt_7x7.toml` per DECISIONS.md ("offered set [4, 6, 8]") without refreshing M0's unit test, so the full command was failing before M11 started (verified at HEAD `b457141`). I treated the committed config as the source of truth (DECISIONS.md overrides SPEC.md) and updated the pin rather than reverting the config; the test still asserts exact content and types, so nothing is weakened. `test_config.py` is the implementer's own unit test per the M0 review history (R3 precedent); the M11 grader was untouched. If the reviewer prefers the other resolution (config back to `[4]`), that contradicts DECISIONS.md — please say so and I'll flip it.
- U25 (M11): the M10 docs have an internal inconsistency I did not touch (not my milestone): `docs/EXPERIMENT.md`'s Choice prose says "Default **<6>**" and DECISIONS.md says "default tilt interval 6", but the machine-readable last line says `default_interval = 4`. §2.7 says later milestones parse that last line, and M23 writes `docs/tilt_offer.json` from it — I added an `M23` promise line to reconcile before parsing (DECISIONS.md wins).

