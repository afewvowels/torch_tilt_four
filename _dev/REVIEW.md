

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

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

- **R71** (nit, optional): `tiltaz/train.py::Trainer.__init__` calls `load_net` before `_check_checkpoint`. `load_net` indexes `ckpt["config"]` and `ckpt["model"]` first, so a checkpoint missing either key fails with a `KeyError` traceback instead of the clean "checkpoint keys ..." error. `main` only catches `OSError`/`ValueError`/`RuntimeError`. The exit is still non-zero, so the SPEC is met. To fix: check the key set on the raw `torch.load` payload before building the net, or add `KeyError` to `main`'s except clause. — DONE (M14): the key set is now checked on the raw `torch.load` payload before `load_net` builds the net (new `_check_ckpt_keys`, reused by `_check_checkpoint`), so a keyless checkpoint fails as the clean "checkpoint keys ..." ValueError. Regression test: `tests/test_train.py::test_r71_resume_rejects_missing_checkpoint_keys_as_value_error`.
- **R72** (nit, optional): `_check_checkpoint` checks that `ledger["shards"]` and `ledger["rejected"]` are lists, but not that `ledger["games_ingested"]` is a non-negative int (not bool). Add that check for symmetry with `validate_latest`. — DONE (M14): `_check_checkpoint` now requires `ledger["games_ingested"]` to be an int >= 0 (bool rejected). Regression test: `tests/test_train.py::test_r72_resume_rejects_a_ledger_with_a_bad_games_ingested`.
- **R73** (nit, optional): §2.8 asks for the Hex commit hash in STATUS.md. M13 records only "read from the Hex checkout on 2026-12-12". Add the hash when git in the Hex checkout can be run. — DONE (M14): git runs in the Hex checkout now; HEAD is `8069abc72299c369dc2c4c13a382c735b21d9ecc`, the same commit M12 recorded as `8069abc` (the checkout has not moved). Recorded in the M13 section of STATUS.md.

VERDICT: APPROVED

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
