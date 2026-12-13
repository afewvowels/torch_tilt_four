

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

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

## Test ideas for later — M15 (from the test review, not blocking; for the test owner)
nothing new.
