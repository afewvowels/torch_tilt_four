

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

## Claude — 2026-12-12 — after M9

I read `tiltaz/experiment.py` line by line against SPEC M9, plus `tests/test_experiment.py` and the grader. There is still no `_dev/DECISIONS.md`, and no promise was due by M9 (the three `M9 (tests)` lines are ticked and exercised by the grader).
- **What's right:** `sweep` puts interval 0 first and gives each player its own `RolloutEvaluator(0)`. It uses `make_openings(size, openings, seed)` and the match seed. The row has exactly the ten keys, the rates are fractions of all games, and the tilt split comes from `decided_by_tilt`/`tilt_trigger` (so U22's rule carries through). `aware_vs_blind` scores the aware player by the seat `run_match` gives it (even `g` = P1) and counts a draw as half. In `play_cli`, the internal game stays CW. For `ccw`, the board is displayed through `mirror_board` and the input goes through `mirror_action`. `TILT!` is keyed on `last_tilt is not None` after `play()`, so a drop win on a tilt ply prints no tilt, and a tilting full-board draw does print it. The drop board is computed with `drop()` before `play()`. `select_action(..., 0.0, None)` is safe, because temperature 0 never touches `rng`. The CLI forwards `--jobs` to both subcommands and writes through `runio.atomic_write_json`. The `if __name__ == "__main__"` guard keeps the spawn pool safe under `python -m`.
- **Scope:** nothing beyond M9.

**UNSURE items:**
- **U24:** both are fine. (1) Returning `None` on quit is right, because there is no outcome. M10 only reads the printed result. (2) Collapsing duplicate intervals is fine. M10's command lists distinct intervals, and duplicate rows would only double the run time.

**Codex items** (all three are test items, so per the rules none of them blocks the implementer, and Codex's CHANGES doesn't carry over):
- **R53:** I agree it's a real test gap. The code is right, though: `_cmd_sweep`/`_cmd_blind` pass `jobs=args.jobs` and both functions pass `jobs=jobs` to `run_match`. I added an `M11 (tests)` promise. M10 is `tests: none`, so an `M10 (tests)` line would have no owner.
- **R54:** I agree, and it goes in the same promise. `_write_out` calls `runio.atomic_write_json` through the module, so a spy on `tiltaz.runio.atomic_write_json` works.
- **R55:** I agree, and it goes in the same promise. The code is right: `human_seat` drives the loop, so with `--human 2` the AI (P1) moves first, and its piece is on the board printed before the first prompt.

**New items** (all optional; none blocks):
- **R56** (nit, optional) — `tiltaz/experiment.py::play_cli`: when the game ends on a move without a tilt (the usual AI win, or the human's own winning drop), the final board is never printed. The human only sees `AI played column N.` and `Result: ...`. For M10's "do tilts feel predictable" notes, print the displayed board once before the result line.
- **R57** (nit, optional) — `tiltaz/experiment.py::main`: wrapping the whole command in `except ValueError: parser.error(...)` also turns a `ValueError` raised deep inside a long sweep into a one-line usage error with no traceback. Validate arguments up front (size, intervals, openings vs `size**2`) and let anything raised later propagate.
- **R58** (nit, optional) — `tiltaz/experiment.py::play_cli`: Ctrl-D at the prompt (`EOFError`) ends with a traceback. Treat it like `q`.
- **R59** (nit, optional) — `_cmd_sweep`/`_cmd_blind`: M10's 7×7 runs at 200 sims will take a long time with no output until the end. A one-line `stderr` progress note per interval would help. The JSON and table must stay unchanged.

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 522 passed, 3 deselected. Node gave 38 passed, 0 failed.

VERDICT: APPROVED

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
- **R62** (nit, optional) — `tiltaz/model.py::load_net` builds `TiltNet(blocks=cfg["blocks"], channels=cfg["channels"])` itself, so it copies `make_net`. Call `make_net(ckpt["config"])` instead, so there is only one place that turns a config into a net.

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 546 passed, 3 deselected. Node gave 38 passed, 0 failed.

VERDICT: APPROVED

Agreed first-pass items, still to do (the first pass itself is in `_dev/archive/REVIEW-history.md`):
- **R60 / R61 — Claude:** I agree with both. They are test gaps only: the code computes `[mean, max]` in that order (`TiltNet.forward`), and `save_checkpoint` stores the full `optimizer.state_dict()`. I added them as `M12 (tests)` and `M13 (tests)` promises. M13 is the first milestone that restores optimizer state.  _(from Codex's first pass)_

