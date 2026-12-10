# OUTLINE.md: torch_tilt_four

Big picture for IDEA.md (issue #1), written before milestones. Nothing here is final until the user signs off.

> **Note on project type:** the pipeline calls this a "Factorio mod", but like torch_hex_alphazero it is a Python/PyTorch training project plus a static JS page. Nothing goes into Factorio, so `ftest.py` and `api.py` don't apply. The referees should be **pytest** and **`node --test`** (Q1).
>
> **Note on Hex:** torch_hex_alphazero has an outline (incl. review items O1–O7) but no code yet. This outline deliberately mirrors its architecture, contract style and file layout so the training loop can be copied across (Q2).

## 1. Goal
Tilt Four is a new game: Connect Four where, every N plies, the board turns 90° and every piece falls in the new direction of gravity. An AlphaZero-style agent learns it from scratch on the home mini PC farm, and visitors play it on keithbsmith.com in the browser, fully client-side. The board visibly rotates and pieces tumble; the page shows the AI's score estimate and a countdown/preview of the next tilt. Difficulty levels are training snapshots. It's for curious site visitors, and its pitch is that nobody has instincts for this game, so the AI's play is genuinely new. Training credibility comes from first proving the same pipeline on plain Connect Four against a perfect solver, *before* any tilt training.

## 2. Scope
**In**
- Rules in pure Python (`tiltaz/game.py`): R×C board, drops, four-in-a-row, tilt every N plies (0 = off = plain Connect Four), settling, the simultaneous-four rule. Fully covered by pytest, including hand-written expected cases independent of the implementation.
- Rule settings (size, interval, direction) are configuration for training and for the rules code. What visitors can change is a fixed set of presets plus a direction toggle (Q11).
- Ground truth: an exact memoised solver for tiny boards *with tilt on* (4×4, maybe 5×4), and a frozen, solver-labelled plain Connect Four 6×7 position set (per-column scores), produced once with Pascal Pons' solver.
- A quick, network-free experiment to pick the default tilt interval, plus a short human check that tilts feel predictable (Q5).
- The AlphaZero loop (MCTS, ResNet, self-play, trainer, arena, farm handoff, ONNX export), copied from Hex and adapted.
- An early browser spike with a representative Tilt export, before farm training.
- A static web page: board UI with rotate-and-tumble animation, JS rules port, browser MCTS on onnxruntime-web in a Worker, AI score estimate, next-tilt countdown and optional preview, difficulty, preset and direction pickers.

**Non-goals (deliberately out)**
- Free-form settings on the site. Visitors pick from a few trained **presets** (Q6, Q11), not arbitrary size/interval combos the net never saw.
- Player-chosen tilt direction in v1 (Q3). Tilts of 180°, random tilts, or other variants.
- Tilt on non-square boards. `game.py` rejects `tilt_every > 0` with `rows != cols`, so the board shape never changes and no rectangular-tilt code path exists.
- Solving Tilt Four, or matching a perfect solver's strength in plain Connect Four (it's a correctness check, not the exhibit).
- Any server, multiplayer, accounts, storage of visitors' games, training in the browser.
- A shared Hex/Tilt library before both projects work (Q2). Native/C++ speedups unless measurements demand them.

## 3. Approach and architecture
Same pipeline as Hex: `farm selfplay ×N --shards--> GPU trainer --ckpt--> arena/export --> web/models/*.onnx + manifest.json --> static page`.

- **State in the screen frame (key simplification):** the board array is always stored as the viewer sees it, so gravity always points **down** and an action is always a column. A tilt is `np.rot90` of the array followed by `settle()`, which compacts each column downward, preserving order. Boards with tilt on are square, so the shape never changes. No canonical rotation is needed anywhere: the network, MCTS and UI all see "drop into a column".
- **One model = one rule set (v1):** each run and each shipped model is fixed to one `(rows, cols, tilt_every)`, always trained clockwise. Replay buffers never mix rule sets. Batching and export are per model, so there is no mixed-shape batching.
- **CCW by exact mirroring, not training:** a left-right mirror maps a clockwise game exactly onto a counter-clockwise one (same rules, same outcomes). So the canonical direction is CW. For a CCW game, MCTS/the net run on the mirrored board, and the chosen column is mirrored back (`c → C-1-c`). Strength is identical by construction, so no CCW training and no direction plane. The cost: no mirror augmentation for CW training (C4 self-play is cheap, so acceptable). The mirror mapping is unit-tested in both Python and JS.
- **Turn order within one ply:** (1) drop in a column; (2) if the mover has four, mover wins, no tilt (even on a scheduled tilt ply); (3) if `N > 0` and `ply % N == 0`, tilt and settle completely, *then* scan the whole board: one player has four → that player wins (even if it's not the mover); both → simultaneous-four rule (Q4, recommended draw); (4) board full → draw. Wins are only evaluated on fully settled boards, never mid-tumble.
- **`settle()` returns the moves** `[(from_r, from_c, to_r, to_c), ...]` as well as the new board. `from` coordinates are in the **rotated, pre-settle grid** (i.e. after `rot90`, before compaction); `to` is in the final grid. The web animation and tests use the same truth.
- **Network (`tiltaz/model.py`):** fully convolutional ResNet (start ~6 blocks × 64 ch). Policy head: conv → collapse rows → one logit per column. Value head: global pool → tanh, from the side to move. Input planes: own, opponent, plies-until-tilt as `k/N` constant plane (all zeros when tilt is off). The countdown plane matters: without it the net can't see that a tilt is coming, which is the whole game. Since interval is fixed per model, `k/N` aliasing across intervals (e.g. 2/4 vs 3/6) is harmless.
- **MCTS / self-play / trainer / arena / farm / export:** copied from Hex once Hex's single-machine loop is proven, using the same `Game` interface (`legal_actions`, `play`, `terminal_value`, `encode`, `decode_policy`), the same PUCT + batched leaves, the same farm handoff protocol (immutable checkpoints, temp-then-rename, `latest.json`, shard IDs, `ingested.json` ledger) and the same ONNX batch-1 export plus parity check. Fixes found in one project get ported to the other by hand.
- **Ground truth:**
  - *Plain C4 6×7:* Pascal Pons' `connect4` solver (C++, AGPL v3) at a pinned commit, built locally outside the repo, never vendored or shipped. It is run **once** (via `tiltaz/c4solver.py`) to produce `tests/fixtures/c4_heldout.json`: a frozen set of positions with the Pons score of **every legal column** (`Solver::analyze()`), committed to the repo. Training evaluation and tests read only that JSON, so the gate doesn't need the solver built.
  - *Tilt on:* `tiltaz/solver.py`, an exact negamax with a transposition table for tiny boards. This matters: the 6×7 check proves the loop works but never exercises tilt code. The tiny tilt board proves the net learns tilt timing. Because the solver shares `game.py`, it is a check on search/learning, not on the rules; the rules are checked by the hand-written cases in §3a.
- **Web (`web/`):** plain ES modules, vendored pinned onnxruntime-web (single-thread WASM), search in a Worker with `{gameId, ply}` stale-result dropping (Hex §3c). Animation: CSS-rotate the board element 90°, swap to the rotated pre-settle grid, then animate each piece along its `settle()` move, then hand off to the final board. Preview: a "tilt in k moves" badge, plus an optional ghost overlay showing where pieces would land, computed by the JS rules (no net).
- **Score estimate (not a literal win chance):** draws score 0, so `(1 + Q)/2` is expected score with draws counting half; a forced draw shows 50%. The page labels it "AI's outlook (draw = half)" with a tooltip. Perspective: the Worker returns root `Q` from the root's side to move; the UI shows `(1 + Q)/2` when the AI is to move and `(1 − Q)/2` when the human is to move. When the game is over, the display comes from the rules (100% / 50% / 0%), not the net.
- **Data lives:** `runs/` on the shared dir (git-ignored) for shards and checkpoints; `configs/*.toml` for runs; shipped models and manifest in `web/models/`; fixtures in `tests/fixtures/`.

### 3a. Shared Python/JS contract (Python is the reference)
- **Authoritative state:** `TiltState = (rules, board, to_move, ply)`, where `rules = (rows, cols, tilt_every)` and the board is in the CW-canonical screen frame. Since pieces are never removed, `ply` = number of non-empty cells, and `to_move` follows from `ply`; they are stored anyway and asserted consistent. Tilt phase = `ply % tilt_every`.
- **Cache / transposition key:** `(rules, board bytes)`; in practice one cache per rule set, keyed by board bytes (ply, side to move and tilt phase are all derived from the board, so this is exact). The tiny solver's table and any MCTS reuse use this key.
- `board[r][c]`, r from the top of the screen frame; action = column `c`, policy length = C.
- Tilt direction `cw`: new board = `rot90(board, k=-1)` then settle. `ccw` only exists at the UI/inference boundary via mirroring (§3).
- **Post-move and terminal conventions (defined together):** after `play()`, `to_move` is always the other player, whether or not a tilt happened and whether or not the game ended. `terminal_value()` is from the perspective of the new side to move: `−1` if the player who just moved won, `+1` if the new side to move won (it was made four by the previous player's tilt), `0` for draws. MCTS backup negates every ply, including the ply that triggered a tilt; a terminal leaf's value is used as is.
- **Hand-written, independently expected cases** (literal boards in `tests/test_game.py`, `tests/test_settle.py`, not generated by the code under test): a CW tilt and its CCW mirror; a drop win on a scheduled tilt ply (no tilt happens); a tilt that makes four for the non-mover only (terminal value `+1` for the new side to move); a tilt that makes four for the mover only; a simultaneous four; a full-board draw; terminal backup signs in MCTS for each.
- Fixtures written by Python and replayed by `node --test`: `games.json` (move lists with expected board after each ply, tilts, tilt wins for the non-mover, double-four draws, full-board draws), `settle.json` (boards → settled board and piece moves, incl. one case with several pieces moving in the same column), `encode.json` (input planes, legal masks, and CCW-mirrored cases), `search.json` (MCTS with a stub evaluator, incl. terminal leaves right after a tilt). The hand-written cases above are also included in the fixtures so JS checks them too.

## 4. Fixed names
| Thing | Name |
|---|---|
| Python package | `tiltaz/` (`game.py`, `solver.py`, `c4solver.py` (one-off wrapper), `mcts.py`, `model.py`, `selfplay.py`, `train.py`, `arena.py`, `export.py`, `farm.py`, `experiment.py`) |
| Core classes | `TiltState`, `TiltNet`, `MCTS`, `ReplayBuffer` |
| Players / cells | `P1 = 1` moves first, `P2 = -1`, empty `0`; board `int8 [R, C]` |
| Rule settings | `rows`, `cols`, `tilt_every` (plies, 0 = off); training is always CW; `tilt_dir` (`cw`/`ccw`) is a play-time setting only; simultaneous-four rule fixed in code (Q4) |
| Net input | `float32 [B, 3, R, C]`: own, opponent, plies_until_tilt/N (0 if off) |
| ONNX I/O | input `board`; outputs `policy_logits [B, C]`, `value [B, 1]` |
| Config | `configs/<run>.toml`: the rule settings + `blocks`, `channels`, `sims_selfplay`, `batch_size`, `lr`, `window_games`, `ckpt_every` |
| Run layout | `runs/<run>/{config.toml, latest.json, ingested.json, ckpt/ckpt_<step:07d>.pt, games/<worker>_<uuid>.npz, arena/results.json}` (as Hex) |
| Presets | `classic` (6×7, off), `tilt` (7×7, default interval); direction toggle CW/CCW on `tilt` |
| Shipped models | `web/models/<preset>_<level>.onnx`, `web/models/manifest.json` = `{ort_version, presets: {"tilt": {rules, levels: [{level, name, file, sims, temperature, eval}]}}}` |
| Web files | `web/index.html`, `tilt.js`, `mcts.js`, `worker.js`, `ui.js`, `anim.js`, `style.css` |
| Tests | `tests/test_game.py`, `test_settle.py`, `test_solver.py`, `test_mcts.py`, `test_export.py`, `web/test/*.test.js`, `tests/fixtures/{games,settle,encode,search,c4_heldout}.json` |

## 5. Phases
1. **Rules and ground truth:** `game.py` with tilt/settle and the §3a conventions, hand-written cases, tiny-board tilt solver, JS rules port with mirroring, all fixtures. Pin and build Pons' solver locally, confirm its column indexing (0 = leftmost) and score convention (positive = side to move wins, larger = sooner; illegal columns omitted), and freeze `c4_heldout.json`. No dependency on Hex, can start now.
2. **Interval experiment:** network-free MCTS (random rollouts) at intervals {2, 3, 4, 5, 6, 8} on 7×7 (odd intervals included because even intervals make P2 trigger every tilt). Both seats, paired seeded openings, fixed rollout budget. Report P1/P2 win and draw rates, game length, outcomes by tilt-triggering player, and (as a diagnostic only) how often a tilt decides the game. Also pit a tilt-aware searcher against a **tilt-blind** one: at each root it is given the real current state, but its search simulates with `tilt_every = 0`; same rollout budget as the tilt-aware side. Then a short human check: the user plays a few games at the top 1–2 intervals via a text CLI (`experiment.py play`) to judge whether tilts feel predictable and tactically useful. Pick the default interval (Q5).
3. **Loop on one machine, plain C4 first:** copy Hex's loop (once its phase 2 is proven), adapt to `TiltState`. Prove learning on small plain C4 (e.g. 4×5) against our solver, then end with the browser spike: export a representative 7×7 net (an early or untrained checkpoint of the intended size), run it in the Worker with the pinned JS/WASM assets from the intended hosting subpath, and measure cold load (runtime + model) and per-move latency on a phone at each proposed search budget. Adjust net size or budgets before farm time if needed.
4. **Plain C4 gate, then tilt on the farm:** train 6×7 tilt-off on the farm and score it on `c4_heldout.json` (Q10). Only after it passes: a tiny-board tilt learning smoke test against `solver.py` (cheap, single machine), then train the `tilt` preset; arena vs the fixed baseline at the search budgets visitors will get; pick levels.
5. **Export, web page, ship:** ONNX + parity, browser MCTS, rotate/tumble animation, countdown + optional ghost preview, score estimate, presets, direction toggle and levels; mobile check; deploy to the AI Playground.

## 6. Risks (and how to find out early)
- **Pipeline mismatch (highest):** orchestrator expects ftest. *Check before phase 1* by running one trivial pytest through it (same as Hex).
- **Dependency on Hex, which has no code yet:** if Hex stalls, Tilt stalls at phase 3. *Mitigation:* phases 1–2 are independent. If Hex's loop isn't proven by the time Tilt reaches phase 3, Tilt writes the loop itself against the same interface and Hex copies it instead.
- **The game may be degenerate:** tilts could make it trivially first-player-won, mostly drawn, or random-feeling. *Phase 2 finds out cheaply* before any GPU time, including the human check. If no interval is interesting, revisit rules with the user (e.g. player-chosen direction).
- **Tilt-specific bugs hidden by the plain-C4 check, or shared by rules and solver:** settle order, the non-mover winning, double-four, value sign across the tilting ply. *Covered by* the hand-written §3a cases (independent of the code), the fixtures, and the tiny-board tilt solver. A frontier model is worth using to review `settle`, terminal logic and MCTS backup.
- **Tiny tilt solver tractability in Python:** 4×4 should be easy; 5×4 or 5×5 may be slow. *Measured in phase 1*; 4×4 alone is enough as the learning check.
- **Pons solver build/licence:** AGPL v3, used only as a local one-off tool to label positions; not vendored, not shipped, so the site and repo aren't affected. If it won't build: label a frozen set with our own alpha-beta on a smaller plain board (e.g. 5×6) and **ask the user** to accept that as the gate instead of 6×7.
- **Gate passes from search alone:** *Covered by* a matched-search untrained baseline (§7 Q10).
- **Self-play throughput:** Connect Four games are short (≤ 49 plies, 7 actions), so this is far easier than Hex 9×9, even without mirror augmentation. Low risk; measured in phase 3.
- **Animation correctness:** pieces moving to the wrong cells would mislead players. *Covered by* driving animation only from `settle()` moves (frame defined in §3) and the `settle.json` fixture.
- **Browser feasibility:** not assumed from Hex. *Measured by the phase 3 spike* on a phone with the real Tilt net size, assets and hosting subpath, before farm time.

## 7. Open questions for the user (with recommendations)
- **Q1. Referee?** *Recommend:* pytest + `node --test`, same as Hex.
- **Q2. After Hex, or both together?** *Recommend:* together, staggered. Do Tilt phases 1–2 now (independent of Hex), copy Hex's loop once Hex's single-machine loop is proven. Shared library only after both ship.
- **Q3. Can the player choose the tilt direction?** *Recommend:* fixed per game in v1, with a CW/CCW toggle before the game starts. CCW is served exactly by mirroring the CW model (§3), so it costs no training and has identical strength. Player-chosen direction *during* play doubles the action space on tilt plies and is a separate trained mode; revisit only if phase 2 shows fixed tilts are dull.
- **Q4. A tilt makes four for both players?** *Recommend:* draw. Easy to explain, symmetric, and creates a real tactic (a losing player can engineer a mutual four). A drop that wins ends the game before any tilt.
- **Q5. Default rotation interval?** *Recommend:* let the phase 2 experiment plus your short play check decide among 2–8 plies: balanced results across seats, low draw rate, tilt-aware clearly beating tilt-blind, and tilts that feel predictable. My prior is 4 plies (two moves each), but 3 or 5 (alternating which player triggers the tilt) may be fairer. "Turn" means ply throughout.
- **Q6. Board size?** *Recommend:* `classic` 6×7 (no tilt) and `tilt` 7×7 (square, so the shape never changes on tilts).
- **Q7. Next-tilt preview?** *Recommend:* always show a "tilt in k moves" countdown. A ghost overlay of the post-tilt board on hover over a column, as a visitor toggle, off by default.
- **Q8. Hosting and budgets?** *Recommend:* same as Hex: models under ~2 MB committed in `web/models/`, page copied to a subpath of the AI Playground, cold load (runtime + model) < 5 s on a phone, AI move < 2 s, all checked by the phase 3 spike. Please confirm how the site is deployed.
- **Q9. Difficulty levels?** *Recommend:* up to 4 per preset, kept only if adjacent levels show a clear strength gap in the arena at their shipped search budgets (Hex §6a).
- **Q10. Training budgets and release bars?** *Recommend:*
  - *Plain C4 6×7 gate:* ≤ 2 days of farm time. Evaluated on the frozen `c4_heldout.json` at a fixed evaluation search budget (set in the milestones, frozen before training). A position counts as correct if the chosen move has the best Pons score among legal moves (any move tied for best counts; in a lost position, any move with the best, i.e. longest-surviving, score counts). Passes at ≥ 90% correct **and** clearly above the same MCTS with an untrained net at the same budget. If the time cap expires before it passes, stop and come back to you rather than silently extending.
  - *Tilt 7×7:* ≤ 3 days; ships when the top level wins ≥ 90% vs the fixed baseline over paired openings at visitor search budgets, plus a small informal playtest (3–5 people, ~3 games each).
- **Q11. The idea lists interval, direction and board size as settings. Must visitors be able to change all three?** *Recommend:* no. Settings are training/rules configuration; visitors get the two presets above plus the CW/CCW toggle. Free-form size/interval would need a model per combination. If you want more variety, add one more trained preset (e.g. `tilt` at a second interval, or 6×6) after the first ships.
