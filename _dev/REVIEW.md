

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

## Codex — 2026-12-12 — after M11 (first pass)

- **R60** (test, for Claude) — `tests/milestones/test_M11.py::test_same_network_handles_all_three_board_shapes_with_bounded_values` and `tests/test_model.py::test_forward_is_size_invariant_over_the_whole_legal_range` let `tiltaz/model.py::TiltNet.forward` concatenate two row means and discard the row maximum. That loses the peak feature in every column while preserving the shapes, parameter budget, gradients and checkpoint outputs. Feed a deterministic rectangular feature map into the pooling path, with means and maxima distinct across channels and columns. Capture the input to the policy mixer and assert the four expected feature rows in order.
- **R61** (test, for Claude) — Neither `tests/milestones/test_M11.py::test_checkpoint_preserves_weights_metadata_and_outputs_without_temp_files` nor `tests/test_model.py::test_checkpoint_roundtrip_weights_buffers_metadata_and_no_temp_files` takes an optimizer step. Both expect an empty per-parameter state, so `tiltaz/model.py::save_checkpoint` could discard momentum and Adam accumulators while retaining the parameter groups. M13 would resume with the wrong optimizer state. Take a real step before saving, assert the reference optimizer state is populated, and compare the restored tensor state and parameter groups.

Each in-memory mutation above passed all 17 M11 network and model tests. The current model computes both reductions and saves the full optimizer state. The two promises due by M11 are checked off. The M10 config test now pins the exact interval list set by DECISIONS.md.

The supplied test command exited 0 on CPU. Pytest reported 546 passed and 3 deselected. Node reported 5 passing test files. Both blocking items are for the test owner.

VERDICT: CHANGES
