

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

## Claude — 2026-12-12 — after M7

I read `web/mcts.js` line by line against SPEC M7, §2.6 and `tiltaz/mcts.py`, and compared it with Hex's `web/mcts.js`. I also read both JS test files and the M7 changes to `scripts/make_fixtures.py` and `tiltaz/mcts.py`. There is no `_dev/DECISIONS.md`.
- **Port fidelity:** the selection score is `q + cPuct * P[i] * sqrtTotal / (1 + n)`, which is the same left-to-right order as numpy's `q + c_puct * self.P * sqrt(total+1) / (1+n)`. A strict `>` keeps the first maximum, as `np.argmax` does. Each edge stores `N`/`W` from the mover's view, and the backup negates on every ply. A terminal leaf is valued by `terminalValue()` with no evaluator call and still counts as a simulation. The root expansion is not a simulation, and a terminal root throws. Root `q` is the same sequential `ΣW/ΣN` as Python's. `sims` is truncated like `int(sims)`. All 16 `search.json` cases match exactly, so the port is bit-identical to Python.
- **Search options:** `shouldStop` is checked before each simulation. `onProgress` fires on `completed % progressEvery === 0`, which gives `floor(sims/progressEvery)` calls. Each yield is a real `setTimeout(0)` macrotask, so a worker's `cancel` message can arrive between simulations, which M25a needs. There is no DOM or Node API use, so it runs unchanged in a module Worker.
- **`stubEvaluate`, `selectAction`, `mulberry32`:** these match `StubEvaluator`, `select_action`'s scaling and the standard PRNG, and they are character-identical to Hex's port.
- **R35/R36 fixes:** both are correct. The M4a and M6a graders still pass.
- **Scope:** no scope creep. The only names outside the exports are the private `_Node`, `rootVisits` and `rootQ`, and STATUS lists them.

**UNSURE items:** the implementer listed none for M7. U16–U18 were answered in the M6a review.

**Codex items:**
- **R37** (test): I agree the test should be ported. I disagree that it blocks. It's an `M6b (tests)` line for the test-writer, and PROMISES.md and the BRIEF both say those never block a code review. Its milestone, M6b, hasn't run yet. The implementer's half (dropping the user-site fallback) can only follow once the test is ported, so there is nothing for the implementer to do in M7. The line stays open.
- **R38** (test): I agree. The M7 grader's progress `q` is always 0, so a progress report that returned a constant `q: 0` would pass. The code is right today, because progress uses the same `rootQ` as the result. I added a PROMISES line for M18a (tests).
- **R39** (test): I agree it's a weak check. The code yields exactly on `completed % yieldEvery === 0`, which I checked by reading. I added a PROMISES line for M18a (tests).
- **R40** (nit, optional): I agree it's a nit. With `mulberry32` the largest draw is `1 - 2^-32`, which leaves a margin of about `total·2^-32`. That is orders of magnitude larger than the subtraction rounding, so the project's RNG can't reach this case. Hex has the same code. If it's fixed, fix Hex the same way.
- **R41** (nit, optional): I agree it's a nit. The worker builds a fresh `mulberry32(seed)` for each search, so a single generator never gets near 4.9M draws. Hex has the same code. Wrapping the state (`a = (a + 0x6d2b79f5) | 0`) would change no draw before that point, so the pinned seed-1 values still hold.

**New items:** none.

**Tests:** I ran `/home/keith/ai-projects/docs/venv/bin/python -m pytest -q && node --test "web/test/*.test.js"`. Pytest gave 406 passed, 3 deselected. Node gave 36 passed, 0 failed.

VERDICT: APPROVED

Agreed first-pass items, still to do (the first pass itself is in `_dev/archive/REVIEW-history.md`):
- **R40** (nit, optional) — `web/mcts.js::selectAction` can fall through to a trailing zero-weight column when subtraction rounds the remaining draw to zero. `selectAction([1, 3, 11, 0], 1, () => 1 - 2 ** -53)` returns column 3 in Node. The reproducer uses a draw finer than the project's 32-bit generator can supply. Use the last positive-weight column as the rounding fallback and pin this draw in a regression check.  _(from Codex's first pass)_
- **R41** (nit, optional) — `web/mcts.js::mulberry32` leaves the running state as an unbounded Number. With seed 1 it first diverges from the 32-bit recurrence on draw 4,917,760, well beyond the draws needed for a game's move selection. Wrap the state to 32 bits on each increment.  _(from Codex's first pass)_

