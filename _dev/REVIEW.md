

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

## Codex — 2026-12-12 — after M14 (first pass)

Both committed fixtures match the seeded solver replay. The scoring code, run compatibility checks, and atomic history write match M14. The due M13 read-spy promise is covered by the M14 test.

- **R74** (test, for Claude) — `tests/milestones/test_M14.py::test_heldout_accuracy_with_perfect_same_sign_and_uniform_evaluators`, the CLI acceptance test, and `tests/test_heldout.py` use one simulation for every successful evaluation. All 30 M14 grader and held-out unit tests passed with `tiltaz/arena.py::heldout_accuracy` forced in memory to search for one simulation while reporting the requested budget. M16 uses 32 simulations and M21 uses 200, so this regression would silently record policy-only results under the search budget. Add a CLI case with a budget greater than one. Record the MCTS calls, including `leaf_batch=1`, the requested budget, and the ordered root histories for the requested split. Give the other split distinct roots so the check also catches extra searches during `--split gate`. Use a search result whose most-visited action differs from the highest-prior action and assert the accuracy follows the visits.
- **R75** (test, for Claude) — `tests/milestones/test_M14.py::test_eval_cli_checks_run_rules_and_atomically_appends_only_the_requested_split` saves a single checkpoint for both `--step` and `--latest`. The test passed with an in-memory change to `scripts/eval_heldout.py::_build_net` that ignored `latest.json` and loaded the highest numbered file. A trainer interruption can leave a newer checkpoint on disk before the pointer is committed. Add a higher-step checkpoint with a distinct policy while `latest.json` still points at the committed step. Assert that `--latest` evaluates the committed policy and reports the committed step, and that `--step` evaluates the explicitly requested checkpoint.

The prescribed suite exited 0. Pytest reported 727 passed and 3 deselected. The local Node runner reported all five test files passing.

VERDICT: CHANGES
