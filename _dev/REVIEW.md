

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
