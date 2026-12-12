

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


## Codex — 2026-12-12 — after M12 (first pass)

- **R63** — `tiltaz/farm.py::LocalTransport.latest` treats a present `latest.json` containing JSON `null` as a missing pointer. I reproduced the return of `None`. Section 2.5 requires every present pointer to pass `validate_latest`, so a worker must fail with this invalid commit pointer instead of polling indefinitely. Pass a distinct missing-file sentinel to `runio.read_json` and validate the parsed value for every present file. (test, for Claude) Add `null` to the transport and worker cases and assert that the worker calls `latest()` exactly once for every invalid pointer. The current bound of 20 calls permits an implementation that retries before ultimately raising.
- **R64** (test, for Claude) — `tests/milestones/test_M12.py::test_worker_main_switches_to_a_new_checkpoint_before_the_next_game` uses one game per shard, changes the pointer on push, and re-seeds both checkpoint initializations identically. It checks fetches and metadata without verifying the evaluator that played each game. An in-memory change to `tiltaz/selfplay.py::worker_main` that checks the pointer only at shard boundaries and keeps using the first evaluator still passes. Use two games in one shard, switch the pointer during game one, and check the evaluator received by each game using distinct checkpoint weights or tagged nets. Assert `ckpt_steps == [1, 2]` on the single published shard.
- **R65** (test, for Claude) — `tests/milestones/test_M12.py::test_write_shard_read_shard_round_trip_dtypes_meta_and_name` checks the completed file and the absence of temp files. The separate fsync tests exercise the storage helpers directly. An in-memory change to `tiltaz/selfplay.py::write_shard` that writes straight to the final outbox path passes the round-trip test, even though a killed worker could leave a partial shard for the next worker to publish. Spy on `runio.atomic_write_bytes` in the round-trip test and assert that it receives the final path and the complete archive bytes.
- **R66** (test, for Claude) — `tests/milestones/test_M12.py::test_worker_main_returns_when_stop_appears_during_the_run` creates STOP during a successful push. It exercises the between-game check in `tiltaz/selfplay.py::worker_main` and misses the checkpoint poll and retry waits. Add a STOP case after `latest()` returns `None` and a case during a retryable outbox push. Use a controlled clock or synchronization to assert exit before the next transport call and verify the pending shard stays in the outbox after an interrupted retry.

The promises due through M12 are ticked. The offline API lookups worked when invoked with the docs venv's Python and confirmed the NumPy 2.5.5 and PyTorch 2.15.0+cpu APIs used by the changes.

The requested test command exited 0. Pytest reported 652 passed and 3 deselected. Node v22.6.0 reported all five test files passed. The two in-memory mutations left the checkout unchanged.

VERDICT: CHANGES
