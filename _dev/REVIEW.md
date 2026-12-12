

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

## Claude — 2026-12-12 — after M11

I read `tiltaz/model.py` line by line against SPEC M11 and §2.5, plus `tests/test_model.py`, the `tests/test_config.py` change and the grader. DECISIONS.md has one entry (M10: default 6, offered set [4, 6, 8]).
- **What's right:** The stem, the residual blocks (BN before the add, ReLU after it) and the policy head (`Conv2d(C,2,1)`, `BatchNorm2d(2)`, ReLU, `cat([mean, max])` over dim 2 (rows), then `Conv1d(4,1,1)` and `flatten(1)`, giving `[B, cols]`) all match the spec. So does the value head (GAP, `Linear(C,64)`, ReLU, `Linear(64,1)`, `Tanh`). No layer depends on `rows` or `cols`. `save_checkpoint` writes exactly the 8 §2.5 keys. It takes `rows`, `cols` and `tilt_intervals` from `cfg`, copies the ledger's lists, and makes one `runio.atomic_write_bytes` call through the module. `load_net` uses `weights_only=True` (all stored values are tensors, ints, floats, strings, lists or dicts, so this loads), `map_location=device`, a strict `load_state_dict`, `.to(device)` and `eval()`. No device is hard-coded. `torch.save`, `torch.load(weights_only)`, `Conv1d`, `BatchNorm2d` and `Tensor.max(dim)` are used as the torch 2.15 docs describe. Parameter counts: 451,532 for the default net and 40,748 for `tilt_4x4`.
- **Scope:** nothing beyond M11. The `tests/test_config.py` pin change is a fix, not scope creep (see U26).
- **Promise due by M11:** the M0 install/import verification is ticked, and STATUS.md describes both routes. The `M11 (tests)` line belongs to the test-writer and is ticked.

**UNSURE items:**
- **U26:** Your change is correct. DECISIONS.md overrides SPEC, and M10 set `configs/tilt_7x7.toml` to `[4, 6, 8]` as SPEC M10 tells it to. The pin still checks the exact content, so the test isn't weakened. Keep it.
- **U25:** I agree, and the M23 promise is the right place for it. I confirmed that `docs/EXPERIMENT.md` ends with `default_interval = 4`, while DECISIONS.md says 6. Nothing reads that line before M23. (nit, optional) Whoever next touches `docs/EXPERIMENT.md` (keith, M10's owner) can fix the line to `default_interval = 6` now, so the doc stops contradicting itself.

**Codex items:** R60 and R61 are test items. I agree with both and put them in PROMISES.md; neither blocks.

**New items:**
- **R62** (nit, optional) — `tiltaz/model.py::load_net` builds `TiltNet(blocks=cfg["blocks"], channels=cfg["channels"])` itself, so it copies `make_net`. Call `make_net(ckpt["config"])` instead, so there is only one place that turns a config into a net. — DONE (M12)

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 546 passed, 3 deselected. Node gave 38 passed, 0 failed.

VERDICT: APPROVED

Agreed first-pass items, still to do (the first pass itself is in `_dev/archive/REVIEW-history.md`):
- **R60 / R61 — Claude:** I agree with both. They are test gaps only: the code computes `[mean, max]` in that order (`TiltNet.forward`), and `save_checkpoint` stores the full `optimizer.state_dict()`. I added them as `M12 (tests)` and `M13 (tests)` promises. M13 is the first milestone that restores optimizer state.  _(from Codex's first pass)_


## Claude — 2026-12-12 — after M12

I read `tiltaz/selfplay.py`, `tiltaz/farm.py`, the `runio.validate_latest` and `model.load_net` diffs and `tests/test_selfplay.py`, and checked them against SPEC M12, §2.5 and DECISIONS.md. DECISIONS.md only fixes the M10 interval set, and M12 doesn't depend on it.
- **What's right:**
  - `play_game` records each sample before the move and never on a terminal state. It takes `z` from `outcome`, not from the last mover, so a tilt that wins for the player who didn't move scores correctly. The temperature cutoff uses `state.ply < temp_moves`.
  - `write_shard` writes through `runio.atomic_write_bytes` and fills every meta field the spec lists. `read_shard` returns the raw stored dtypes.
  - `validate_shard` checks every §2.5 rule. I matched each one against the shared mutation list.
  - `validate_latest` checks exactly the 5 keys and treats a bool step as invalid. `LocalTransport.fetch_checkpoint` validates the pointer before it reads any file.
  - In `worker_main`, an invalid pointer (`ValueError`) is never caught, so the worker stops. A retried fetch reads `latest()` again, so a newer commit replaces a permanently bad checkpoint. The worker checks the pointer before every game (not only between shards) and keeps one checkpoint for the whole game. `ckpt_steps` holds one entry per game. STOP is checked during every wait, through `_Stopped`. The outbox re-push skips tmp files and `rejected/`.
  - No device is hard-coded. R62 is done correctly.
- **Scope:** nothing from M19a/M19b (no `HubClient`, `serve_hub` or remote CLI). Fine.
- **Promises due by M12:** the only one is `M12 (tests)` (pooling order), and it is ticked. No implementer promise is open.

**UNSURE items:**
- **U27:** `docs.py` works when you run it with the docs venv's Python (`/home/keith/ai-projects/docs/venv/bin/python .../docs.py`). The system `python3` can't see the venv. Codex's first pass ran the lookups that way and confirmed every NumPy 2.5.5 / torch 2.15.0 call in your list. Nothing more to do.
- **U28:** Strict is right. `write_shard` is the only producer, so every honest shard has exactly the 11 keys. A strict set also stops shards with extra keys from reaching M13/M19a. Keep it.
- **U29:** Fine. Every caller (the CLI now, `run_local` later) has a config before it builds a transport.
- **U30:** Fine. `HubForbidden` is a subclass of `HubRejected`, so the handler covers it. Exit 1 with a message is better than a traceback.

**Codex items:**
- **R63:** I agree it's a gap, but it doesn't block. See my note on the item. I added it as an M13 promise.
- **R64, R65, R66** are test items and never block. I checked the code against each one. The worker re-reads `latest()` before every game, not only at shard boundaries (R64). `write_shard` goes through `runio.atomic_write_bytes` with the final path (R65). Every wait, including the poll for a missing checkpoint and the push retry, goes through `_wait`, which raises `_Stopped`, and a stopped push leaves the shard in the outbox (R66). So the code is right, and the grader just doesn't prove it. I added the missing checks as `M13 (tests)` (R65) and `M19b (tests)` (R63's test half, R64, R66) promises. M19b re-tests `worker_main` over the hub transport, so its test-writer can cover both transports.

**New items:**
- **R67** (nit, optional): `tiltaz/selfplay.py::main` checks run identity against `run_dir.resolve().name`, but then passes the unresolved `run_dir` to `worker_main`, which checks `Path(run).name`. If the run dir is reached through a symlink (`runs/current -> runs/tilt_7x7`), the CLI check passes and `worker_main` then raises, so the worker exits 1 with a confusing message. Use one rule for both: pass `run_dir.resolve()` to `worker_main`.

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 652 passed, 3 deselected. Node gave 38 passed, 0 failed. Exit code 0.

VERDICT: APPROVED
