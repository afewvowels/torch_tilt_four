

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

