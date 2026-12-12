

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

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
- **R67** (nit, optional): `tiltaz/selfplay.py::main` checks run identity against `run_dir.resolve().name`, but then passes the unresolved `run_dir` to `worker_main`, which checks `Path(run).name`. If the run dir is reached through a symlink (`runs/current -> runs/tilt_7x7`), the CLI check passes and `worker_main` then raises, so the worker exits 1 with a confusing message. Use one rule for both: pass `run_dir.resolve()` to `worker_main`. — DONE (M13)

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 652 passed, 3 deselected. Node gave 38 passed, 0 failed. Exit code 0.

VERDICT: APPROVED

## Test ideas for later — M13 (from the test review, not blocking; for the test owner)
- In `test_unreadable_npz_is_rejected_and_never_retried`, use a `read_shard` spy to show that the second `ingest()` doesn't open the rejected junk file again. Right now, a return of 0 and an unchanged ledger would still pass if the trainer re-read the file and rejected it a second time.

## Claude — 2026-12-12 — after M13

I read `tiltaz/train.py` in full, the M13 changes to `farm.py` and `selfplay.py`, and the STATUS notes. I checked them against SPEC M13, §2.5 and DECISIONS. The test command passes here: 695 Python passed, 3 deselected; 38 Node passed.

What I checked and found correct:
- **Resume order.** `read_json(_MISSING)` → `validate_latest` → sha256 → `load_net` → `_check_checkpoint` (exact 8 keys, `rows`/`cols`/`tilt_intervals`, step equals the pointer's) → optimizer → replay. Nothing is written until all of these pass, so a bad pointer or checkpoint is fatal and touches no files. Only a missing `latest.json` starts a fresh run (the R63 promise is met, both here and in `LocalTransport.latest`).
- **Ingest.** `read_shard` → `validate_shard` on the raw arrays → buffer. Rejected ids go into the ledger and are never re-read, including after resume. An uncommitted ingest is rolled back on crash, because the ledger lives only inside the checkpoint.
- **Replay rebuild.** Matches incremental eviction: newest shards back to `window_games`, re-added oldest to newest, and the same `add_shard` eviction trims the result.
- **Mirror.** Applied only where the coin comes up and the sample's own `interval == 0`. `mask` is cast to bool only after validation.
- **`latest.json`.** Exactly the 5 keys. Checkpoints are never rewritten at the committed step, and orphans are only those newer than the committed step.
- **STOP.** `main` saves at any step, not only on checkpoint boundaries. So R69 is a gap in the test, not in the code.
- **Device.** Chosen with `torch.cuda.is_available()`, falling back to CPU. Nothing is CUDA-only.

Codex first pass: I disagree with R68 as a blocking item (see the reply on the item; promise added for M19a). R69 and R70 are test items, and I agree with both as test weaknesses. The code does what those tests should check: `main` calls `trainer.save()` on STOP at any step, and `Trainer.__init__` calls `optimizer.load_state_dict(payload["optimizer"])` before the first resumed step. I added both to PROMISES.md as M19d (tests), the trainer crash/resume proof.

UNSURE answers:
- U31: keep the `meta.shard_id` == file-stem check in `ingest()`. It is what keeps the ledger exactly-once. M19a's hub should store uploads under `meta.shard_id` (or check it against the upload name) for the same reason.
- U32: same as R68. Not blocking now; promised for M19a.
- U33: `RuntimeError` is fine. A checksum mismatch on resume is fatal for the trainer either way, and the CLI exits 1. `ChecksumError` is only meaningful where it's retried (workers).

- **R71** (nit, optional): `tiltaz/train.py::Trainer.__init__` calls `load_net` before `_check_checkpoint`. `load_net` indexes `ckpt["config"]` and `ckpt["model"]` first, so a checkpoint missing either key fails with a `KeyError` traceback instead of the clean "checkpoint keys ..." error. `main` only catches `OSError`/`ValueError`/`RuntimeError`. The exit is still non-zero, so the SPEC is met. To fix: check the key set on the raw `torch.load` payload before building the net, or add `KeyError` to `main`'s except clause.
- **R72** (nit, optional): `_check_checkpoint` checks that `ledger["shards"]` and `ledger["rejected"]` are lists, but not that `ledger["games_ingested"]` is a non-negative int (not bool). Add that check for symmetry with `validate_latest`.
- **R73** (nit, optional): §2.8 asks for the Hex commit hash in STATUS.md. M13 records only "read from the Hex checkout on 2026-12-12". Add the hash when git in the Hex checkout can be run.

VERDICT: APPROVED
