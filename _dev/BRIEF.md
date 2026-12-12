# BRIEF for M12
Written by the orchestrator from SPEC.md for this milestone: the shared rules, then M12's own section. The full SPEC (every milestone) is _dev/SPEC.md; you shouldn't need it.


The plan. Follows `_dev/OUTLINE.md` (approved, with the user's answers from `_dev/OUTLINE-NOTES.md` folded in). `_dev/DECISIONS.md` overrides this file.

> **Not a Factorio mod.** This is a Python/PyTorch training project plus a static JS web page. `ftest.py` and `api.py` don't apply. The referee is `scripts/referee.sh M<n>` (pytest + `node --test`), built in M0. Wherever WORKFLOW.md says "ftest", read "referee".
>
> **Sister project.** torch_hex_alphazero ("Hex", `/home/keith/ai-projects/projects/torch_hex_alphazero/`, plan in its `_dev/SPEC.md`) has the same architecture. Milestones marked **(port of Hex Mx)** copy Hex's finished code; see §2.8.

## 1. Goal

Tilt Four is a new game: Connect Four where, every N plies, the board turns 90° clockwise (or counter-clockwise, chosen per game) and every piece falls in the new direction of gravity. An AlphaZero-style agent learns it from scratch by self-play on the home mini PC farm (CPU self-play workers, one GPU trainer), and visitors meet it in the AI Playground on keithbsmith.com. When the page opens, the AI plays itself on the tilting 7×7 board, with the board visibly rotating and pieces tumbling, a countdown to the next tilt and the AI's outlook. A **Play Against AI** button starts a game against the easiest level; each win offers the next level, and pickers let visitors change level, tilt interval (from a small trained set), direction, or switch to classic 6×7 Connect Four. Every change of setting starts a new game. Everything runs in the browser (onnxruntime-web, WASM), with no server. Training is trusted because the same pipeline is first proven on plain Connect Four against a perfect solver.

**In scope**
- Tilt Four rules in pure Python (`tiltaz/game.py`), mirrored exactly in JS and checked by hand-written cases and shared fixtures.
- Ground truth: an exact solver for tiny boards (≤ 20 cells, tilt on or off) and a frozen 6×7 position set labelled once by Pascal Pons' solver.
- A network-free interval experiment plus a human play check that picks the default interval and the offered set.
- PUCT MCTS, a small residual policy/value net, self-play, trainer, arena, farm (hub + SSH launcher), ONNX export: mostly ported from Hex.
- Two trained presets: `classic` (6×7, no tilt; its training run is the solver gate) and `tilt` (7×7, one net trained on the offered intervals), each with up to 4 difficulty levels.
- A browser spike before farm time, then the static exhibit page, deployed from the repo.

**Non-goals**
- Free-form board sizes or intervals; changing direction or interval mid-game; player-chosen, 180° or random tilts; tilt on non-square boards.
- Solving Tilt Four, or matching a perfect solver in plain Connect Four.
- Any server, accounts, leaderboards, multiplayer, storing visitors' games, training in the browser.
- A shared Hex/Tilt library (may come later; keep names parallel to Hex so it's easy). Native/C++ speedups unless measurements demand them.

## 2. Fixed names

Everything below is fixed. Don't rename it, and don't add parallel versions of it. If a milestone needs a name that isn't here, it uses the closest pattern here and lists the new name in STATUS.md.

### 2.1 Environment and referee
- Python ≥ 3.11 (`tomllib`), with packages in `requirements.txt`: `torch`, `numpy`, `onnx`, `onnxruntime`, `pytest`. **Setup (the only documented one):** `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install -e .`. Nothing may rely on the cwd or on `sys.path` hacks (the pytest `pythonpath` setting below is the only exception, so a plain `python -m pytest` from the repo root works without the editable install).
- Node ≥ 20 (22 is installed), no npm dependencies for tests. `web/package.json` = `{"private": true, "type": "module"}`.
- `pyproject.toml`: `[build-system]` setuptools, `[project] name = "tiltaz"`, `[tool.setuptools] packages = ["tiltaz"]`, and `[tool.pytest.ini_options]` with `markers = ["slow: long-running, excluded by default"]`, `testpaths = ["tests"]`, `pythonpath = ["."]`, `addopts = "-m 'not slow'"`.
- **Interpreter rule:** the referee uses `.venv/bin/python` if it exists, else `python3`, for pytest. Anything a test starts as a Python subprocess uses `sys.executable` (never a bare `python`).
- **Referee:** `scripts/referee.sh M<n>` runs `<interpreter> -m pytest -q tests/`, then `node --test web/test/*.test.js` (if any match). It prints `RESULT: PASS` or `RESULT: FAIL (<pytest|node|missing test>)` as its **last line**, and exits 0 or 1. Given `M<n>`, it also fails with `missing test` unless `tests/milestones/test_M<n>.py` or `web/test/M<n>.test.js` exists, except for milestones tagged `tests: none` (the script keeps that list in a `NO_TEST_MILESTONES` variable: `M10 M16 M18b M21 M22 M23 M28b M30`). It finds the repo root from its own location (`dirname "$0"/..`), so a copy of the script inside a fake repo tree tests that tree.
- **Orchestrator test command** (`_dev/PROJECT.toml`): `{py} -m pytest -q && node --test "web/test/*.test.js"`. So `web/test/` must always hold at least one test file (M0's `smoke.test.js`).
- **Milestone tests:** `tests/milestones/test_M<n>.py` (Python) and `web/test/M<n>.test.js` (JS), written by the test-writer. They are read-only for implementers. Ordinary unit tests go in `tests/test_<module>.py` and `web/test/<module>.test.js`.
- Git-ignored (added to the existing `.gitignore`, whose lines stay): `.venv/`, `runs/`, `farm.ini`, `__pycache__/`, `.tmp_*`. Everything in `web/` is committed (including dev models, so a preview deploy can serve them).

### 2.2 Python package `tiltaz/`
| File | Public names |
|---|---|
| `tiltaz/__init__.py` | `__version__ = "0.1.0"` |
| `tiltaz/config.py` | `DEFAULTS`, `RUN_NAME_RE = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"`, `WORKER_RE = r"^[A-Za-z0-9][A-Za-z0-9-]{0,31}$"` (the only worker-name rule: CLI `--worker`, shard file names and the hub all check it; no `_`, so `shard_id` splits at its single `_`), `validate_config(d) -> dict`, `load_config(path) -> dict`, `save_config(cfg, path)` |
| `tiltaz/runio.py` | `atomic_write_bytes(path, data)`, `atomic_write_json(path, obj)`, `publish_no_replace(path, data) -> "created" \| "same" \| "conflict"`, `read_json(path, default=None)`, `sha256_file(path) -> str`, `ckpt_name(step) -> str`, `RunPaths` (dataclass), `run_paths(run_dir) -> RunPaths`, `is_tmp(name) -> bool`, `validate_latest(obj, rows, cols) -> dict` (added in M12; §2.5) |
| `tiltaz/game.py` | `P1 = 1`, `P2 = -1`, `EMPTY = 0`, `MIN_SIZE = 4`, `MAX_SIZE = 9`, `MAX_INTERVAL = 8`, `N_PLANES = 4`, `check_rules(rows, cols, tilt_every)`, `drop(board, c, player) -> (board, row)`, `rotate_cw(board)`, `settle(board) -> (board, moves)`, `tilt(board) -> (board, moves)`, `fours(board) -> set`, `mirror_board(board)`, `mirror_action(cols, a)`, `mirror_moves(cols, moves)`, `encode_arrays(rel, until, interval) -> np.ndarray`, `augment_mirror(planes, pi, mask)`, `TiltState` |
| `tiltaz/solver.py` | `MAX_CELLS = 20`, `solve(state) -> int`, `move_values(state) -> list`, `best_actions(state) -> list[int]`, `clear_cache()` |
| `tiltaz/c4solver.py` | `INVALID = -1000`, `PonsSolver(binary)` with `analyze_many(move_lists) -> list[list[int \| None]]` |
| `tiltaz/mcts.py` | `MCTS`, `SearchResult`, `select_action(visits, temperature, rng) -> int`, `NetEvaluator`, `StubEvaluator`, `UniformEvaluator` |
| `tiltaz/model.py` | `TiltNet`, `make_net(cfg) -> TiltNet`, `save_checkpoint(path, net, optimizer, step, cfg, *, ledger=None)`, `load_net(path, device="cpu") -> (TiltNet, dict)` |
| `tiltaz/selfplay.py` | `play_game(evaluator, rules, cfg, rng) -> (samples, record)`, `write_shard(out_dir, worker, samples_list, meta) -> (shard_id, path)`, `read_shard(path) -> (arrays, meta)` (raw stored arrays, no conversion), `validate_shard(arrays, meta, cfg)` (raises `ValueError`), `new_shard_id(worker) -> str`, `worker_main(...)`, CLI `python -m tiltaz.selfplay` |
| `tiltaz/train.py` | `ReplayBuffer`, `Trainer`, `policy_value_loss(...)`, CLI `python -m tiltaz.train` |
| `tiltaz/farm.py` | `ChecksumError`, `HubError` (retriable), `HubRejected` (permanent), `ShardConflict`, `HubForbidden` (403, always fatal), `LocalTransport`, `HubClient`, `serve_hub(run_dir, host, port, token)`, CLI `python -m tiltaz.farm hub ...` |
| `tiltaz/arena.py` | `rollout_value(state, rng) -> float`, `RolloutEvaluator`, `Player`, `make_openings(cols, count, seed, plies=2)`, `play_match_game(...)`, `run_match(...)`, `load_heldout(path)`, `score_choice(scores, action) -> (best, sign)`, `heldout_accuracy(evaluator, heldout, split, sims) -> dict`, `GATE_SIMS = 200`, `BASELINE_SIMS = 200`, `make_player(spec, run_dir, rules)`, `append_result(run_dir, result)`, CLI `python -m tiltaz.arena` |
| `tiltaz/export.py` | `export_onnx(net, rows, cols, out_path)`, `parity_check(net, onnx_path, rows, cols, intervals, count=50, seed=0) -> float`, `write_manifest(out_dir, presets, ort_version)`, `export_dev(rows, cols, tilt_every, seed, out_onnx, fixture_json, blocks=6, channels=64)`, CLI `python -m tiltaz.export` |
| `tiltaz/experiment.py` | `sweep(...)`, `aware_vs_blind(...)`, `play_cli(...)`, CLI `python -m tiltaz.experiment` |

Scripts: `scripts/referee.sh`, `scripts/make_fixtures.py`, `scripts/make_heldout.py`, `scripts/make_c4_heldout.py`, `scripts/eval_heldout.py`, `scripts/run_local.py`, `scripts/bench_selfplay.py`, `scripts/farmctl.py`, `scripts/pick_levels.py`. Each Python script keeps its logic in importable functions and has `if __name__ == "__main__": main()`. Farm config: `farm.example.ini` (committed) and `farm.ini` (ignored).

### 2.3 Rules contract (Python is the reference; JS matches it exactly)
- **Board:** `board[r][c]`, `r` = row from the top of the screen, `c` = column from the left. Python `np.int8` shape `(rows, cols)`; JS `Int8Array(rows*cols)` row-major (`board[r*cols + c]`). **Fixture boundary:** JSON fixtures store every board as a flat row-major list of length `rows*cols`; Python tests convert with `np.array(flat, dtype=np.int8).reshape(rows, cols)` and write with `board.flatten().tolist()`; JS uses `Int8Array.from(flat)`. Python functions take only 2-D boards (`from_board` raises `ValueError` for any other shape); JS functions take only flat boards plus `rows, cols`. `P1 = 1` moves first, `P2 = -1`, `EMPTY = 0`. Gravity always points down (higher `r`). An action is a column `0..cols-1`; policy and mask vectors have length `cols`.
- **Rules (`check_rules`, raises `ValueError`):** `rows`, `cols` ints (not bool) in `[MIN_SIZE, MAX_SIZE]` = `[4, 9]`; `tilt_every` an int that is `0` (off) or in `[2, MAX_INTERVAL]` = `[2, 8]`; `tilt_every > 0` requires `rows == cols`.
- **Drop:** the piece lands in the lowest empty cell of the column. Illegal if the column is full (`board[0][c] != 0`) or out of range.
- **Rotate:** `rotate_cw(board) = np.rot90(board, k=-1)`, i.e. `new[r][c] = old[n-1-c][r]` (the bottom row becomes the left column, read top to bottom).
- **Settle:** each column is compacted downward, keeping the pieces' top-to-bottom order. `settle` returns `(new_board, moves)` where `moves` lists `(from_r, from_c, to_r, to_c)` **only for pieces whose row changes**, ordered by column ascending, then by `from_r` descending (lowest piece first). `from` is in the grid passed to `settle` (for a tilt: the rotated, pre-settle grid); `to` is in the settled grid. `settle` works on any board, including floating pieces. `tilt(board) = settle(rotate_cw(board))`.
- **Four:** 4 or more same-colour pieces in a line horizontally, vertically or diagonally. `fours(board)` returns the set of players (`{}`, `{P1}`, `{P2}` or `{P1, P2}`) that have one.
- **One ply (`TiltState.play(c)`), in this order:** (1) drop the mover's piece in column `c`; `ply += 1`; append `c` to `moves`. (2) If the mover has a four: `outcome = mover`; no tilt, even on a tilt ply. (3) Else if `tilt_every > 0` and `ply % tilt_every == 0`: `board, last_tilt = tilt(board)`, then `f = fours(board)`: both players → `outcome = 0` (draw); one player → `outcome =` that player (even if it isn't the mover). (4) If there's still no outcome and the board is full: `outcome = 0` (draw). (5) `to_move = -mover`, always (also after a tilt and after the game ends). `last_tilt` is the settle-move list (possibly empty) if this ply tilted, else `None`.
- **Derived state:** `ply` = number of pieces on the board = `len(moves)` when built from the empty board. `to_move = P1` iff `ply` is even. `plies_until_tilt() = tilt_every - (ply % tilt_every)` if tilt is on (so 1 means "the next move triggers a tilt"), else 0.
- **Values:** `terminal_value()` is `None` while the game is on, else from the perspective of the new side to move: `0.0` for a draw, `+1.0` if `outcome == to_move` (the previous player's tilt gave them four), `-1.0` if the player who just moved won. The net's `value` is from the side to move's perspective, in [-1, 1]. MCTS backup negates at every ply, including tilting plies.
- **Encode:** `float32 [4, rows, cols]`: plane 0 = `board == to_move`, plane 1 = `board == -to_move`, plane 2 = all `plies_until_tilt()/8`, plane 3 = all `tilt_every/8` (planes 2–3 all 0 when tilt is off). `encode_arrays(rel, until, interval)` builds the same from `rel` (`int8 [T,R,C]` = `board * to_move`), `until` (`int8 [T]`) and `interval` (`int8 [T]`), returning `float32 [T,4,R,C]`.
- **Legal mask:** `uint8 [cols]`, 1 where `board[0][c] == 0`; all zeros when terminal.
- **Cache key:** `TiltState.key() = (rows, cols, tilt_every, board.tobytes())`. Exact, because ply, side to move and tilt phase all follow from the board.
- **Direction (CW/CCW):** the rules only know CW. A CCW game is the same internal (CW) game **shown mirrored**: displayed board = `mirror_board(board)` (`board[:, ::-1]`), a click on displayed column `d` plays internal column `mirror_action(cols, d) = cols-1-d`, and the tilt animates as a CCW turn with settle moves `mirror_moves(cols, moves)` (each `(fr, C-1-fc, tr, C-1-tc)`, re-sorted into the settle order above). This is exact: mirror ∘ rotate_cw ∘ mirror = rotate_ccw, and settling commutes with mirroring. Only the UI and tests use mirroring; MCTS, the net, shards and the worker always see the internal CW game.
- **Mirror augmentation:** `augment_mirror(planes, pi, mask)` flips one sample left-right (`planes[..., ::-1]`, `pi[::-1]`, `mask[::-1]`, new arrays). It is used **only** for tilt-off samples (for tilt-on samples it would turn a CW game into a CCW one).

**Reference cases** (hand-checked; used verbatim by M1's tests, M4a's fixtures and M6a's search checks). Boards are written top row first; `X` = P1, `O` = P2, `.` = empty. `TiltState.from_board` (M1) builds a state from a board.

- **R1 `tilt_cw_basic`** (`tilt` on a 4×4 board):
  ```
  before        rotated       settled
  . . . .       O . . .       O . . .
  . . . .       X . . .       X . . .
  . . X .       O X . .       O . . .
  O X O X       X . . .       X X . .
  ```
  settle moves: `[(2,1,3,1)]`.
- **R2 `drop_win_on_tilt_ply`** (4×4, `tilt_every = 4`). Start (P2 to move, ply 7); P2 plays column 0 → ply 8 is a tilt ply, but P2 has a vertical four, so P2 wins and **no tilt happens**. Final board = start with `(0,0) = O`; `last_tilt is None`; `to_move = P1`; `terminal_value() = -1.0`.
  ```
  . . . .
  O . . .
  O X . .
  O X X X
  ```
- **R3 `tilt_wins_non_mover`** (5×5, `tilt_every = 4`). Start (P2 to move, ply 7); P2 plays column 4 (lands at row 3) → ply 8 tilts; only P1 has a four after settling → `outcome = P1`, `to_move = P1`, `terminal_value() = +1.0`.
  ```
  start         rotated (pre-settle)   settled
  . . . . .     X O O . .              . . . . .
  . . . . .     X . . . .              X . . . .
  O . . . .     . . . . .              X O . . .
  O . . O .     X O . . .              X O . . .
  X X . X X     X O . . .              X O O . .
  ```
  settle moves: `[(1,0,2,0), (0,0,1,0), (0,1,2,1), (0,2,4,2)]`.
- **R4 `tilt_double_four_draw`** (5×5, `tilt_every = 4`). Start (P2 to move, ply 7); P2 plays column 4 (row 3) → ply 8 tilts; both players have a four → `outcome = 0`, `terminal_value() = 0.0`.
  ```
  start         settled
  . . . . .     . . . . .
  . . . . .     X O . . .
  . . . . .     X O . . .
  O O . O .     X O . . .
  X X . X X     X O . . .
  ```
- **R5 `tilt_wins_mover`** (5×5, `tilt_every = 5`). Start (P2 to move, ply 9); P2 plays column 3 (row 3) → ply 10 tilts; only P2 (the mover) has a four → `outcome = P2`, `to_move = P1`, `terminal_value() = -1.0`. Several pieces move in the same column.
  ```
  start         rotated (pre-settle)   settled
  . . . . .     X O X . .              . . . . .
  . . . . .     X O X . .              X O . . .
  X X . . .     . . . . .              X O . . .
  O O . . O     X O . . .              X O X . .
  X X . X O     O O . . .              O O X . .
  ```
  settle moves: `[(1,0,2,0), (0,0,1,0), (1,1,2,1), (0,1,1,1), (1,2,4,2), (0,2,3,2)]`.
- **R6 `full_board_draw`** (4×4, `tilt_every = 0`). Start (P2 to move, ply 15); P2 plays column 3 → full board, no four → `outcome = 0`.
  ```
  X O X .
  X O X O
  O X O X
  O X O X
  ```

### 2.4 Config keys (`configs/<run>.toml`; `DEFAULTS` in `tiltaz/config.py`)
| Key | Default | Meaning |
|---|---|---|
| `run` | file stem | run name (= `runs/<run>/`) |
| `rows` | 7 | board rows |
| `cols` | 7 | board columns |
| `tilt_intervals` | `[4]` | intervals trained on, one picked per self-play game; `[0]` = tilt off |
| `blocks` | 6 | residual blocks |
| `channels` | 64 | trunk channels |
| `sims_selfplay` | 200 | MCTS simulations per self-play move |
| `c_puct` | 1.5 | PUCT constant |
| `dirichlet_alpha` | 1.0 | root noise |
| `dirichlet_frac` | 0.25 | root noise weight |
| `leaf_batch` | 8 | leaves per evaluator call in self-play |
| `temp_moves` | 8 | plies sampled at temperature 1, then argmax |
| `games_per_shard` | 16 | games per shard file |
| `batch_size` | 256 | training batch |
| `lr` | 0.001 | Adam learning rate |
| `weight_decay` | 0.0001 | Adam weight decay |
| `window_games` | 10000 | replay window, in games |
| `min_buffer_games` | 100 | no training below this |
| `steps_per_game` | 2 | trainer never runs more than `steps_per_game × games ingested` steps |
| `ckpt_every` | 500 | steps between checkpoints |
| `seed` | 0 | trainer init seed |

**Validation (`validate_config(d)`, the only place these rules live; every failure is a `ValueError` naming the key):** unknown key; `run` a `str` matching `RUN_NAME_RE`; ints (`bool` is not an int): `4 <= rows <= 9`, `4 <= cols <= 9`, `blocks >= 1`, `channels >= 1`, `sims_selfplay >= 1`, `leaf_batch >= 1`, `temp_moves >= 0`, `games_per_shard >= 1`, `batch_size >= 1`, `window_games >= 1`, `min_buffer_games >= 1`, `steps_per_game >= 1`, `ckpt_every >= 1`, `seed >= 0`; `tilt_intervals` a non-empty list of ints (not bool), strictly ascending, either exactly `[0]` or every value in `[2, 8]`, and if it isn't `[0]` then `rows == cols` (this failure names `tilt_intervals`); finite floats (an int is accepted and stored as float): `c_puct > 0`, `dirichlet_alpha > 0`, `0 <= dirichlet_frac <= 1`, `lr > 0`, `weight_decay >= 0`; cross-field: `min_buffer_games <= window_games`. It fills missing keys from `DEFAULTS` (lists copied) except `run`, which has no default inside `validate_config`. `load_config(path)` = read TOML, set `run` to the file stem **only if absent**, then `validate_config`. `save_config` writes `key = value` lines (strings quoted, floats with `repr`, bools `true`/`false`, lists as `[3, 4, 5]`) atomically. **Run identity:** the trainer, local workers and hub refuse (exit non-zero / `ValueError`) a run dir whose basename differs from `config.toml`'s `run`.

Committed configs:
- `configs/c4_4x5.toml`: `rows 4, cols 5, tilt_intervals [0], blocks 2, channels 32, sims_selfplay 64, batch_size 128, window_games 2000, min_buffer_games 20, ckpt_every 200` (plain learning proof, M16).
- `configs/tilt_4x4.toml`: same as `c4_4x5` but `rows 4, cols 4, tilt_intervals [3]` (tiny tilt smoke test, M22; no other milestone may run it under `runs/tilt_4x4`).
- `configs/farm_4x4.toml`: identical to `tilt_4x4` except its name (the real-farm restart proof, M19d, so its checkpoints and ledger never mix with M22's).
- Later, by milestones: `configs/c4_4x5_t<k>.toml` (M16 tunings), `configs/levels_<preset>.toml` (M28b).
- `configs/c4_6x7.toml`: `rows 6, cols 7, tilt_intervals [0]`, other keys default (the classic preset and solver gate, M21).
- `configs/tilt_7x7.toml`: `rows 7, cols 7, tilt_intervals [4]`, other keys default. M10 replaces `tilt_intervals` with the chosen set (M23).

### 2.5 Run directory (storage layout)
Identical to Hex SPEC §2.5 (atomic writes, no-replace shard publication, commit protocol, resume, ingest order, remote worker layout), with these differences:
```
runs/<run>/
  config.toml
  token.txt                      hub token (farm only)
  latest.json                    {"step": int, "file": "ckpt_0001500.pt", "sha256": hex, "rows": R, "cols": C}   (THE commit point; exactly these 5 keys, no tilt_intervals)
  ingested.json                  read-only mirror of the committed ledger, for humans; never read on resume
  train_log.csv                  step,policy_loss,value_loss,games_ingested,unix_time
  STOP                           if present: trainer saves and exits; local workers exit
  run_local.lock                 {"pid": int} while scripts/run_local.py supervises this run
  logs/                          subprocess logs from run_local.py
  ckpt/ckpt_<step:07d>.pt        never overwritten once committed
  games/<shard_id>.npz           shard_id = <worker>_<uuid4 hex, 32 chars>
  workers/<worker>/outbox/       shards waiting to be pushed (local workers); outbox/rejected/ for permanent failures
  arena/results.json             list of match result dicts
  arena/heldout.json             list of heldout evaluation dicts (scripts/eval_heldout.py --append)
```
- **Atomic writes:** `runio.atomic_write_*` writes `.tmp_<basename>.<uuid4hex>` in the same directory, `fsync`s it, then `os.replace`s it. Every directory scan ignores names where `is_tmp(name)` is true. Callers use them through the module (`from tiltaz import runio; runio.atomic_write_bytes(...)`), so tests can patch `tiltaz.runio`.
- **No-replace publication:** `publish_no_replace(path, data)`: tmp file, then `os.link(tmp, path)`, then remove the tmp; if `path` exists, equal sha256 → `"same"`, else `"conflict"`; nothing is ever replaced.
- **Checkpoint `.pt`:** exactly the keys `{"model", "optimizer", "step", "config", "rows", "cols", "tilt_intervals", "ledger": {"shards": [ids in ingest order], "rejected": [ids], "games_ingested": int}}`. `tilt_intervals` lives only here (and in `config`), never in `latest.json`.
- **Shard `.npz`:** arrays `rel` (`int8 [T,R,C]`, `board * to_move`), `until` (`int8 [T]`, `plies_until_tilt()`), `interval` (`int8 [T]`, the game's `tilt_every`), `pi` (`float32 [T,C]`), `mask` (`uint8 [T,C]`), `z` (`float32 [T]`, +1 / 0 / -1 from that position's side to move), and `meta` (0-d str array holding JSON: `shard_id, run, worker, rows, cols, intervals (list, one per game), game_lengths (list, positions per game), ckpt_steps (list, one per game), n_games, n_positions, created`). Games are stored back to back in game order. `read_shard` returns the stored arrays **exactly as on disk** (same dtypes, no `planes`, `mask` still `uint8`) and the parsed `meta` dict; it raises `ValueError` only if the file isn't a readable npz with these names. **Order for every consumer (hub and trainer): `read_shard` → `validate_shard` on those raw arrays → only then any conversion** (the trainer's buffer builds planes with `encode_arrays` and casts `mask` to bool when sampling).
- **`validate_shard(arrays, meta, cfg)`** (the only shard check; the hub runs it on every upload and the trainer on every ingest; `ValueError` naming the first failed rule): `meta.run`, `rows`, `cols` equal the config's; `meta.worker` matches `WORKER_RE` and `meta.shard_id` is `<worker>_<32 hex>`; `n_games == len(intervals) == len(game_lengths) == len(ckpt_steps) >= 1`; every `game_lengths[g] >= 1` and `sum(game_lengths) == n_positions == T`; array shapes/dtypes as above; every `intervals[g]` is in `cfg["tilt_intervals"]`. Then, per game `g` and position `j` (0-based within the game, so `j` = that position's ply, since every game starts from the empty board): `interval == intervals[g]`; `until == interval - (j % interval)` if `interval > 0`, else 0; every `rel` value is in {-1, 0, 1}; the number of non-zero cells in `rel` equals `j`; every `mask` value is 0 or 1, and `mask[c] == 1` exactly where `rel[0][c] == 0` (the top row; positions in shards are never terminal); `mask` has at least one 1; every `pi` value is finite and ≥ 0, `pi` sums to 1 (±1e-4) and is 0 where `mask` is 0; `z` ∈ {-1, 0, 1}.
- **`validate_latest(obj, rows, cols) -> dict`** (`runio`, added in M12; the only `latest.json` check): `ValueError` unless `obj` is a dict with exactly the 5 keys above, `step` an int ≥ 0 (not bool), `file == ckpt_name(step)`, `sha256` 64 lowercase hex chars, and `rows`/`cols` equal the given ones; returns `obj`. Called by `LocalTransport.latest()` (M12), `HubClient.latest()` (M19a) and trainer resume (M13), on the parsed pointer, before any checkpoint is fetched. **Failure classes:** an invalid pointer (`ValueError` from `validate_latest`) is fatal everywhere (a worker exits non-zero, resume exits non-zero); a valid pointer whose fetched checkpoint has the wrong sha256 is `ChecksumError` (retriable for a worker, as Hex); a missing `latest.json` means "no checkpoint yet" (a worker waits, as Hex).
- **Remote worker layout:** as Hex, with `<home>` = `~/tiltaz-farm`.

### 2.6 Web (`web/`)
| File | Contents |
|---|---|
| `web/index.html` | page shell; loads `ui.js` as a module |
| `web/style.css` | styles; colours as CSS variables `--p1`, `--p2`, `--board`, `--hole`, `--ghost`, `--bar` |
| `web/tilt.js` | `P1, P2, EMPTY, MAX_INTERVAL, checkRules(rows, cols, tiltEvery), rotateCw(board, rows, cols), settle(board, rows, cols) -> {board, moves}, tilt(board, rows, cols) -> {board, moves}, fours(board, rows, cols) -> Set, mirrorBoard(board, rows, cols), mirrorAction(cols, a), mirrorMoves(cols, moves)`, class `TiltState` (`constructor(rows, cols, tiltEvery)`, `static fromMoves(rows, cols, tiltEvery, moves)`, `static fromBoard(rows, cols, tiltEvery, board)`, fields `rows, cols, tiltEvery, board, toMove, ply, moves, outcome (null \| 1 \| -1 \| 0), lastTilt (null \| [[fr,fc,tr,tc], ...])`, methods `legalActions(), play(c), isTerminal(), terminalValue(), pliesUntilTilt(), encode() -> Float32Array(4*rows*cols), legalMask() -> Uint8Array(cols), copy()`). Boards are `Int8Array(rows*cols)` row-major; moves are arrays `[fr, fc, tr, tc]` |
| `web/mcts.js` | class `MCTS` (`constructor(evaluate, {cPuct=1.5})`, `async search(state, sims, {onProgress, shouldStop, progressEvery=16, yieldEvery=16}) -> {visits: Float64Array, q, stopped}`), `selectAction(visits, temperature, rng)`, `stubEvaluate(state)`, `mulberry32(seed)` |
| `web/worker.js` | module Web Worker; `createWorkerHandler(deps)`; protocol below |
| `web/search_client.js` | class `SearchClient` (main-thread side of the protocol) |
| `web/anim.js` | `ROTATE_MS = 600`, `FALL_MS_PER_ROW = 70`, `planTilt(afterDrop, settleMoves, rows, cols, dir) -> {rotateDeg, rotated, falls}`, `applyFalls(rotated, falls, rows, cols) -> Int8Array`, `planMove(before, action, dir) -> plan` (M24b; the one animation payload, below) |
| `web/controller.js` | `createController(deps)`: the DOM-free exhibit logic (M25b, extended in M26, M27a, M27b), `makeClient(searchClient)`, the M26 helpers; `nextUiState(state, event)` (M27a); `deps = {client, manifest, setTimeout, clearTimeout, render, animate}` |
| `web/ui.js` | `init(root)` plus pure exported helpers (named per milestone); no DOM access at import time |
| `web/vendor/ort/` | `VERSION` (exact version string) and `<VERSION>/` holding the pinned onnxruntime-web files |
| `web/models/` | `manifest.json`; dev models `tilt_dev.onnx`, `classic_dev.onnx`; shipped models `<preset>_<level>_<sha8>.onnx` (`sha8` = first 8 hex chars of the file's sha256) |
| `web/spike/index.html`, `web/spike/spike.js`, `web/spike/fixture_<preset>.json` | the M18a throwaway spike page and its parity fixtures; removed in M29 together with the `infer` request, `web/test/spike.test.js` and the dev models |
| `web/test/` | node tests |

- **Presets:** `tilt` = 7×7 with the trained intervals; `classic` = 6×7, interval 0. The page starts on `tilt` at its `default_interval`, CW. Player labels: P1 **"Coral"**, P2 **"Teal"**.
- **Worker protocol.** Every request carries a client-assigned integer id, unique per `SearchClient` (one counter for loads and searches), and every reply echoes it.
  - Main → worker: `{type:"load", id, modelUrl, rows, cols}`, `{type:"search", id, gameId, ply, rows, cols, tiltEvery, moves, sims, temperature, seed}` (`moves` are internal CW columns from the empty board), `{type:"cancel", id}` (`id` = the search to cancel).
  - Worker → main: `{type:"loaded", id, rows, cols, ms}`, `{type:"progress", id, gameId, ply, visits, q, sims}`, `{type:"result", id, gameId, ply, action, visits, q, sims, ms, stopped}`, `{type:"error", id, message}` (`id` = the request that failed, or `null`).
  - `visits` is a plain array of length `cols` in internal column order. `q` is the root Q from the perspective of the side to move at the root.
  - **Worker and client rules:** exactly Hex SPEC §2.6 (newest load wins, `"superseded"`, a new search stops the running one, `"no model"`, `"size mismatch"` when `rows`/`cols` differ from the current session's, `yieldEvery` macrotask yields, session ownership with in-flight counting and deferred `release()`, `SearchClient` promise rules).
- **Manifest:** `{"ort_version": "<VERSION>", "presets": {"tilt": {"rows": 7, "cols": 7, "intervals": [..], "default_interval": k, "levels": [{"level", "name", "file", "sims", "temperature", "eval"}]}, "classic": {"rows": 6, "cols": 7, "intervals": [0], "default_interval": 0, "levels": [...]}}}`. Level ids, in order, are `beginner`, `casual`, `strong`, `max`, with names `Beginner`, `Casual`, `Strong`, `Max`. `eval` is the arena summary for that level (`{}` in dev manifests). A dev manifest may use the level id `dev` (M18a) or all four ids pointing at a dev model (M27a). **Level `eval`** (shipped manifests, written by M28): `{"openings": n, "seed": s, "vs_baseline": {"<interval>": a_score, ...}}` with one key per offered interval (as a string, e.g. `"4"`; classic has only `"0"`); `a_score` is the level's score vs `baseline` with draws counting half (Tilt has no `winrate`). `manifest.json` is always written last, after every model it names exists and passed parity.
- All URLs in web files are relative (the page must work under any subpath).

### 2.7 Docs written by milestones
`docs/SOLVER.md` (M5b), `docs/EXPERIMENT.md`, `docs/experiment_sweep.json`, `docs/experiment_blind.json` (M10), `docs/BENCH.md` (M15, M16), `docs/SPIKE.md` (M18b), `docs/FARM.md` (M19c, M19d), `docs/TRAINING.md` (M21–M23), `docs/tilt_offer.json` (M23), `docs/LEVELS.md`, `docs/levels_report_<preset>.json`, `configs/levels_<preset>.toml` (M28b), `docs/DEPLOY.md` (M29, M30).

Machine-readable last lines (later milestones parse them): `docs/EXPERIMENT.md` ends with `default_interval = <k>` and `intervals = [a, b, c]`; `docs/SPIKE.md` ends with `max_sims_tilt = <k>` and `max_sims_classic = <k>`. `docs/tilt_offer.json` (M23) is exactly `{"intervals": [..], "default_interval": k}`: the final offered tilt intervals (non-empty, ascending, a subset of M10's set, each one passed M23's bar or was kept by the user's recorded decision) and the default (one of them). M28b reads only this file for the `tilt` intervals and default.

### 2.8 Porting from Hex
- A milestone marked **(port of Hex Mx)** assumes Hex's milestone Mx is done (its referee passes). The implementer copies the matching Hex files at that commit (recording the Hex commit hash in STATUS.md), applies the renames below and the milestone's listed differences, and nothing else. The test-writer ports Hex's `tests/milestones/test_Mx.py` (or `web/test/Mx.test.js`) the same way and adds the milestone's extra checks.
- **Fallback:** if Hex Mx isn't done when the milestone starts, the milestone's stated fallback tags apply: a frontier model builds it from this spec plus the cited Hex SPEC section, and Hex later copies Tilt's version.
- **Renames:** `hexaz` → `tiltaz`; `HexState` → `TiltState`; `HexNet` → `TiltNet`; `X-Hex-Token` → `X-Tilt-Token`; hub default port `8766` → `8767` (both hubs can run on the GPU box); `~/hexaz-farm` → `~/tiltaz-farm`; `board_size` / `n` → `rows` + `cols` (both checked wherever `board_size` was); `swap_mix` → `tilt_intervals`; worker protocol `n` → `rows, cols` and `swapRule` → `tiltEvery`; policy length `n*n+1` → `cols` (no canonical maps: actions are columns); `augment_rot180` (always) → `augment_mirror` (tilt-off samples only); win/loss only → outcomes with draws (`z` ∈ {-1, 0, 1}; arena scores count a draw as 0.5); `hex<N>_<level>_<sha8>.onnx` → `<preset>_<level>_<sha8>.onnx`; manifest `sizes` → `presets` (§2.6).

## 3. Milestones

All milestones:
- M0: Project skeleton, config, storage helpers, referee · impl: claude · tests: junior (done)
- M1: Rules · impl: junior · tests: claude (done)
- M2: Encoding, legal mask and mirroring · impl: junior · tests: junior (later)
- M3: Exact solver for tiny boards · impl: junior · tests: junior (done)
- M4a: Rules fixtures (done)
- M4b: JS rules port · impl: junior · tests: junior (done)
- M5a: Pons wrapper and position sampler · impl: claude · tests: junior (done)
- M5b: Label the 6×7 held-out set with Pons · impl: keith · tests: junior (later)
- M6a: Python serial MCTS and the search fixture · impl: claude · tests: claude (done)
- M6b: Batched leaf evaluation with virtual loss · impl: claude · tests: claude (done)
- M7: JS MCTS · impl: junior · tests: junior (done)
- M8: Rollouts, openings and matches · impl: junior · tests: claude (done)
- M9: Interval experiment tool · impl: junior · tests: junior (done)
- M10: Interval experiment and play check · impl: keith · tests: none (later)
- M11: Network · impl: junior · tests: junior (done)
- M12: Self-play and shards (this one)
- M13: Trainer with exactly-once ingest and resume (later)
- M14: Held-out sets and accuracy · impl: junior · tests: junior (later)
- M14b: Generate the 4×5 held-out set · impl: keith · tests: junior (later)
- M15: Local launcher and benchmark script (later)
- M16: Plain Connect Four learning proof and throughput · impl: keith · tests: none (later)
- M17: ONNX export and parity (later)
- M18a: Browser spike build: vendored ORT, first Worker, spike page · impl: claude · tests: claude (later)
- M18b: Phone and laptop timing, real-browser parity · impl: keith · tests: none (later)
- M19a: Farm hub and HTTP client (later)
- M19b: Remote worker over the hub (later)
- M19c: Farm launcher (later)
- M19d: Farm interrupt/restart proof · impl: keith · tests: claude (later)
- M20: Arena players and CLI · impl: junior · tests: junior (later)
- M21: Plain Connect Four 6×7 gate = classic preset training · impl: keith · tests: none (later)
- M22: Tiny-board tilt learning smoke test · impl: keith · tests: none (later)
- M23: Tilt 7×7 farm training · impl: keith · tests: none (later)
- M24a: Board page (later)
- M24b: Rotate-and-tumble animation · impl: claude · tests: junior (later)
- M25a: Search worker and client (later)
- M25b: Controller and first AI opponent · impl: claude · tests: claude (later)
- M26: Outlook, column bars and ghost preview · impl: junior · tests: claude (later)
- M27a: Levels, presets, pickers and escalation · impl: claude · tests: claude (later)
- M27b: Self-play demo and Play Against AI · impl: claude · tests: claude (later)
- M28: Level qualification script · impl: claude · tests: claude (later)
- M28b: Pick and qualify the shipped levels · impl: keith · tests: none (later)
- M29: Ship-ready build · impl: junior · tests: junior (later)
- M30: Deploy and live verification · impl: keith · tests: none (later)

### M12: Self-play and shards (single box) · impl: claude · tests: claude
- Build: `tiltaz/selfplay.py` and the local part of `tiltaz/farm.py`, following Hex SPEC M8 with these differences:
  - `play_game(evaluator, rules, cfg, rng)` with `rules = (rows, cols, tilt_every)`: plays one game from the empty board with `MCTS(evaluator, cfg c_puct/dirichlet/leaf_batch)` and `add_noise=True`, `sims = cfg["sims_selfplay"]`. Before each move it records `rel = board * to_move`, `until = plies_until_tilt()`, `interval = tilt_every`, `mask = legal_mask()`, `pi = visits / sum(visits)`. Move choice: `select_action`, temperature 1 for plies `< cfg["temp_moves"]`, else 0. At the end `z` = +1 for positions whose side to move won, -1 lost, 0 for a draw. Returns `(samples, record)` with `samples = {"rel", "until", "interval", "pi", "mask", "z"}` and `record = {"moves", "outcome", "tilt_every"}`.
  - `new_shard_id`, `write_shard`, `read_shard`, `validate_shard` per §2.5 (`write_shard` fills `meta.intervals` and `meta.game_lengths` from the games and raises `ValueError` if the worker name fails `WORKER_RE`). The CLI rejects a `--worker` that fails `WORKER_RE` (exit 2).
  - `runio.validate_latest` per §2.5 (this milestone owns it).
  - In `farm.py`: the exception classes (§2.2) and `LocalTransport(run_dir)` as Hex M8 (`latest()`, `fetch_checkpoint(info)` with sha256 check, `push_shard` via `publish_no_replace`), except that `latest()` passes the parsed pointer through `validate_latest(obj, cfg rows, cfg cols)` and `fetch_checkpoint(info)` calls it again on `info` before reading any file; `worker_main` treats that `ValueError` as fatal (exits non-zero) per §2.5's failure classes.
  - `worker_main(transport, run, worker, cfg, device="cpu", max_shards=None, outbox=None, seed=None, stop_path=None, retry_wait=15)`: exactly Hex M8's loop and error rules, except that each game's `tilt_every = int(rng.choice(cfg["tilt_intervals"]))` and `rules = (cfg["rows"], cfg["cols"], tilt_every)`.
  - CLI (local form): `python -m tiltaz.selfplay runs/<run> --worker NAME [--shards K] [--device cpu] [--seed S]`, as Hex M8. M19b adds the remote form.
- Acceptance checks (`StubEvaluator` or a tiny untrained net, 4×4, small sims):
  - Shapes and dtypes per §2.5; each `pi` row sums to 1 and is 0 wherever `mask` is 0; consecutive `z` values are negatives of each other (or all 0 for a drawn game), **including across a tilt ply**; `until` and `interval` match the replayed states.
  - With `tilt_intervals = [2, 3]`, over 20 games both intervals occur, and `meta.intervals` lists each game's interval.
  - A recorded game replays legally, and its outcome matches the first position's `z` (P1 to move: `z = +1` iff P1 won, 0 iff draw).
  - `write_shard` → `read_shard` round-trips with identical arrays **and dtypes** (`mask` is `uint8`, no `planes` key); the file name matches `^[A-Za-z0-9-]+_[0-9a-f]{32}\.npz$`; a real self-play shard passes `validate_shard`.
  - `validate_shard` rejects each of these (built by editing a valid 2-game shard and re-saving it, then `read_shard` → `validate_shard`): one game's per-position `interval` rows changed to a value **not** in `tilt_intervals` while `meta.intervals` still looks valid; `interval` rows not matching `meta.intervals[g]`; `game_lengths` not summing to `T`; an `until` value off by one; a `rel` with the wrong piece count for its ply; a `rel` cell equal to 2 (piece count unchanged: replace a 1); a `mask` value 2; a `mask` 0 on a column whose top cell is empty (with `pi` 0 there); `pi` non-zero on a masked column; a row with legal weights `-0.25` and `1.25` (sum 1, masking fine); a worker name with `_`; `meta.rows` 5. **This list is the shared mutation list**: M13 (trainer ingest) and M19a (hub upload) each test the same mutations through their own path.
  - `validate_latest`: accepts a correct pointer; raises for an extra key, a missing key, `step` as a string or bool, `file` not equal to `ckpt_name(step)`, a 63-char or uppercase `sha256`, wrong `rows`/`cols`. Through `LocalTransport`: a `latest.json` with the right sha256 but an extra key, and one with a wrong shape (a list), each raise `ValueError` from `latest()` and from `fetch_checkpoint`; `worker_main` given such a pointer exits with an error instead of retrying; a valid pointer naming a file with a different sha256 raises `ChecksumError`.
  - The `push_shard`, `fetch_checkpoint` and `worker_main` checks of Hex M8 (duplicate/conflict, wrong sha256, `HubForbidden` keeps the shard in `outbox`, `HubRejected` moves it to `rejected/`, `max_shards=1`, outbox re-push on start, `stop_path`).
- Depends on: M6b, M11

## Test promises due by M12 (from _dev/PROMISES.md)
Checks earlier test reviews asked for. They're the TEST-WRITER's job: add them to this milestone's test file (they may test earlier milestones' code) and tick them `- [x]` in _dev/PROMISES.md. The implementer and the code reviewers ignore this list: it never blocks a code review.

- [ ] M12 (tests): check that `runio` fsyncs the complete temp file before `os.replace`/`os.link`, and that `save_config` writes through `runio.atomic_write_bytes` (from R4 / M0)
- [ ] M12 (tests): pin the M11 policy pooling order and content: feed a deterministic feature map with distinct row means/maxima into `TiltNet`'s pooling path (e.g. hook `policy_mix`'s input) and assert the four rows are `[mean_ch0, mean_ch1, max_ch0, max_ch1]` over rows, so a net that drops the max or swaps the order fails (from R60 / M11)
