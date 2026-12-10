# OUTLINE.md: torch_tilt_four

Big picture for IDEA.md (issue #1), written before milestones. Nothing here is final until the user signs off.

> **Note on project type:** the pipeline calls this a "Factorio mod", but like torch_hex_alphazero it is a Python/PyTorch training project plus a static JS page. Nothing goes into Factorio, so `ftest.py` and `api.py` don't apply. The referees should be **pytest** and **`node --test`** (Q1).
>
> **Note on Hex:** torch_hex_alphazero has an outline (incl. review items O1–O7) but no code yet. This outline deliberately mirrors its architecture, contract style and file layout so the training loop can be copied across (Q2).

## 1. Goal
Tilt Four is a new game: Connect Four where, every N plies, the board turns 90° and every piece falls in the new direction of gravity. An AlphaZero-style agent learns it from scratch on the home mini PC farm, and visitors play it on keithbsmith.com in the browser, fully client-side. The board visibly rotates and pieces tumble; the page shows the AI's win estimate and a countdown/preview of the next tilt. Difficulty levels are training snapshots. It's for curious site visitors, and its pitch is that nobody has instincts for this game, so the AI's play is genuinely new. Training credibility comes from first proving the same pipeline on plain Connect Four against a perfect solver.

## 2. Scope
**In**
- Rules in pure Python (`tiltaz/game.py`): R×C board, drops, four-in-a-row, tilt every N plies (0 = off = plain Connect Four), settling, the simultaneous-four rule. Fully covered by pytest.
- Ground truth: an exact memoised solver for tiny boards *with tilt on* (4×4, maybe 5×4), and a test-time wrapper around an external perfect Connect Four solver for 6×7 with tilt off.
- A quick, network-free experiment to pick the default tilt interval (Q5).
- The AlphaZero loop (MCTS, ResNet, self-play, trainer, arena, farm handoff, ONNX export), copied from Hex and adapted.
- A static web page: board UI with rotate-and-tumble animation, JS rules port, browser MCTS on onnxruntime-web in a Worker, AI win estimate, next-tilt countdown and preview, difficulty and preset pickers.

**Non-goals (deliberately out)**
- Free-form settings on the site. Visitors pick from a few trained **presets** (Q6), not arbitrary size/interval combos the net never saw.
- Player-chosen tilt direction in v1 (Q3). Tilts of 180°, random tilts, or other variants.
- Solving Tilt Four, or matching a perfect solver's strength in plain Connect Four (it's a correctness check, not the exhibit).
- Any server, multiplayer, accounts, storage of visitors' games, training in the browser.
- A shared Hex/Tilt library before both projects work (Q2). Native/C++ speedups unless measurements demand them.

## 3. Approach and architecture
Same pipeline as Hex: `farm selfplay ×N --shards--> GPU trainer --ckpt--> arena/export --> web/models/*.onnx + manifest.json --> static page`.

- **State in the screen frame (key simplification):** the board array is always stored as the viewer sees it, so gravity always points **down** and an action is always a column. A tilt is `np.rot90` of the array (clockwise by default) followed by `settle()`, which compacts each column downward, preserving order. A non-square board swaps R and C on each tilt; that's legal but presets use square boards for tilt mode. No canonical rotation is needed anywhere: the network, MCTS and UI all see "drop into a column".
- **Turn order within one ply:** (1) drop in a column; (2) if the mover has four, mover wins, no tilt; (3) if `ply % N == 0` and N > 0, tilt and settle, then scan the whole board: one player has four → that player wins (even if it's not the mover); both → resolved by the simultaneous-four rule (Q4, recommended draw); (4) board full → draw.
- **`settle()` returns the moves** `[(from_r, from_c, to_r, to_c), ...]` as well as the new board, so the web animation and tests use the same truth.
- **Network (`tiltaz/model.py`):** fully convolutional ResNet (start ~6 blocks × 64 ch). Policy head: conv → collapse rows → one logit per column (size-agnostic). Value head: global pool → tanh, from the side to move. Input planes: own, opponent, tilt-enabled, plies-until-tilt (as `k/N` constant plane), tilt-direction (cw = 1). Without the countdown plane the net can't see that a tilt is coming, which is the whole game.
- **Symmetry:** a left-right mirror maps a clockwise game to a counter-clockwise one. So mirror augmentation flips the direction plane too. That doubles data and gives a CCW mode almost for free.
- **MCTS / self-play / trainer / arena / farm / export:** copied from Hex once Hex's single-machine loop is proven, using the same `Game` interface (`legal_actions`, `play`, `terminal_value`, `encode`, `decode_policy`), the same PUCT + batched leaves, the same farm handoff protocol (immutable checkpoints, temp-then-rename, `latest.json`, shard IDs, `ingested.json` ledger) and the same ONNX batch-1 export plus parity check. Fixes found in one project get ported to the other by hand.
- **Ground truth:**
  - *Plain C4 6×7:* Pascal Pons' `connect4` solver (C++, built locally, used only in tests and evaluation, never shipped; licence **UNSURE**, checked in phase 1) and its published labelled test-position sets as a held-out benchmark.
  - *Tilt on:* `tiltaz/solver.py`, an exact negamax with a transposition table for tiny boards. This matters: the 6×7 check proves the loop works but never exercises tilt code. The tiny tilt board proves the net learns tilt timing.
- **Web (`web/`):** plain ES modules, vendored pinned onnxruntime-web (single-thread WASM), search in a Worker with `{gameId, ply}` stale-result dropping (Hex §3c). Animation: CSS-rotate the board element 90°, then re-render in the new frame and animate each piece along its `settle()` move. Preview: a "tilt in k moves" badge, plus an optional ghost overlay showing where pieces would land, computed by the JS rules (no net). Win estimate is always "AI's chance to win", `(1 + Q_ai)/2`.
- **Data lives:** `runs/` on the shared dir (git-ignored) for shards and checkpoints; `configs/*.toml` for runs; shipped models and manifest in `web/models/`; fixtures in `tests/fixtures/`.

### 3a. Shared Python/JS contract (Python is the reference)
- `board[r][c]`, r from the top of the screen frame; action = column `c`, policy length = current C.
- Tilt direction `cw`: new board = `rot90(board, k=-1)` then settle. `ccw` = `rot90(board, k=1)`.
- Value is from the side to move; backup negates every ply, including the ply that triggered a tilt.
- Fixtures written by Python and replayed by `node --test`: `games.json` (move lists with expected board after each ply, tilts, tilt wins for the non-mover, double-four draws, full-board draws), `settle.json` (boards → settled board and piece moves), `encode.json` (input planes and legal masks, incl. mirrored/CCW cases), `search.json` (MCTS with a stub evaluator, incl. terminal leaves right after a tilt).

## 4. Fixed names
| Thing | Name |
|---|---|
| Python package | `tiltaz/` (`game.py`, `solver.py`, `c4solver.py` (wrapper), `mcts.py`, `model.py`, `selfplay.py`, `train.py`, `arena.py`, `export.py`, `farm.py`, `experiment.py`) |
| Core classes | `TiltState`, `TiltNet`, `MCTS`, `ReplayBuffer` |
| Players / cells | `P1 = 1` moves first, `P2 = -1`, empty `0`; board `int8 [R, C]` |
| Rule settings | `rows`, `cols`, `tilt_every` (plies, 0 = off), `tilt_dir` (`cw`/`ccw`), simultaneous-four rule fixed in code (Q4) |
| Net input | `float32 [B, 5, R, C]`: own, opponent, tilt_enabled, plies_until_tilt/N, dir_cw |
| ONNX I/O | input `board`; outputs `policy_logits [B, C]`, `value [B, 1]` |
| Config | `configs/<run>.toml`: the rule settings + `blocks`, `channels`, `sims_selfplay`, `batch_size`, `lr`, `window_games`, `ckpt_every` |
| Run layout | `runs/<run>/{config.toml, latest.json, ingested.json, ckpt/ckpt_<step:07d>.pt, games/<worker>_<uuid>.npz, arena/results.json}` (as Hex) |
| Presets | `classic` (6×7, off), `tilt` (7×7, default interval, cw) |
| Shipped models | `web/models/<preset>_<level>.onnx`, `web/models/manifest.json` = `{ort_version, presets: {"tilt": {rules, levels: [{level, name, file, sims, temperature, eval}]}}}` |
| Web files | `web/index.html`, `tilt.js`, `mcts.js`, `worker.js`, `ui.js`, `anim.js`, `style.css` |
| Tests | `tests/test_game.py`, `test_settle.py`, `test_solver.py`, `test_mcts.py`, `test_export.py`, `web/test/*.test.js`, `tests/fixtures/{games,settle,encode,search}.json` |

## 5. Phases
1. **Rules and ground truth:** `game.py` with tilt/settle, tiny-board tilt solver, Pons solver wrapper, JS rules port, all four fixtures. No dependency on Hex, can start now.
2. **Interval experiment:** network-free MCTS (random rollouts) plays itself at intervals {2, 3, 4, 6, 8} on 7×7. Measure P1 win rate, draw rate, game length, and how often a tilt decides the game; also pit a tilt-aware searcher against one that ignores tilts. Pick the default interval (Q5).
3. **Loop on one machine:** copy Hex's loop (once its phase 2 is proven), adapt to `TiltState`. Prove learning on the tiny tilt board vs the solver, then run small plain C4.
4. **Plain C4 gate, then tilt on the farm:** train 6×7 tilt-off and score it on Pons' held-out positions (Q10). Only after it passes, train the `tilt` preset; arena vs the fixed baseline; pick levels.
5. **Export, web page, ship:** ONNX + parity, browser MCTS, rotate/tumble animation, countdown + ghost preview, win estimate, presets and levels; mobile check; deploy to the AI Playground.

## 6. Risks (and how to find out early)
- **Pipeline mismatch (highest):** orchestrator expects ftest. *Check before phase 1* by running one trivial pytest through it (same as Hex).
- **Dependency on Hex, which has no code yet:** if Hex stalls, Tilt stalls at phase 3. *Mitigation:* phases 1–2 are independent. If Hex's loop isn't proven by the time Tilt reaches phase 3, Tilt writes the loop itself against the same interface and Hex copies it instead.
- **The game may be degenerate:** tilts could make it trivially first-player-won, mostly drawn, or random-feeling. *Phase 2 finds out cheaply* before any GPU time. If no interval is interesting, revisit rules with the user (e.g. player-chosen direction).
- **Tilt-specific bugs hidden by the plain-C4 check:** settle order, the non-mover winning, double-four, value sign across the tilting ply. *Covered by* the §3a fixtures and the tiny-board tilt solver. A frontier model is worth using to review `settle`, terminal logic and MCTS backup.
- **Tiny tilt solver tractability in Python:** 4×4 should be easy; 5×4 or 5×5 may be slow. *Measured in phase 1*; 4×4 alone is enough as the learning check.
- **Pons solver licence/build:** *checked in phase 1.* It's only a test tool. Fallback: its published labelled position files alone, or our own alpha-beta on smaller plain boards (e.g. 5×6).
- **Self-play throughput:** Connect Four games are short (≤ 49 plies, 7 actions), so this is far easier than Hex 9×9. Low risk; measured in phase 3.
- **Animation correctness:** pieces moving to the wrong cells would mislead players. *Covered by* driving animation only from `settle()` moves and the `settle.json` fixture.
- **Browser feasibility:** reuse Hex's phase 2 spike results; a 7×7, 7-action net is smaller than Hex's, so low risk.

## 7. Open questions for the user (with recommendations)
- **Q1. Referee?** *Recommend:* pytest + `node --test`, same as Hex.
- **Q2. After Hex, or both together?** *Recommend:* together, staggered. Do Tilt phases 1–2 now (independent of Hex), copy Hex's loop once Hex's single-machine loop is proven. Shared library only after both ship.
- **Q3. Can the player choose the tilt direction?** *Recommend:* fixed clockwise in v1. The mirror augmentation gives a CCW toggle almost for free. Player-chosen direction doubles the action space on tilt plies and is a separate trained mode; revisit only if phase 2 shows fixed tilts are dull.
- **Q4. A tilt makes four for both players?** *Recommend:* draw. Easy to explain, symmetric, and creates a real tactic (a losing player can engineer a mutual four). A drop that wins ends the game before any tilt.
- **Q5. Default rotation interval?** *Recommend:* let the phase 2 experiment decide among 2–8 plies, choosing the one with the most balanced P1 win rate, low draw rate, and tilts that decide games often. My prior is 4 plies (two moves each). "Turn" means ply throughout.
- **Q6. Board size and which settings ship?** *Recommend:* two presets, `classic` (6×7, no tilt) and `tilt` (7×7, default interval, CW, plus CCW toggle). Square board so the shape doesn't change on tilts. No free-form settings on the site.
- **Q7. Next-tilt preview?** *Recommend:* always show a "tilt in k moves" countdown. A ghost overlay of the post-tilt board, shown on hover over a column, as a toggle that's off by default on higher difficulties.
- **Q8. Hosting and budgets?** *Recommend:* same as Hex: models under ~2 MB committed in `web/models/`, page copied to a subpath of the AI Playground, cold load < 5 s on a phone, AI move < 2 s. Please confirm how the site is deployed.
- **Q9. Difficulty levels?** *Recommend:* up to 4 per preset, kept only if adjacent levels show a clear strength gap in the arena (Hex §6a).
- **Q10. Training budgets and release bars?** *Recommend:* plain C4 6×7: ≤ 2 days of farm time; passes if the top level picks a solver-optimal move on ≥ 90% of a held-out Pons position set. Tilt 7×7: ≤ 3 days; ships when the top level wins ≥ 90% vs the fixed baseline over paired openings, plus a small informal playtest (3–5 people, ~3 games each).
