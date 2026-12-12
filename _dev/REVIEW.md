

_Reviews of finished milestones are in `_dev/archive/REVIEW-history.md`._

## Claude — 2026-12-12 — after M6a

I read `tiltaz/mcts.py` line by line against SPEC M6a and Hex SPEC M5. I also diffed it by eye against Hex's `hexaz/mcts.py`, and read `make_search()`, `search.json` and `tests/test_mcts.py`. There is no `_dev/DECISIONS.md`.
- **Serial rules:** the root expansion is one evaluator call and is not counted as a simulation. A terminal root raises `ValueError`. Dirichlet noise covers the legal columns in ascending order and draws from the caller's `rng` directly (not a copy). Edges hold `N`/`W`/`P`, with `W` from the mover's view. The PUCT score is `q + c*p*sqrt(total+1)/(1+n)`, and `np.argmax` picks the first strict maximum. A terminal leaf is valued by `terminal_value()` with no evaluator call and still counts as a simulation. The backup negates at every ply, tilting plies included.
- **Port fidelity:** this is Hex's code with the virtual-loss path removed and the listed differences applied (columns as actions, no `decode_policy`, alpha 1.0). Root `q` is a sequential Python sum, which is the order M7's JS will reproduce. With ≤ 9 columns this avoids any numpy pairwise-sum difference, which is a good call.
- **Evaluators:** `StubEvaluator` uses `ply` for the weights and `moves` for the value, as SPEC says. For a `from_board` start, `moves` counts from that start, and `search.json` stores `start_board` plus `moves`, so M7 can mirror it exactly. `NetEvaluator` works as specified: it masks in float64 with `-inf`, applies softmax under `no_grad`, and reshapes the value to `[B]`.
- **Fixture:** it has 16 cases covering (4,4,3), (6,7,0) and (7,7,4), the R2–R5 starts, and sims 1/8/64. The format matches SPEC, with flat row-major `start_board`.
- **`leaf_batch`:** any value other than 1 raises `NotImplementedError`.

**Answers to the implementer's UNSURE items:**
- **U16:** accepted. See my reply on R32.
- **U17:** `docs.py` gives NOT FOUND under the system `python3`, and I couldn't run it under the docs venv here either. Codex did run it under the docs venv and confirmed the NumPy and torch calls. The passing tests exercise all of them anyway.
- **U18:** raising in `__init__` is fine.

**Codex items:**
- **R32:** not needed (reply on the item).
- **R33 and R34** (tests): I agree with both. I checked by reading the code: `NetEvaluator` uses both heads, and the noise uses the caller's generator without copying it, so the code is right today. The tests just don't pin either behaviour. I added both checks to PROMISES as `M6b (tests)` lines.

**New items:**
- **R35** (nit, optional): `NetEvaluator.__init__` calls `net.to(device)` and `net.eval()` on the caller's net. A caller that shares a net with a trainer would find it moved and left in eval mode. Hex does the same, so either document this in the docstring or leave it, as long as later milestones (M12 and M13) build a separate net for evaluation. — DONE (M7): the `NetEvaluator` docstring now says the caller's net is moved to `device` and left in eval mode, and to pass a net nothing else needs.
- **R36** (nit, optional): in `scripts/make_fixtures.py::_ensure_tiltaz`, every candidate is inserted at `sys.path[0]`, so the user-site dir ends up ahead of the checkout root. Inside a venv, a stale `tiltaz` in `~/.local` would then shadow the checkout. Append the user site after the checkout instead. This goes away anyway once the PROMISES line 31 follow-up lands. — DONE (M7): the checkout root is inserted at `sys.path[0]` and the user site is appended after it; the M4a grader (user-base-only fallback) and the M6a grader (PYTHONPATH route) both still pass in the full run.

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 406 passed, 3 deselected; Node gave 20 passed, 0 failed.

VERDICT: APPROVED
