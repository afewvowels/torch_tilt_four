# SPEC.md: torch_tilt_four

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

### M0: Project skeleton, config, storage helpers, referee · impl: claude · tests: junior
- Build:
  - `requirements.txt`, `pyproject.toml` (§2.1), `.gitignore` (keep its existing lines, add §2.1's), `tiltaz/__init__.py`, `web/package.json`, `web/test/smoke.test.js` (one `node:test` test asserting `true`), `tests/fixtures/.gitkeep`, `tests/milestones/.gitkeep`, `docs/.gitkeep`, and a `README.md` with exactly the §2.1 setup command and the referee command.
  - `tiltaz/config.py`: `DEFAULTS` exactly as §2.4 (without `run`), `RUN_NAME_RE`, `validate_config`, `load_config`, `save_config` exactly per §2.4.
  - The five committed configs of §2.4.
  - `tiltaz/runio.py`: everything in §2.2 with the §2.5 rules (same behaviour as Hex SPEC M0's `runio`). `RunPaths` fields: `root, config, token, latest, ingested, train_log, stop, run_local_lock, logs_dir, ckpt_dir, games_dir, workers_dir, arena_dir, arena_results, arena_heldout`. `run_paths()` doesn't create directories; `RunPaths.ensure()` creates `ckpt_dir`, `games_dir`, `workers_dir`, `arena_dir`, `logs_dir`.
  - `scripts/referee.sh` as §2.1 (bash, `set -u`, repo root from its own location whatever the cwd, interpreter rule from §2.1).
- Acceptance checks (the test never runs the referee on the real repo; it copies `scripts/referee.sh` into a temp tree with its own `tests/`, `tests/milestones/` and optional `web/test/`, and runs it there with `bash`):
  - Fake tree with a passing `tests/milestones/test_M0.py`: last line `RESULT: PASS`, exit 0. `M99` with no milestone test: `RESULT: FAIL (missing test)`, exit 1. `M18b` (in `NO_TEST_MILESTONES`) with no test file and passing tests: `RESULT: PASS`; `M18a` (not in it) with no test file: `RESULT: FAIL (missing test)`. A failing pytest test: `RESULT: FAIL (pytest)`, exit 1. A failing `web/test/x.test.js`: `RESULT: FAIL (node)`, exit 1. Running it from another cwd gives the same result.
  - `load_config` on all five committed configs gives the §2.4 values (and `run` = the stem); `validate_config({"run": "x"})` equals `DEFAULTS` plus `run`; without `run` it raises. Each of these raises `ValueError` naming the key: an unknown key, `sims_selfplay = 0`, `rows = 3`, `cols = 10`, `rows = true`, `lr = nan`, `dirichlet_frac = 1.5`, `tilt_intervals = []`, `[1]`, `[9]`, `[4, 3]`, `[3, 3]`, `[0, 4]`, `"4"`, `[true]`, `tilt_intervals = [4]` with `rows = 6, cols = 7` (names `tilt_intervals`), `min_buffer_games = 100` with `window_games = 50`, `run = "../x"`, `run = "a/b"`. `tilt_intervals = [0]` with `rows = 6, cols = 7` is valid.
  - `save_config` then `load_config` round-trips (including `tilt_intervals = [3, 4, 5]`). A renamed copy (`configs/tilt_4x4.toml` copied to `tmp/other.toml`) loads with `run == "other"`; after `save_config` to `tmp/runs/other/config.toml` and moving that file to `tmp/runs/third/config.toml`, `load_config` still gives `run == "other"`.
  - `atomic_write_json` then `read_json` round-trips; `read_json` of a missing file returns the default; no `.tmp_` file is left behind; `is_tmp(".tmp_x.json.ab12")` is true and `is_tmp("x.json")` false.
  - `publish_no_replace`: `"created"`, then same bytes `"same"`, other bytes `"conflict"` with the content unchanged; 8 threads publishing different bytes to one path give exactly one `"created"`, one file, no `.tmp_` leftovers.
  - `ckpt_name(1500) == "ckpt_0001500.pt"`; `sha256_file` matches `hashlib.sha256` of the bytes.
  - By hand (noted in STATUS.md): the §2.1 setup command, then `cd /tmp && <repo>/.venv/bin/python -c "import tiltaz"` works; the orchestrator command from §2.1 exits 0 in the repo.

### M1: Rules · impl: junior · tests: claude
- Build: `tiltaz/game.py`, rules only (encoding and mirroring come in M2):
  - Constants from §2.2. `check_rules` per §2.3.
  - `drop(board, c, player) -> (new_board, row)` (`ValueError` if the column is full or out of range), `rotate_cw`, `settle`, `tilt`, `fours`: pure functions on `np.int8` arrays that never modify their input, exactly per §2.3.
  - `class TiltState`: `__init__(self, rows=7, cols=7, tilt_every=0)` (calls `check_rules`); fields `rows`, `cols`, `tilt_every`, `board`, `to_move`, `ply`, `moves` (list of ints), `outcome` (`None`, `1`, `-1` or `0`), `last_tilt` (`None` or a list of 4-tuples).
  - `classmethod from_board(rows, cols, tilt_every, board)`: copies the board; `ValueError` unless values are in {-1, 0, 1}, no piece has an empty cell below it, `count(P1) - count(P2)` is 0 or 1, `fours(board)` is empty and the board isn't full. Sets `ply` = piece count, `to_move` from `ply`, `moves = []`, `outcome = None`, `last_tilt = None`.
  - `classmethod from_moves(rows, cols, tilt_every, moves)`; `legal_actions()` (ascending non-full columns, `[]` when terminal); `play(c) -> TiltState` (a **new** state, exactly the §2.3 ply order; `ValueError` on an illegal column or a finished game); `plies_until_tilt()`; `is_terminal()`; `terminal_value()`; `copy()`; `key()`; `without_tilt()` (a copy with `tilt_every = 0`, same board/ply/moves; `ValueError` if terminal); `to_text()` (one line per row, cells `.`, `X`, `O` separated by single spaces).
- Acceptance checks (the test-writer writes the boards as literals, independent of the code):
  - R1 is geometry only: `rotate_cw(before)` equals `rotated`, `settle(rotated)` and `tilt(before)` both give `(settled, [(2,1,3,1)])`. R2–R6 are state cases: `from_board(start)` has the stated `ply` and `to_move`; after `play(c)` the state has exactly the stated final board, `last_tilt` (settle moves or `None`), `outcome`, `to_move` and `terminal_value()`.
  - `from_board` with a flat list or a wrongly shaped array raises `ValueError`.
  - `settle` on hand-written boards with floating pieces (several gaps in one column, an empty column, a full column) keeps each column's top-to-bottom order and lists only moved pieces, in the §2.3 order. `rotate_cw` four times is the identity.
  - Tilt timing: with `tilt_every = 2` a tilt happens after every second ply (`last_tilt is not None` exactly on even plies while the game is on); with `tilt_every = 3` on plies 3, 6, 9...; `plies_until_tilt()` counts down `N, ..., 1` and resets after a tilt; it is 0 when tilt is off.
  - `play` doesn't mutate the original; `from_moves` equals playing the moves one by one; `ValueError` for a full column, a column out of range, a finished game, `tilt_every = 1`, `tilt_every = 9`, `tilt_every = 4` with 6×7, `rows = 3`, and each `from_board` violation listed above.
  - 300 seeded random games across rules (4,4,0), (4,4,2), (5,5,3), (6,7,0), (7,7,4), (7,7,5): every game ends; after every ply `ply == count of pieces`, `to_move` alternates, no piece floats; whenever a ply tilted, the board equals the test's own rotate-and-compact of the post-drop board; the final `outcome` agrees with the test's own four-detector applied per the §2.3 order.
- Depends on: M0

### M2: Encoding, legal mask and mirroring · impl: junior · tests: junior
- Build: add to `game.py`: `TiltState.encode()`, `TiltState.legal_mask()`, `encode_arrays`, `augment_mirror`, `mirror_board`, `mirror_action`, `mirror_moves`, all exactly per §2.3.
- Acceptance checks:
  - For P1 and for P2 to move, planes 0/1 equal `board == to_move` / `board == -to_move`. 7×7 with `tilt_every = 4`: at ply 0 plane 2 is all 0.5 and plane 3 all 0.5; at ply 3 plane 2 is all 0.125; right after the tilt at ply 4, plane 2 is all 0.5 again. Tilt off: planes 2 and 3 are all 0.
  - `legal_mask()` is 1 exactly on `legal_actions()` and all zeros for a finished game. `encode()` equals `encode_arrays(board * to_move, [plies_until_tilt()], [tilt_every])[0]`.
  - `augment_mirror` twice is the identity and returns new arrays.
  - **CW/CCW equivalence (independent):** the test implements its own CCW rules (drop; four check; on a tilt ply `np.rot90(board, k=1)` then its own compaction; double four = draw; full = draw). For 200 seeded random games each on (4,4,2), (4,4,3), (7,7,3), (7,7,4), (7,7,5), it plays random displayed columns `d` in the CCW game and `mirror_action(cols, d)` in a `TiltState`: after every ply `mirror_board(state.board)` equals the CCW board, outcomes are equal, and on tilt plies `mirror_moves(cols, state.last_tilt)` equals the test's own CCW settle moves (in the §2.3 order).
- Depends on: M1

### M3: Exact solver for tiny boards · impl: junior · tests: junior
- Build: `tiltaz/solver.py`. `solve(state) -> int` is the value for the side to move under perfect play: 1 win, 0 draw, -1 loss. A terminal state returns `int(terminal_value())`. Otherwise negamax over `legal_actions()`: child value = `int(child.terminal_value())` if the child is terminal, else `solve(child)`; the move's value for the mover is `-child value`; return the maximum, stopping early on a 1. Memoised in a module-level dict keyed by `state.key()` (non-terminal states only). `move_values(state)` returns a list of length `cols`: each legal column's value for the mover, `None` for full columns. `best_actions(state)` = the ascending columns with the maximum value. `ValueError` if `rows * cols > MAX_CELLS`. `clear_cache()` empties the dict.
- Acceptance checks:
  - R6's start: `move_values == [None, None, None, 0]`. R2's start: column 0 has value 1 and is in `best_actions`. A 4×4 position (tilt off) where the side to move must block an immediate vertical threat: every non-blocking column has value -1.
  - On 100 seeded random positions each for (4,4,0), (4,4,2), (4,4,3) with at least 9 pieces, `solve` and `move_values` agree with the test's own plain recursive minimax (no memo, using `TiltState.play` for transitions).
  - `ValueError` for 5×5. `clear_cache()` empties the cache, and results are the same after it.
  - Timing (recorded in STATUS.md): 10 random (4,5,0) positions with 6 pieces each solve in under 60 s per position. Separate `@pytest.mark.slow` tests solve the empty (4,4,0) and (4,4,3) boards and record the values in STATUS.md.
- Depends on: M1

### M4a: Rules fixtures (games, settle, encode) · impl: junior · tests: junior
- Build: `scripts/make_fixtures.py` with functions `make_games()`, `make_settle()`, `make_encode()` and a `main()` that writes `tests/fixtures/games.json`, `settle.json`, `encode.json` (sorted keys, indent 1, deterministic: `random.Random(1234)`). Run as `python scripts/make_fixtures.py`; M6a adds `search.json` to it. Commit the generated files. Boards are flat row-major lists.
  - `games.json`: list of `{"name", "rows", "cols", "tilt_every", "start_board" (flat, or null for the empty board), "start_ply", "start_to_move", "moves", "boards" (board after each ply), "outcomes" (after each ply, null while on), "tilted" (bool per ply), "last_tilts" (settle moves per ply, or null), "terminal_value" (final, or null)}`. Include R2–R6 by their names (start boards from §2.3), and 10 seeded random full games each for (4,4,2), (6,7,0), (7,7,3), (7,7,4), (7,7,5).
  - `settle.json`: list of `{"name", "kind": "tilt" | "settle", "rows", "cols", "board", "rotated" (tilt only), "settled", "moves"}`. Include R1, the tilts of R3, R4 and R5 (`board` = the post-drop board), `stack_settle` (a 6×7 `settle` case with three floating pieces in one column and a gap between them), and 10 seeded random tilts of mid-game 7×7 boards.
  - `encode.json`: a list where **every entry has a `kind`**, and tests dispatch on it (an unknown `kind` fails the test):
    - `kind: "encode"`: `{"name", "kind", "rows", "cols", "tilt_every", "moves", "to_move", "plies_until_tilt", "planes" (flat 4*R*C, `[plane][r][c]`), "legal_mask"}` covering 6×7 off, 7×7 with intervals 3, 4, 5 (P1 and P2 to move, `plies_until_tilt` 1 and N, right after a tilt), a full column, and a finished game. Check: `from_moves(rows, cols, tilt_every, moves)` gives those `to_move`, `plies_until_tilt`, planes and mask.
    - `kind: "mirror"`: `{"name", "kind", "rows", "cols", "tilt_every", "display_moves" (displayed CCW columns), "internal_moves" (`mirror_action` of each), "display_boards" (flat `mirror_board` of the internal board after each ply), "display_settle" (per ply: `mirror_moves` of `last_tilt`, or null)}` for 3 seeded games on (7,7,4). Check: playing `internal_moves` gives those display boards and display settle moves.
- Acceptance checks:
  - Running the script twice gives byte-identical files, which equal the committed ones.
  - Every `games.json` entry replays through `TiltState` (from `start_board` via `from_board`, else from empty) with the stored boards, outcomes, tilts and terminal value; every `settle.json` entry matches `rotate_cw`/`settle`/`tilt`; every `encode.json` entry passes the check for its `kind` (above). Entries with a `start_board` have `start_ply`/`start_to_move` equal to `from_board`'s.
  - The named cases (`tilt_cw_basic`, `drop_win_on_tilt_ply`, `tilt_wins_non_mover`, `tilt_double_four_draw`, `tilt_wins_mover`, `full_board_draw`, `stack_settle`) are present.
- Depends on: M2

### M4b: JS rules port · impl: junior · tests: junior
- Build: `web/tilt.js` exactly per §2.6, mirroring `game.py` (M1 + M2) in behaviour: same ply order, same settle-move order, same errors (throw `Error`). `encode()` returns a `Float32Array` laid out `[plane][r][c]`. No DOM or Node APIs.
- Acceptance checks (`web/test/M4b.test.js`, reading the fixtures from `tests/fixtures/` via `fs` and `import.meta.url`):
  - Every `games.json` game replays with identical boards, outcomes, `lastTilt` and terminal value after each ply. For entries with a `start_board` (R2–R6), `TiltState.fromBoard` first gives exactly `start_ply` and `start_to_move`, and the following `play` calls give the stored transitions.
  - Every `settle.json` case gives identical rotated/settled boards and moves; every `encode.json` entry is checked by its `kind` exactly as M4a states (planes and mask for `encode`; display boards and display settle moves for `mirror`).
  - `play` on a full column or a finished game throws; `play` doesn't mutate the original; `fromBoard` rejects a floating piece.
- Depends on: M4a

**Held-out file format** (all held-out files, M5b, M14 and M14b): `{"rows", "cols", "tilt_every", "source", "select": [{"moves", "scores"}], "gate": [{"moves", "scores"}]}`. `scores` has `cols` entries, `null` exactly on full columns. Positions are generated as one deterministic stream; kept position `i` (0-based, in stream order) goes to `select` if `i` is even, else to `gate`, so the two lists never share a board. `select` is used for every periodic evaluation and for choosing checkpoints; `gate` is evaluated **once**, on the checkpoint already chosen on `select`, and never used to tune anything.

### M5a: Pons wrapper and position sampler · impl: claude · tests: junior
- Build:
  - `tiltaz/c4solver.py`: `PonsSolver(binary, cwd=None)`; `analyze_many(move_lists)` runs **one** `[binary, "-a"]` subprocess (no opening book: `cwd` defaults to a fresh empty temp directory so no `7x6.book` is found), writes one line per position (columns as digits `1`–`7`, i.e. our column + 1) to stdin, closes stdin, and reads stdout. Each output line must be the echoed input digits followed by exactly 7 integers; `INVALID` (-1000) becomes `None`. `RuntimeError` (message naming the cause) if: the exit code is non-zero, the number of output lines differs from the input, a line's echoed sequence differs from its input line, or a line doesn't parse.
  - `scripts/make_c4_heldout.py --solver PATH --count 1000 --seed 11 --out tests/fixtures/c4_heldout.json [--batch 50]` with importable functions:
    - `heuristic_move(state, rng)`: the lowest immediately winning column; else the lowest column where the opponent would win immediately (a block); else a uniform random legal column.
    - `candidates(seed)`: an endless generator, `rng = random.Random(seed)`. Each candidate is a fresh 6×7 game (tilt off): target ply drawn uniformly from 8–30; each move is `heuristic_move` with probability 0.8, else uniform random; if the game ends before the target ply, that candidate is discarded and the next one starts (same `rng`, no reseed).
    - `collect(solve_fn, count, seed, batch=50) -> list`: takes candidates in order, drops any whose board (`board.tobytes()`) was already seen (before labelling), labels them `batch` at a time with `solve_fn(move_lists)`, drops positions whose legal scores are all equal, and stops at exactly `count` kept positions (in stream order). Same `solve_fn` answers → same output.
    - `main()` writes the held-out format above with `"source": "pons@<commit>"` (`--commit HASH` argument), atomically, sorted keys, indent 1.
- Acceptance checks (with a **fake binary**: a Python script written to `tmp` with a `#!<sys.executable>` shebang and made executable, whose behaviour each test chooses; the real binary is never needed):
  - A correct fake (echo + 7 scores, `-1000` for full columns) gives the right lists with `None` on full columns; one process is started per `analyze_many` call.
  - `RuntimeError` for: a fake that exits 1; one that prints one line too few; one that echoes a different sequence; one that prints 6 scores or a non-integer.
  - `candidates(5)` gives the same first 20 move lists twice; every candidate replays to a non-terminal 6×7 state with 8–30 pieces. `heuristic_move` takes a win-in-one over a block, and blocks when there's no win.
  - `collect` with a fake `solve_fn` (scores derived from the move list; all-equal for some) returns exactly `count` positions, none all-equal, no repeated board, deterministic; `select`/`gate` split as in the format above.
- Depends on: M1

### M5b: Label the 6×7 held-out set with Pons · impl: keith · tests: junior
- Build:
  1. Clone `https://github.com/PascalPons/connect4` **outside the repo** (e.g. `~/tools/connect4`), check out and record the current commit, build `c4solver` with `make`.
  2. Check the conventions on 3 hand-made positions: column indexing (digit 1 = our column 0), `-1000` exactly on full columns, sign (positive = side to move wins), an immediate win at ply `p` scoring `(43 - p) // 2`. If the output format differs from M5a's parser, stop and fix M5a's parser (and its fake binary) first.
  3. `.venv/bin/python scripts/make_c4_heldout.py --solver ~/tools/connect4/c4solver --commit <hash> --count 1000 --seed 11 --out tests/fixtures/c4_heldout.json` (no opening book). Commit the JSON.
  4. Write `docs/SOLVER.md`: repo URL, commit hash, build commands, "no opening book", licence note (AGPL v3: a local tool only, never vendored or shipped), the confirmed conventions, and the wall time of step 3.
  - **If the solver can't be built, GitHub isn't reachable, or step 3 takes more than 12 hours:** stop, mark M5b BLOCKED in STATUS.md, and ask the user. There's no ready fallback: our solver is capped at 20 cells, so a smaller-board gate (e.g. 5×6) would need its own new solver milestone, or the user can accept M16's 4×5 result as the only solver gate. (M16 doesn't depend on M5b, so that result can exist while M5b is blocked.) **If the user accepts the 4×5 gate:** add the exact line `M5b: waived (4x5 gate accepted)` to `_dev/DECISIONS.md`, mark M5b `DONE (waived)` in STATUS.md, and M21 runs its waived path.
- Acceptance checks (the test reads only the committed JSON; any test that calls the binary is skipped unless the env var `PONS_SOLVER` points to it; the whole test module is skipped if `_dev/DECISIONS.md` contains the line `M5b: waived (4x5 gate accepted)`):
  - `rows 6, cols 7, tilt_every 0`, a `source` of the form `pons@<40 hex chars>`; `select` and `gate` hold 500 positions each; every position replays through `TiltState.from_moves(6, 7, 0, moves)` to a non-terminal state; no board appears twice across both lists.
  - `scores` has length 7 with `null` exactly on full columns; legal scores are ints and not all equal.
  - For every position where the side to move has an immediately winning column (checked with `TiltState.play`), that column's score is `(43 - len(moves)) // 2` and is the maximum.
  - If `PONS_SOLVER` is set: `analyze_many` on 20 of the file's positions reproduces their scores.
  - `load_heldout` (M14) accepts the file, and `heldout_accuracy` with the perfect-from-scores stub (all prior on a max-score column, value 0) and `sims=1` gives `best == sign == 1.0` on both splits.
- Depends on: M5a, M14

### M6a: Python serial MCTS and the search fixture · impl: claude · tests: claude
- Build: `tiltaz/mcts.py`, **serial search only** (`leaf_batch=1`; any other value raises `NotImplementedError` until M6b), following Hex SPEC M5's serial rules exactly (root expansion not counted, Dirichlet noise at the root, edge `N`/`W`/`P` with `W` from the perspective of the player who made the move, selection `q + c_puct * p * sqrt(total + 1) / (1 + n)` scanning actions ascending and keeping the first strict maximum, terminal leaves valued by `terminal_value()` without an evaluator call, alternating-sign backup), with these differences:
  - Evaluator interface: `evaluate(states) -> (priors np.float64 [B, cols], masked and normalised; values np.float64 [B] from each state's side to move)`. No canonical maps: actions are columns.
  - `StubEvaluator` (mirrored in JS): weights `w[a] = 1 + ((a*7 + ply) % 5)` over legal columns, priors `w / sum(w)`; value `((sum((i+1)*(m+1) for i, m in enumerate(moves)) % 9) - 4) / 4`. `UniformEvaluator`: uniform priors, value 0. `NetEvaluator(net, device="cpu")`: stacks `encode()`, runs the net under `torch.no_grad()`, sets illegal logits to `-inf`, softmaxes.
  - `MCTS(evaluator, c_puct=1.5, dirichlet_alpha=1.0, dirichlet_frac=0.25, leaf_batch=1)`; `search(state, sims, add_noise=False, rng=None) -> SearchResult(visits, q, priors)` (visits float64 length `cols`, zeros on full columns; `q` = `sum(W)/sum(N)` over root children, root mover's perspective). A terminal root raises `ValueError`.
  - `select_action(visits, temperature, rng)`: temperature 0 → argmax (lowest index on ties); otherwise sample proportional to `visits ** (1/temperature)` with a numpy `Generator`.
  - Extend `scripts/make_fixtures.py` with `make_search()` writing `tests/fixtures/search.json`: list of `{"name", "rows", "cols", "tilt_every", "start_board" (or null), "moves", "sims", "c_puct", "visits", "q"}`, `StubEvaluator`, no noise, `leaf_batch=1`. Cover (4,4,3), (6,7,0), (7,7,4), the start positions of R2, R3, R4 and R5 (terminal leaves right after a tilt), and sims 1, 8, 64.
- Acceptance checks:
  - `search.json` regenerates byte-identical and replays exactly (visits equal, `q` within 1e-12).
  - **Exact terminal signs** (`sims=1`, an evaluator putting prior 1.0 on the named column): R2 start, column 0 (drop win) → `q == 1.0`; R3 start, column 4 (tilt hands the opponent four) → `q == -1.0`; R5 start, column 3 (tilt gives the mover four) → `q == 1.0`; R4 start, column 4 (double four) → `q == 0.0`.
  - **Value sign on literal positions:** the test file holds 10 literal 4×4 positions (5 with tilt 3, 5 with tilt off), each written as a board literal with its `expected_best` columns and at least one `losing` column (value -1) while the best value is ≥ 0. **Every position is a forced short line:** each `expected_best` column wins at once (by drop or by the tilt it triggers), or is the only column that stops the opponent's immediate win; and every column not in `expected_best` loses within 2 plies (the opponent's next move, or this ply's tilt). Each is hand-checked by the test-writer (the reason written in a comment, e.g. "column 2 blocks the vertical three; every other column loses next ply"), and the test also asserts `solver.best_actions` equals `expected_best` and each `losing` column has `move_values == -1` (the exact solver labels stay mandatory). With `UniformEvaluator` and 800 sims, the most-visited move is in `expected_best` for every position. The test-writer runs this before handing over; a position that fails only because the line is longer than 2 plies is replaced by a shorter one (never by changing the budget or the search).
  - On a tilt ply where some drops hand the opponent a four after the tilt and others don't (a literal board, hand-checked like the above, every bad drop losing on this ply's tilt), 400 sims with `UniformEvaluator` never pick a losing drop.
  - **Terminal leaves never reach the evaluator:** a recording evaluator on R2's, R3's, R4's and R5's starts (sims 64) is never called with a terminal state.
  - `select_action` as Hex M5 (lowest-index argmax at temperature 0; sampled frequencies within 5% of visit proportions over 10,000 draws at temperature 1). `leaf_batch=8` raises `NotImplementedError`.
- Depends on: M2, M3, M4a

### M6b: Batched leaf evaluation with virtual loss · impl: claude · tests: claude
- Build: `leaf_batch > 1` in `MCTS.search`. Per batch, up to `leaf_batch` selections are run from the root; each applies a virtual loss along its path (each edge: `N += 1`, `W -= 1` from that edge's mover's perspective) so later selections in the batch avoid it. **Duplicate identity is the tree node**, not the board: if a selection reaches a leaf node that is already pending in this batch, that selection's virtual loss is undone and the batch closes early. Two different nodes with equal boards (transpositions) are separate leaves and may both be in one call. Terminal leaves are backed up at once and don't take a slot in the evaluator call. After the call, virtual losses are undone and the real values backed up in selection order. The total number of backed-up simulations is exactly `sims` (the last batch is shortened). `leaf_batch=1` takes the serial code path and stays identical to M6a.
- Acceptance checks:
  - `search.json` still replays exactly with `leaf_batch=1`.
  - Recording evaluator on an empty 7×7 board, `leaf_batch=8`, `sims=64`: some call gets ≥ 2 states; no call gets more than 8; within a call, no two states have the same `moves` list (= the same node); root visits total 64; after the search every edge's `N`/`W` equal the sum of real backups (no virtual loss left).
  - `leaf_batch=8` still finds a drop win-in-one and the M6a literal value-sign positions at 800 sims.
  - Recording evaluator: no terminal state is ever passed in, with `leaf_batch=8`, on R2–R5 starts.
- Depends on: M6a

### M7: JS MCTS · impl: junior · tests: junior
- Build: `web/mcts.js` per §2.6, mirroring `mcts.py` with `leaf_batch = 1` (serial) and no Dirichlet noise. `evaluate(state)` is async and returns `{priors: Float64Array(cols), value}`. Same selection formula evaluated in the same order (`q + cPuct * p * Math.sqrt(total + 1) / (1 + n)`), same tie rule, same backup, same terminal handling. `search` calls `onProgress({visits, q, sims})` every `progressEvery` sims, stops early with `stopped: true` if `shouldStop()` is true (checked before each simulation), and every `yieldEvery` sims awaits `new Promise(r => setTimeout(r, 0))`. `stubEvaluate` mirrors `StubEvaluator`. `selectAction(visits, temperature, rng)` mirrors Python with `rng()` in [0,1). `mulberry32(seed)` is the standard 32-bit PRNG.
- Acceptance checks (`web/test/M7.test.js`):
  - Every `search.json` case gives identical visits and `q` within 1e-12.
  - `shouldStop` after 5 sims stops with `stopped: true` and 5 total visits; `onProgress` is called `floor(sims/progressEvery)` times.
  - `selectAction` with temperature 0 picks the lowest-index argmax; with temperature 1 and a fixed seed it never returns a column with 0 visits.
- Depends on: M4b, M6a

### M8: Rollouts, openings and matches · impl: junior · tests: claude
- may edit: tests/milestones/test_M4a.py, tests/milestones/test_M6a.py
- Build: `tiltaz/arena.py`, first part:
  - `rollout_value(state, rng)`: for a terminal state, `terminal_value()`. Otherwise play uniformly random legal columns (`rng` is a `random.Random`) until the game ends; return +1.0 / 0.0 / -1.0 from the perspective of `state`'s side to move.
  - `RolloutEvaluator(seed)`: uniform priors over legal columns; value = `rollout_value(state, self.rng)`; `reseed(seed)` replaces `self.rng = random.Random(seed)`.
  - `Player(name, evaluator, sims, temperature=0.0, blind=False)`. A **blind** player searches `state.without_tilt()` instead of `state` at every root (it sees the real board but simulates as if tilt were off).
  - `make_openings(cols, count, seed, plies=2)`: `count` distinct move lists of length `plies` (each column `0..cols-1`), drawn with `random.Random(seed)`; `ValueError` if `count < 1` or `count > cols ** plies`.
  - `play_match_game(p1, p2, rules, opening, rng) -> dict`: `rules = (rows, cols, tilt_every)`; plays the opening, then alternates: `MCTS(player.evaluator, leaf_batch=1).search(root, player.sims)` (no noise; `root` = the state, or `without_tilt()` for a blind player) and `select_action(visits, player.temperature, rng)` with a numpy `Generator`. Returns `{"moves", "outcome", "plies", "decided_by_tilt", "tilt_trigger"}` (`decided_by_tilt` = the last ply tilted and produced the outcome; `tilt_trigger` = the player who made that move, else 0).
  - `run_match(a, b, rules, openings, seed, jobs=1) -> dict`: each opening twice, `a` as P1 then as P2. Game `g` (0-based, play order) uses `np.random.default_rng(seed * 1_000_003 + g)` for move selection, and each player's evaluator with a `reseed` method is reseeded with `seed * 1_000_003 + g + 500_000 * (0 for a, 1 for b)` before the game, so any single game is reproducible on its own. **The two players must not share an evaluator object** (`a.evaluator is b.evaluator` → `ValueError`), or the second reseed would overwrite the first. Each record gets `"select_seed"`, `"a_eval_seed"`, `"b_eval_seed"` (the three seeds used). With `jobs > 1` games run in a `multiprocessing` pool (`spawn` context): each task receives the two `Player`s (pickled copies), the rules, the opening and its seeds, so no evaluator state is shared between games or with the parent. Returns `{"a", "b", "rules", "openings", "games", "a_wins", "b_wins", "draws", "a_score", "a_as_p1_score", "a_as_p2_score", "decided_by_tilt", "records", "seed", "time"}` (`a_score` = (wins + 0.5 × draws) / games; `records` = the per-game dicts in play order, each with `"a_seat"` added); every field except `time` is deterministic.
- Acceptance checks:
  - `rollout_value` on R2's start after column 0 (terminal) equals `terminal_value()`; on a non-terminal 4×4 position whose only legal column makes the side to move win, it is +1.0 for every seed; on R6's start (one legal column, which draws) it is 0.0 for every seed.
  - `make_openings(7, 50, 0)` raises; `make_openings(7, 10, 0)` gives 10 distinct legal 2-move lists, the same for the same seed.
  - `run_match` plays `2 * len(openings)` games, seats balanced, counts add up; two runs with the same seed give equal dicts once `time` is removed; `jobs=1` and `jobs=2` give equal dicts once `time` is removed.
  - `run_match` with the same evaluator object for both players raises `ValueError`. For a self-match with two separate `RolloutEvaluator`s (the sweep case): every record's three seeds equal the formula; replaying any single game `g` alone with those seeds reproduces its record; `jobs=1` and `jobs=2` give equal results.
  - Blind player: with a recording evaluator, every state a blind player's search evaluates has `tilt_every == 0`, while the game's states have tilt on; a normal player's evaluated states have the real `tilt_every`.
  - **Exact-evaluator move choice (mandatory):** an evaluator with priors spread evenly over `solver.best_actions(state)` (0 elsewhere) and value `solver.solve(state)`, on 30 seeded random non-terminal 4×4 tilt-3 positions, `select_action(MCTS(evaluator, leaf_batch=1).search(state, 1).visits, 0, rng)` is always in `best_actions(state)` (with 1 sim the only visited child is the highest-prior one, so this is exact).
  - **Diagnostic only (printed and noted in STATUS.md, never asserted):** that exact-evaluator player vs a `RolloutEvaluator` player with 8 sims on 4×4 tilt 3, 8 openings, both seats: its `a_score`.
- Depends on: M6a

### M9: Interval experiment tool · impl: junior · tests: junior
- Build: `tiltaz/experiment.py`:
  - `sweep(size, intervals, sims, openings, seed, jobs=1) -> list[dict]`: for interval 0 (always included first, as a reference) and each given interval, `run_match` of a rollout player against itself (two players, each with **its own** evaluator: `Player("aware_a", RolloutEvaluator(0), sims)` and `Player("aware_b", RolloutEvaluator(0), sims)`) on `(size, size, interval)` with `make_openings(size, openings, seed)`. One dict per interval: `{"interval", "games", "p1_win", "p2_win", "draw", "mean_plies", "decided_by_tilt", "tilt_win_trigger", "tilt_win_other", "tilt_draw"}` (rates as fractions of games; the last three split the tilt-decided games: won by the player who triggered the tilt, won by the other player, double-four draws).
  - `aware_vs_blind(size, interval, sims, openings, seed, jobs=1) -> dict`: `run_match` of an aware rollout player vs a blind one (same sims) → `{"interval", "games", "aware_score", "aware_as_p1_score", "aware_as_p2_score"}`.
  - `play_cli(size, interval, direction="cw", sims=400, human=1, seed=0, input_fn=input, print_fn=print)`: a text game against a rollout MCTS. Before each human move it prints the **displayed** board (mirrored for `ccw`), a header with displayed column numbers 1..size, and `Tilt in k moves` / `Tilt after this move`; input is a displayed column number (re-prompt on bad input, `q` quits). After a tilting ply it prints `TILT!`, the board right after the drop, then the settled board. At the end it prints the result. Returns the outcome.
  - CLI: `python -m tiltaz.experiment sweep --size 7 --intervals 2,3,4,5,6,8 --sims 200 --openings 24 --seed 0 --jobs J --out docs/experiment_sweep.json`; `... blind --size 7 --intervals 2,3,4,5,6,8 --sims 200 --openings 24 --seed 0 --jobs J --out docs/experiment_blind.json`; `... play --size 7 --interval 4 [--dir cw|ccw] [--sims 400] [--human 1|2] [--seed 0]`. `sweep` and `blind` print a markdown table and write the JSON (atomic).
- Acceptance checks (tiny budgets: size 4 or 5, sims 4–8, 2–3 openings):
  - `sweep` returns interval 0 first, then the given intervals; for each, `p1_win + p2_win + draw == 1` and the three tilt splits add up to `decided_by_tilt`; interval 0 has `decided_by_tilt == 0`; `jobs=2` gives the same numbers as `jobs=1`.
  - `aware_vs_blind` returns scores in [0, 1] with `games == 2 * openings`.
  - `play_cli` with scripted `input_fn` (including one bad input and a quit) runs without error; with `direction="ccw"` the printed boards are the mirrors of the internal boards (checked by capturing `print_fn`); the `TILT!` line appears exactly on tilt plies.
  - The CLI `sweep` subprocess (`sys.executable`) writes a JSON file that parses.
- Depends on: M8

### M10: Interval experiment and play check · impl: keith · tests: none
- Build (on one machine, `J` = cores − 1):
  1. `.venv/bin/python -m tiltaz.experiment sweep --size 7 --intervals 2,3,4,5,6,8 --sims 200 --openings 24 --seed 0 --jobs J --out docs/experiment_sweep.json`
  2. `.venv/bin/python -m tiltaz.experiment blind --size 7 --intervals 2,3,4,5,6,8 --sims 200 --openings 24 --seed 0 --jobs J --out docs/experiment_blind.json`
  3. From the two tables, shortlist the 2–3 intervals that best meet: P1/P2 results not lopsided, a low draw rate, the aware player clearly beating the blind one (aware score ≥ 0.65), tilts deciding a fair share of games.
  4. Play at least 3 games at each shortlisted interval with `.venv/bin/python -m tiltaz.experiment play --size 7 --interval N --sims 400` (at least one game each with `--human 2` and with `--dir ccw`), noting whether tilts feel predictable and tactically useful.
- Acceptance checks (by hand):
  - `docs/EXPERIMENT.md` holds both tables, the play notes, and the choice: the default interval and the offered set (1–3 intervals, including the default). It ends with the two lines `default_interval = <k>` and `intervals = [a, b, c]` (§2.7).
  - The same choice is recorded as a decision in `_dev/DECISIONS.md`, and `configs/tilt_7x7.toml`'s `tilt_intervals` is set to the offered set.
  - **If no interval looks interesting** (lopsided, mostly drawn, or aware ≈ blind everywhere): don't pick one; write the numbers, mark M10 BLOCKED in STATUS.md, and the user decides on a rule change (e.g. player-chosen direction).
- Depends on: M9

### M11: Network · impl: junior · tests: junior
- Build: `tiltaz/model.py`.
  - `TiltNet(blocks=6, channels=64)`: stem `Conv2d(4, C, 3, padding=1)` → `BatchNorm2d` → ReLU; `blocks` residual blocks (conv3x3-BN-ReLU-conv3x3-BN, add the input, ReLU); policy head: `Conv2d(C, 2, 1)` → `BatchNorm2d(2)` → ReLU → `[B,2,R,C]`, then concatenate the mean and the max over rows → `[B,4,C]` → `Conv1d(4, 1, 1)` → `[B, C]` logits; value head: global average pool → `Linear(C, 64)` → ReLU → `Linear(64, 1)` → `tanh` → `[B, 1]`. `forward(x)` returns `(policy_logits, value)`. No layer may depend on `rows` or `cols`.
  - `make_net(cfg)` uses `cfg["blocks"]`, `cfg["channels"]`.
  - `save_checkpoint(path, net, optimizer, step, cfg, *, ledger=None)` writes the §2.5 dict (`rows`, `cols`, `tilt_intervals` from `cfg`) through `runio.atomic_write_bytes` (`torch.save` into a `BytesIO`); `ledger=None` stores the empty ledger, otherwise a copy of the given one. This is the only checkpoint writer. `load_net(path, device)` builds the net from the stored config, loads weights, sets `eval()`, returns `(net, ckpt_dict)`.
- Acceptance checks:
  - Output shapes for 6×7, 7×7 and 4×4 inputs with the same weights; values in [-1, 1].
  - The default net has fewer than 600,000 parameters; the `tilt_4x4` net fewer than 60,000.
  - `save_checkpoint` → `load_net` gives identical outputs; no `.tmp_` files left; the dict's keys are exactly the §2.5 ones; a given ledger comes back unchanged.
  - `NetEvaluator(net)` (M6a) on an untrained net gives priors that sum to 1 and are 0 on full columns, for P1 and P2 to move, tilt on and off.
- Depends on: M0, M6a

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

### M13: Trainer with exactly-once ingest and resume (adapted from Hex M9) · impl: claude · tests: claude
- Adapt Hex's `hexaz/train.py` per §2.8 if Hex M9 is done (Hex SPEC M9 describes the behaviour: fresh run, resume from the committed checkpoint, orphan deletion, CSV truncation, oldest-to-newest buffer rebuild, `ingest`, `train_steps`, `save`, the CLI and its loop); otherwise build it from Hex SPEC M9 and this section. It's a frontier milestone because the replay representation, per-sample augmentation and resume validation all change, not just names. The shard check is a call to M12's `validate_shard`, and the pointer check a call to `validate_latest`.
- Differences from Hex:
  - `ReplayBuffer(window_games)` stores each shard's `rel`, `until`, `interval`, `pi`, `mask`, `z`; `sample(batch_size, rng)` returns `(planes, pi, mask, z)` with `planes = encode_arrays(...)`, and applies `augment_mirror` with probability 0.5 **only to samples whose `interval == 0`**.
  - `ingest()` does `read_shard` → `validate_shard(arrays, meta, cfg)` (M12) on the raw arrays for every shard before it touches the buffer; a `ValueError` (from either) puts the id in the ledger's `rejected` list (never retried, also after resume).
  - `latest.json` has exactly the §2.5 keys (`rows`/`cols` instead of `board_size`, no `tilt_intervals`); the checkpoint has exactly the §2.5 keys (with `tilt_intervals`). On resume, the pointer goes through `validate_latest` first; an invalid pointer, a checkpoint with missing or extra keys, or `rows`/`cols`/`tilt_intervals` differing from the config, is a fatal error (exit non-zero), not a silent fresh start.
  - CLI `python -m tiltaz.train runs/<run> [--init configs/<x>.toml] [--device cpu|cuda] [--max-steps K] [--poll S]`.
- Acceptance checks: Hex M9's checks ported (crash before/after commit, replay restore, STOP, CLI `--max-steps` with `configs/tilt_4x4.toml`, step cap, never-overwritten checkpoints, overfit on a fixed buffer over 200 steps, window eviction), plus:
  - A shard with `rows` 5, and a shard whose `meta.intervals` is valid but whose per-position `interval` rows hold a value not in `tilt_intervals`, are both rejected before any sample reaches the buffer; after a trainer restart and resume they are still in `rejected`, still absent from the buffer, and not re-read.
  - Every mutation in M12's shared list, placed in `games/`, ends in `rejected` with nothing added to the buffer; a valid shard written by `write_shard` is ingested and sampled (planes equal `encode_arrays` of its stored arrays).
  - After a save: `latest.json` has exactly the 5 §2.5 keys and the checkpoint exactly its §2.5 keys; `LocalTransport.fetch_checkpoint` of that `latest.json` succeeds; a `latest.json` with an extra `tilt_intervals` key (sha256 still correct), a `latest.json` that is a list, and a checkpoint whose `tilt_intervals` differs from the config, each make resume fail.
  - Sampling from a buffer of tilt-on samples never mirrors (planes equal the stored ones); from tilt-off samples, about half are mirrored (between 40% and 60% over 2,000 draws with a fixed rng), and a mirrored sample's `pi` and `mask` are reversed with its planes.
- Depends on: M12

### M14: Held-out sets and accuracy · impl: junior · tests: junior
- Build:
  - `scripts/make_heldout.py --rows R --cols C --tilt N --count K --seed S --out PATH`: one deterministic stream (`random.Random(S)`) of positions from uniformly random play, each stopped at a piece count drawn uniformly from 4 to `R*C - 4` (discarded if the game ends first); a candidate whose board was already seen is dropped before solving; kept if non-terminal and its legal `move_values` aren't all equal; stop at exactly `K` kept. Writes the held-out format above M5a (`select` = even stream indexes, `gate` = odd) with `"source": "tiltaz.solver"` and `scores` = `move_values` (`null` for full columns). Because it is one stream, the `--count 100` output is exactly the first 100 kept positions of the `--count 200` output. Generate and commit `tests/fixtures/heldout_4x4_t0.json` (count 200, seed 7) and `heldout_4x4_t3.json` (tilt 3, count 200, seed 7). The 4×5 file is made by Keith in M14b, not here.
  - In `tiltaz/arena.py`:
    - `load_heldout(path) -> dict` (the parsed file, validated: keys exactly as the format, rules via `check_rules`, scores length = `cols`, `null` exactly on full columns).
    - `score_choice(scores, action) -> (best, sign)`: `m` = max over legal scores; `best` = `scores[action] == m` (so any of several tied best columns counts); `sign` = `sign(scores[action]) == sign(m)` (signs +, 0, −). An illegal `action` (`null` score) → `ValueError`.
    - `heldout_accuracy(evaluator, heldout, split, sims) -> {"best", "sign", "count", "sims", "split"}` (`split` is `"select"` or `"gate"`): for each position of that list, `MCTS(evaluator, leaf_batch=1).search(state, sims)` then `select_action(visits, 0, ...)`, scored with `score_choice`; `best` and `sign` are the fractions. `GATE_SIMS = 200`.
  - `scripts/eval_heldout.py --run runs/<run> --heldout PATH --sims K (--step S | --latest | --untrained) [--split select|gate] [--append]` (default split `select`): builds a `NetEvaluator` from that checkpoint (or `make_net` of the run's config with `torch.manual_seed(config seed)` for `--untrained`), checks that the heldout file's `rows`/`cols` match the run and its `tilt_every` is in the run's `tilt_intervals` (else exit 2), prints the result JSON (plus `step`, `heldout` path), and with `--append` appends it to `runs/<run>/arena/heldout.json` atomically.
- Acceptance checks:
  - The two 4×4 files are deterministic for their seeds; each position re-checks with the solver; no board appears twice across `select` and `gate`. A tiny run (`4×4`, count 10 and count 20, same seed) shows the count-10 output is the prefix of the count-20 output.
  - **Literal scoring cases** for `score_choice` (scores written in the test): `[3, 3, -1, None]` → column 0 and column 1 are both `(True, True)` (tied best), column 2 `(False, False)`; a forced loss `[-3, -5, -2, None]` → column 2 `(True, True)`, column 0 `(False, True)` (right sign, slower loss than best is not best); a win `[5, 2, 0, -1]` → column 1 `(False, True)` (correct sign, not optimal), column 2 `(False, False)`; a draw `[0, -2, 0]` → column 2 `(True, True)`; `None` column → `ValueError`.
  - `heldout_accuracy` with a perfect stub evaluator (all prior mass on a `best_actions` column, value 0) and `sims=1` is `best == sign == 1.0`; with a stub putting all prior on a correct-sign but non-best column for a literal 2-position file, `best == 0.0` and `sign == 1.0`; with `UniformEvaluator` and `sims=1` it is well below 1.0 and deterministic. (The same perfect-from-scores check on `c4_heldout.json` lives in M5b's test.)
  - `eval_heldout.py` on a temp run with a saved tiny checkpoint prints valid JSON for `--step` and `--untrained`; a 6×7 heldout file (written by the test) against a 4×4 run exits 2; `--append` adds one entry per call, including `split` and `step`; `--split gate` evaluates only the gate list.
- Depends on: M3, M6a, M11

### M14b: Generate the 4×5 held-out set · impl: keith · tests: junior
- Build:
  1. `.venv/bin/python scripts/make_heldout.py --rows 4 --cols 5 --tilt 0 --count 200 --seed 7 --out tests/fixtures/heldout_4x5_t0.json`, with a **2-hour cap**.
  2. If it hasn't finished after 2 hours: stop it and run `--count 100` (same seed; by construction the first 100 positions of the same stream; never resumed or stitched), also with a **2-hour cap**.
  3. Commit the file; record which count was used and the wall time in STATUS.md.
  - **If the count-100 run also exceeds 2 hours:** stop, mark M14b BLOCKED in STATUS.md and ask the user (e.g. a 4×4 learning proof instead).
- Acceptance checks (the test reads only the committed file; nothing calls the solver):
  - `load_heldout` accepts it; `rows 4, cols 5, tilt_every 0`, `source == "tiltaz.solver"`; `select` and `gate` hold 100 + 100 or 50 + 50 positions; every position replays through `TiltState.from_moves(4, 5, 0, moves)` to a non-terminal state; no board appears twice across both lists; legal scores are not all equal.
  - For every position where the side to move has an immediately winning column (checked with `TiltState.play`), that column's score is the maximum and positive.
- Depends on: M14

### M15: Local launcher and benchmark script (port of Hex M10b) · impl: junior · tests: junior
- Port per §2.8 of Hex's `scripts/run_local.py` and `scripts/bench_selfplay.py` (Hex SPEC M10b: lock acquisition, stale STOP, readiness on `latest.json`, spawn failure, timer/interrupt/child-failure stop, grace kill, `build_commands`, `bench`). **Fallback if Hex M10b isn't done: impl claude, tests claude.**
- Differences: module names `tiltaz.train` / `tiltaz.selfplay`; the real clean-directory launch test uses `configs/tilt_4x4.toml` copied to `<tmp>/smoke.toml` with `sims_selfplay 4`, `games_per_shard 1`; `bench_selfplay.py --config configs/tilt_7x7.toml [--games 4] [--leaf-batch 1,8,16]` (also usable with `configs/c4_6x7.toml`), appending to `docs/BENCH.md` with the config name, machine name and CPU.
- Acceptance checks: Hex M10b's checks ported (fake children; readiness, spawn failure, simultaneous acquisition, real launch, timer stop, child failure, grace kill, stale STOP and lock, `build_commands` lists, `bench` on `tilt_4x4` with `leaf_batches=[1, 4]`).
- Depends on: M13

### M16: Plain Connect Four learning proof and throughput · impl: keith · tests: none
- Build (at most 1 day of wall time on one box in total; `W` = cores − 2):
  1. `.venv/bin/python scripts/run_local.py --config configs/c4_4x5.toml --workers W --minutes 120` (`runs/c4_4x5` must not exist beforehand).
  2. Every 30 minutes and at the end: `.venv/bin/python scripts/eval_heldout.py --run runs/c4_4x5 --heldout tests/fixtures/heldout_4x5_t0.json --sims 32 --latest --split select --append`; once at the start `--untrained` (same sims, `--split select`); once `--latest --sims 1 --split select` (policy only).
  3. If the bar isn't met on `select`, try a tuned config: at most 3 tunings, each a **new committed file and fresh run** `configs/c4_4x5_t<k>.toml` (k = 1, 2, 3; `run` = the stem; e.g. more sims, more steps per game), started with `run_local.py --config configs/c4_4x5_t<k>.toml` and evaluated with `--run runs/c4_4x5_t<k>`, including its own `--untrained` baseline (the untrained net depends on the architecture and seed). Each tuning is recorded in `docs/BENCH.md`.
  4. **Choose, then gate:** pick the checkpoint with the highest `select` `best` over all runs (ties → the later step, then the later run), write its run and step in `docs/BENCH.md`, and only then run once `--step <S> --split gate` and `--untrained --split gate` for that run. The gate result is never used to choose or retune.
  5. `.venv/bin/python scripts/bench_selfplay.py --config configs/c4_6x7.toml` and `--config configs/tilt_7x7.toml` (with M10's interval set) on the farm's CPU type.
- Acceptance checks (by hand, recorded in `docs/BENCH.md`):
  - On `heldout_4x5_t0.json`'s `gate` split at `sims=32`, the chosen checkpoint scores `best` ≥ 0.85 **and** at least 0.15 above its run's untrained net. The sims=1 number is reported.
  - Games/hour/core for 6×7 and 7×7 at leaf_batch 1, 8, 16, and a sentence on whether the farm can do the M21 gate in ≤ 1 day and the M23 tilt run in ≤ 2 days (if not, the proposed fix goes into `_dev/PROMISES.md`).
  - **If the learning bar is missed** after the budget, or the chosen checkpoint fails the gate split (no further tuning after a gate failure): record the numbers, mark M16 BLOCKED in STATUS.md, and stop; farm training (M21) doesn't start until the user decides.
- Depends on: M10, M14b, M15

### M17: ONNX export and parity (port of Hex M11) · impl: junior · tests: junior
- Port per §2.8 of Hex's `hexaz/export.py` (Hex SPEC M11: TorchScript exporter when available, opset 17, fixed batch 1, names `board` / `policy_logits` / `value`, temp file then `os.replace`, parity via `onnxruntime` CPU, pin the versions). **Fallback if Hex M11 isn't done: impl claude, tests junior.**
- Differences:
  - `export_onnx(net, rows, cols, out_path)` with dummy input `zeros(1, 4, rows, cols)`.
  - `parity_check(net, onnx_path, rows, cols, intervals, count=50, seed=0)`: random positions from random play, each game's `tilt_every` drawn from `intervals`, P1 and P2 to move, some with `plies_until_tilt() == 1`.
  - `write_manifest(out_dir, presets, ort_version)` writes the §2.6 manifest (sorted keys, indent 1, atomic).
  - `export_dev(rows, cols, tilt_every, seed, out_onnx, fixture_json, blocks=6, channels=64)`: `torch.manual_seed(seed)`, `make_net(validate_config({"run": "dev", "rows": rows, "cols": cols, "tilt_intervals": [tilt_every], "blocks": blocks, "channels": channels}))`, export, parity (> 1e-4 → `RuntimeError`), then the browser parity fixture `{"model_file", "model_sha256", "rows", "cols", "tilt_every", "cases": [{"name", "moves", "logits" (cols raw floats), "value"}]}` with raw `onnxruntime` outputs for `TiltState.from_moves(...).encode()`. Cases (move lists written as literals in `export.py`, any legal non-terminal lists meeting the condition): `empty`, `p1_mid` (6 moves), `p2_mid` (5 moves), and for `tilt_every > 0` also `pre_tilt` (`plies_until_tilt() == 1`) and `post_tilt` (the last ply tilted).
  - CLI: `python -m tiltaz.export runs/<run>/ckpt/ckpt_XXXXXXX.pt <out>.onnx` (rows/cols/intervals from the checkpoint; fails if parity > 1e-4) and `python -m tiltaz.export dev --rows R --cols C --tilt N --seed S [--blocks 6] [--channels 64] --out <onnx> --fixture <json>`.
- Acceptance checks: Hex M11's checks ported, with: `export_dev(7, 7, 4, 0, ...)` twice gives equal cases; every case's `logits` has length 7; `pre_tilt` really has `plies_until_tilt() == 1` and `post_tilt` a non-null `last_tilt`; the ONNX graph's input is `board` `[1, 4, 7, 7]`, outputs `policy_logits` `[1, 7]` and `value` `[1, 1]`; `parity_check` < 1e-4 for an untrained default net on 7×7 (intervals [3, 4, 5]) and 6×7 ([0]); the default 7×7 ONNX file is under 5 MB; `write_manifest` output round-trips with the §2.6 shape.
- Depends on: M11

### M18a: Browser spike build: vendored ORT, first Worker, spike page · impl: claude · tests: claude
- Build (as Hex SPEC M12, reusing Hex's vendored onnxruntime-web version if Hex M12 is done):
  - Pin and vendor onnxruntime-web (single-thread WASM files only) into `web/vendor/ort/<VERSION>/` and write `web/vendor/ort/VERSION`.
  - First version of `web/worker.js` (module worker; ORT imported from the literal versioned path, `wasmPaths` from `import.meta.url`, `numThreads = 1`) handling `load` and `search` per §2.6 with `TiltState.fromMoves`, `MCTS` from `mcts.js` and a net evaluator (encode → `board` tensor → mask full columns → softmax). `createWorkerHandler(deps)` (`deps = {ort, post}`: the ORT module, used for `InferenceSession.create` and `Tensor`, and the reply function) holds the logic so node tests can import the file with a fake `ort`.
  - Spike-only request (removed in M29): `{type:"infer", id, rows, cols, tiltEvery, moves}` → `{type:"inferred", id, logits, value}` (raw outputs, no masking).
  - Dev models and fixtures, exactly: `python -m tiltaz.export dev --rows 7 --cols 7 --tilt 4 --seed 0 --out web/models/tilt_dev.onnx --fixture web/spike/fixture_tilt.json` and `python -m tiltaz.export dev --rows 6 --cols 7 --tilt 0 --seed 0 --out web/models/classic_dev.onnx --fixture web/spike/fixture_classic.json`. `web/models/manifest.json` with one `dev` level per preset (`tilt` intervals from `docs/EXPERIMENT.md` if M10 is done, else `[3, 4, 5]` with default 4).
  - `web/spike/index.html` + `spike.js`: pick a preset and visit count, load a model (a text field holding the model path, defaulting to the preset's dev model, so M28b can time a shipped file), make a move on each **timing position** (below), show cold-load time (from worker creation to `loaded`, including fetching the ORT runtime files and the model), whole-move time, the number of net evaluations the search made (the worker's `result` may carry an extra `evals` count, spike page only) and the chosen move; a **Compare** button checks every fixture case's raw logits and value within 1e-4 (PASS/FAIL per case with the max difference).
  - **Timing positions** (fixed, so later re-timings compare): for each preset, the fixture cases `empty` and `p1_mid`, plus `pre_tilt` for `tilt`. The whole-move time for a visit count is the **maximum** over them. Cost per move ≈ number of net evaluations × one inference; a search only skips the net at terminal leaves, so the evaluation count is at most `sims` and reaches it when no terminal leaf is in reach. On `empty` (and on `p1_mid`, 6 pieces on 7×7) no four can be completed within a few plies whatever the interval, so these positions run at the full `sims` evaluations: they are the worst case for every interval and every net of the same size, which is why timing at the dev fixture's interval 4 qualifies every offered interval. SPIKE.md records the evaluation count next to each time to show this.
- Acceptance checks (`web/test/M18a.test.js`, node, with an injected fake ORT whose session records its input tensors and returns fixed logits/value; covers only the durable worker contract, nothing under `web/spike/` and not `infer`):
  - For a 7×7 tilt state and a 6×7 classic state, the tensor passed to the session is named `board`, has dims `[1, 4, rows, cols]` and data equal to `TiltState.encode()`; the evaluator's priors are the softmax of the logits over legal columns and 0 on full columns; the value is passed through.
  - `load` replies `loaded` with the same `id`, `rows`, `cols`; `search` replies `result` with the same `id`, `gameId`, `ply`, a legal internal column, `visits` of length `cols` summing to `sims`; a search before any load → `error` `"no model"`; a 6×7 search on a 7×7 session → `error` `"size mismatch"`.
  - **Temporary spike test** `web/test/spike.test.js` (written by the test-writer, deleted by M29's test-writer): `infer` returns the raw (unmasked) logits and value; both `web/spike/fixture_*.json` files exist with the M17 fixture shape and name their model's sha256.
- Depends on: M7, M17

### M18b: Phone and laptop timing, real-browser parity · impl: keith · tests: none
- Build (with the M18a page and dev models; `docs/SPIKE.md`):
  1. Serve `web/` from a subpath (`python -m http.server` one level above `web/`, open `/web/spike/`) and, if possible, a preview deploy like Hex's at the intended hosting subpath.
  2. On a laptop browser and a representative phone: Compare for both fixtures; then cold load and whole-move time (M18a's timing positions) at 64, 200, 400 and 800 visits for both presets.
- Acceptance checks (by hand, recorded in `docs/SPIKE.md`):
  - A legal move through the real Worker + WASM path on both devices; Compare shows PASS for both fixtures on both.
  - The timing table (with each move's evaluation count, which is `sims` on `empty`), against the budgets: cold load < 5 s on the phone, AI move < 2 s.
  - `docs/SPIKE.md` ends with `max_sims_tilt = <k>` and `max_sims_classic = <k>`: the largest measured visit count whose phone whole-move time is under 2 s.
  - **If either preset misses the move budget even at 64 visits, or either preset's phone cold load is ≥ 5 s:** also time 32 and 16 visits and a smaller dev net (`python -m tiltaz.export dev ... --blocks 4 --channels 48`, same seeds and fixture paths with a `_small` suffix), write all numbers, mark M18b BLOCKED in STATUS.md, and stop for the user's decision.
  - **If the user approves a smaller net:** the decision in `_dev/DECISIONS.md` names `blocks`/`channels` per preset; Keith sets those keys in `configs/c4_6x7.toml` and/or `configs/tilt_7x7.toml` (before M21/M23 start), re-exports that preset's dev model at that size, repeats step 2 for it, and rewrites the two last lines of `docs/SPIKE.md`. Farm training (M21) doesn't start until M18b is done.
- Depends on: M10, M18a

### M19a: Farm hub and HTTP client (port of Hex M13a) · impl: junior · tests: junior
- Port per §2.8 of Hex's `serve_hub`, `HubClient`, `_classify` and the `_fault` test hook (Hex SPEC M13a). **Fallback if Hex M13a isn't done: impl codex, tests codex.**
- Differences: header `X-Tilt-Token`; default port 8767; `POST /shard/<id>` checks that `<id>` equals `meta.shard_id`, then runs `read_shard` → `validate_shard` (M12) on the raw arrays with the run's config (any `ValueError` → 400); `HubClient.latest()` passes the parsed pointer through `validate_latest` (§2.5: invalid → `ValueError`, fatal for the worker; a sha256 mismatch on fetch stays `ChecksumError`, retriable); CLI `python -m tiltaz.farm hub runs/<run> [--port 8767]`.
- Acceptance checks: Hex M13a's checks ported (happy path first; 403 everywhere with a wrong token; 400 on a bad id or mismatched meta, including **every mutation in M12's shared list** uploaded through `HubClient` (none stored), and a valid `write_shard` shard accepted and stored byte-identical; a hub serving a `latest.json` with a correct sha256 but an extra key, or a list, makes `HubClient.latest()` raise `ValueError`; truncated body; incomplete upload through the client; run identity; duplicate/conflict and 8 concurrent pushes; lost response; checkpoint fetch/caching/corruption; `_classify`).
- Depends on: M12, M13

### M19b: Remote worker over the hub (port of Hex M13b) · impl: junior · tests: junior
- Port per §2.8 of Hex's remote CLI form of `selfplay` (Hex SPEC M13b): `python -m tiltaz.selfplay --hub URL --run RUN --token-file F --worker NAME --home DIR [--device cpu] [--seed S]`. **Fallback if Hex M13b isn't done: impl codex, tests codex.**
- Acceptance checks: Hex M13b's checks ported (one shard through `HubClient`; hub down then back; checksum retry; 409 → `rejected/`; 403 on `latest` and on push; incomplete upload retried; no checkpoint switch mid-game, checked via `meta.ckpt_steps`; remote CLI run mismatch, pid file, STOP for this run only), using `configs/tilt_4x4.toml`-sized configs.
- Depends on: M19a

### M19c: Farm launcher (port of Hex M13c) · impl: junior · tests: junior
- Port per §2.8 of Hex's `scripts/farmctl.py`, `farm.example.ini` and `docs/FARM.md` (Hex SPEC M13c: `keys`, `check`, `deploy`, `run`, `start`, `stop [--force]`, `status`; pure `start_script` / `stop_script` / `status_script` run via `ssh ... bash -s`). **Fallback if Hex M13c isn't done: impl claude, tests claude.**
- Differences: home `~/tiltaz-farm`; the cmdline checks look for `-m tiltaz.selfplay`; `docs/FARM.md` notes that Hex and Tilt hubs use different ports and homes, so both can run on the same machines.
- Acceptance checks: Hex M13c's checks ported (ini parsing and run check; local start–stop–start with 2 workers; no duplicate workers; stale pid; other-run STOP; force-stop safety with an unrelated `sleep 60` and with a matching cmdline), all with the local scripted launcher (no real hosts; real-host `check`/`deploy` happen in M19d).
- Depends on: M19b

### M19d: Farm interrupt/restart proof · impl: keith · tests: claude
- Build: as Hex SPEC M13d (the automated proof is the milestone test; no new script), with `configs/farm_4x4.toml` (never `tilt_4x4`, which M22 must start clean). On the real farm: first `farmctl check` and `farmctl deploy` to every host (recorded); then hub and trainer on the GPU box, workers on ≥ 2 other machines via `.venv/bin/python scripts/farmctl.py start farm_4x4`; check each host's token file and that the worker log's first line names the same run as the hub's `/status`; restart the hub while workers run; `farmctl stop --force` one host mid-run and `farmctl start` it again; kill and restart the trainer; then the committed drain (Hex M13d). Record everything in `docs/FARM.md`.
- Acceptance checks:
  - Automated end-to-end on one machine (`tests/milestones/test_M19d.py`), exactly Hex M13d's test adapted per §2.8: hub thread + in-process trainer + 2 `worker_main` threads via `HubClient`; `"incomplete"` and `"drop_after_store"` faults; restart against a planted outbox shard; trainer crash and resume; committed drain; in the reloaded ledger no duplicate ids, every inventory id exactly once, `rejected` empty, `games_ingested` equals the sum of `n_games`, and the committed step advanced.
  - By hand (recorded in `docs/FARM.md`): `farmctl check` and `deploy` succeed on every host; the same proof on the real farm under `runs/farm_4x4`, `farmctl status` showing every worker, and the stop–start cycle; `runs/tilt_4x4` still doesn't exist afterwards.
- Depends on: M19c

### M20: Arena players and CLI · impl: junior · tests: junior
- Build: the rest of `tiltaz/arena.py`:
  - `make_player(spec, run_dir, rules) -> Player`: `"baseline"` → `RolloutEvaluator`, `sims=BASELINE_SIMS`, temperature 0; `"rollout:<k>"` → `RolloutEvaluator`, `sims=k`; `"ckpt:<step>[:sims=<k>][:temp=<t>]"` → `NetEvaluator` on `runs/<run>/ckpt/ckpt_<step:07d>.pt` (default sims 64, temp 0); `"untrained[:sims=<k>]"` → `NetEvaluator` on `make_net` of the run's config after `torch.manual_seed(config seed)`. Bad specs → `ValueError`. A checkpoint whose `rows`/`cols` differ from `rules` → `ValueError`.
  - `append_result(run_dir, result)` appends to `arena/results.json` atomically (dropping `records` to keep the file small).
  - CLI: `python -m tiltaz.arena runs/<run> --a SPEC --b SPEC [--interval N | --interval all] [--openings 16] [--seed 0] [--jobs J]`: rules from the run's config; `all` = one match per value in `tilt_intervals`; prints each result (without `records`) and appends it.
- Acceptance checks:
  - `make_player` parses every spec form (and rejects `"ckpt:abc"`, `"rollout:0"`, `"foo"`, a missing checkpoint, and a 6×7 checkpoint for 7×7 rules).
  - `append_result` keeps earlier results; the CLI with `--interval all` on a temp 4×4 run with `tilt_intervals [2, 3]`, `--openings 2` and tiny sims appends exactly 2 results with the right `rules`.
  - A `ckpt:` player made from a saved untrained tiny checkpoint plays a full match against `rollout:4` without error.
- Depends on: M8, M11, M14

### M21: Plain Connect Four 6×7 gate = classic preset training · impl: keith · tests: none
- **Entry (exactly one of):** (a) M5b is done and `tests/fixtures/c4_heldout.json` is committed → the **solver path** (all steps below); or (b) `_dev/DECISIONS.md` contains `M5b: waived (4x5 gate accepted)` → the **waived path**: skip steps 2–3 and the Gate check, take `S` = the last committed step when the 1-day run ends (write it in `docs/TRAINING.md` with "solver gate waived, see DECISIONS.md"), and do steps 4–5 as written. Neither → don't start.
- Build (≤ 1 day of farm time):
  1. Start the hub and trainer on the GPU box for `configs/c4_6x7.toml` (`docs/FARM.md`), then `farmctl start c4_6x7`.
  2. Every 3 hours and at the end: `.venv/bin/python scripts/eval_heldout.py --run runs/c4_6x7 --heldout tests/fixtures/c4_heldout.json --sims 200 --latest --split select --append`; once at the start: `--untrained --sims 200 --split select`.
  3. **Choose, then gate:** the chosen checkpoint `S` = the highest `select` `best` among the evaluated checkpoints (ties → the later step). Write `S` in `docs/TRAINING.md`, then run once `--step S --sims 200 --split gate --append` and `--untrained --sims 200 --split gate --append`. The gate split is never used to pick or retune.
  4. **Strength comparisons** (separate from the gate, at the shipped budget, temperature 0): `.venv/bin/python -m tiltaz.arena runs/c4_6x7 --a ckpt:S:sims=<max_sims_classic>:temp=0 --b baseline --openings 16 --seed 0`, and for 4–6 candidate steps `C1 < C2 < ...` spaced across the run, each adjacent pair `--a ckpt:C<i+1>:sims=<max_sims_classic>:temp=0 --b ckpt:C<i>:sims=<max_sims_classic>:temp=0 --openings 16 --seed 0` and the weakest vs the strongest the same way (`<max_sims_classic>` from `docs/SPIKE.md`; every command written with the concrete steps).
  5. Write the gate section of `docs/TRAINING.md`: config, farm time, games, steps, the `select` accuracy curve (`best` and `sign`), the chosen `S` and its gate numbers, and the candidate steps with their arena numbers.
- Acceptance checks (by hand):
  - **Gate** (solver path only): on the `gate` split at `GATE_SIMS = 200`, checkpoint `S`'s `best` is ≥ 0.90 and at least 0.15 above the untrained net's.
  - Candidate checkpoints span clearly different strengths (the weakest scores < 0.25 against the strongest).
  - **If the time cap runs out before `select` reaches the bar, or `S` fails the gate split:** stop the run, record the numbers, mark M21 BLOCKED in STATUS.md and ask the user; no retuning on the gate split, and no tilt training starts.
- Depends on: M5b (done or waived), M16, M18b, M19d, M20

### M22: Tiny-board tilt learning smoke test · impl: keith · tests: none
- Build (single machine; **total training time at most 4 hours**: 120 minutes, plus at most one 120-minute resume; `W` = cores − 2; `E` = `.venv/bin/python scripts/eval_heldout.py --run runs/tilt_4x4 --heldout tests/fixtures/heldout_4x4_t3.json --sims 32`):
  1. Check `runs/tilt_4x4` doesn't exist (if it does, stop and ask: some other step used the wrong run). `.venv/bin/python scripts/run_local.py --config configs/tilt_4x4.toml --workers W --minutes 120`. Record from `train_log.csv` / the first checkpoint that the run started at step 0 with an empty ledger.
  2. After `run_local.py` has exited (the trainer is stopped): `E --step <s> --split select --append` for every committed checkpoint step `s`, and once `E --untrained --split select --append`.
  3. **Only if the bar** (`best` ≥ 0.85 and ≥ 0.15 above untrained) **is missed on `select`:** one resume of the same run, `run_local.py --config configs/tilt_4x4.toml --workers W --minutes 120` (the trainer resumes from its committed checkpoint), then step 2 again for the new checkpoints. No resume after a `gate` evaluation, ever.
  4. **Choose, then gate:** `S` = the checkpoint with the highest `select` `best` (ties → the later step). Write `S` in `docs/TRAINING.md`, then run once `E --step S --split gate --append` and `E --untrained --split gate --append`.
- Acceptance checks (by hand, recorded in `docs/TRAINING.md`):
  - On the `gate` split: checkpoint `S`'s `best` ≥ 0.85 **and** at least 0.15 above the untrained net.
  - **If `select` still misses the bar after the resume, or `S` fails the gate:** this suggests a tilt-specific bug (encoding, terminal values across a tilt). Mark M22 BLOCKED in STATUS.md with the numbers and stop; no further training or evaluation; the user decides before M23.
- Depends on: M21

### M23: Tilt 7×7 farm training · impl: keith · tests: none
- Build (≤ 2 days of farm time; `configs/tilt_7x7.toml` with the M10 interval set and the net size M18b timed within budget):
  1. Hub + trainer on the GPU box, `farmctl start tilt_7x7`.
  2. Every 6 hours and at the end, with the concrete latest step `L`: `.venv/bin/python -m tiltaz.arena runs/tilt_7x7 --a ckpt:L:sims=<max_sims_tilt>:temp=0 --b baseline --interval all --openings 16 --seed 0` (`<max_sims_tilt>` from `docs/SPIKE.md`).
  3. The best checkpoint `B` = the highest mean `a_score` over the offered intervals among those evaluated (ties → the later step). At the end, for 4–6 candidate steps spaced across the run, adjacent pairs and weakest vs strongest at `sims=<max_sims_tilt>:temp=0`, `--interval all --openings 16 --seed 0`, written with concrete steps.
  4. Write the tilt section of `docs/TRAINING.md`: config, farm time, games, steps, the score curve vs baseline per interval, `B`, and the candidate steps with their arena numbers.
  5. Write `docs/tilt_offer.json` (§2.7): `intervals` = the M10 set minus any interval where `B` missed the bar **and** the user decided in `_dev/DECISIONS.md` to drop it; `default_interval` = M10's default if it's still offered, else the one the user picked in that same decision.
- Acceptance checks (by hand):
  - `B` scores ≥ 0.90 vs `baseline` at **every** offered interval, **or** `docs/TRAINING.md` says which intervals missed the bar and `_dev/DECISIONS.md` records the user's choice to keep or drop each and, if the default is dropped, the new default. At least one interval in `docs/tilt_offer.json` passed the bar.
  - `docs/tilt_offer.json` has exactly the §2.7 shape, its `default_interval` is in its `intervals`, and its `intervals` are a subset of `configs/tilt_7x7.toml`'s `tilt_intervals`.
  - Candidates span clearly different strengths (the weakest scores < 0.25 against the strongest at every offered interval). All candidates come from this run, at distinct steps.
  - If the time cap runs out first: stop, record, mark BLOCKED, ask the user.
- Depends on: M10, M18b, M22

### M24a: Board page (hot-seat play) · impl: claude · tests: junior
- Build: `web/index.html`, `web/style.css`, `web/ui.js`. Establishes the UI patterns later milestones copy.
  - Pure helpers exported from `ui.js`: `cellCenter(r, c, size, margin) -> {x, y}` (`x = margin + size*(c + 0.5)`, `y = margin + size*(r + 0.5)`); `boardPixelSize(rows, cols, size, margin) -> {width, height}`; `displayBoard(board, rows, cols, dir) -> Int8Array` (the board for `cw`, `mirrorBoard` for `ccw`); `displayToAction(d, cols, dir)` (identity for `cw`, `mirrorAction` for `ccw`); `countdownText(state) -> string` (`"Tilt in k moves"` for k ≥ 2, `"Tilt after this move"` for k = 1, `""` when tilt is off or the game is over); `statusText(state) -> string` (`"Coral to move"`, `"Teal to move"`, `"Coral wins!"`, `"Teal wins!"`, `"Draw!"`, and `"Draw: both got four!"` when the last ply tilted and `fours` holds both players).
  - `init(root)`: an SVG board (square cells with round holes; P1 `--p1`, P2 `--p2`) inside a group that later milestones rotate; clickable columns (whole-column hit areas); status line; always-visible countdown; controls: preset select (`tilt` / `classic`), interval select (`tilt` only; the list `[3, 4, 5]` with default 4 until M27a reads the manifest), direction toggle CW/CCW (`tilt` only), **New game**. Changing preset, interval or direction during a game asks for confirmation, then starts a new game; nothing changes mid-game. Hot-seat play through `tilt.js` on the internal CW state; display and clicks go through `displayBoard` / `displayToAction`. Tilts apply instantly (M24b animates them). The board scales to the viewport width (no horizontal scroll at 360 px).
- Acceptance checks:
  - Automated (`web/test/M24a.test.js`, helpers only): `cellCenter` spacing is exactly `size`; `boardPixelSize` contains every cell; `displayBoard` is the identity for `cw` and a mirror for `ccw` (twice = identity); `displayToAction` round-trips; `countdownText` for k = 4, 1, tilt off, and a finished game; `statusText` covers all six cases (R4's final state for the double four); importing `ui.js` in node doesn't touch the DOM.
  - By hand: full hot-seat games on desktop and phone for `tilt` CW, `tilt` CCW and `classic`; the countdown counts down and the board changes at the tilt; changing a setting mid-game asks first.
- Depends on: M4b

### M24b: Rotate-and-tumble animation · impl: claude · tests: junior
- Build: `web/anim.js` and its use in `ui.js`.
  - `planTilt(afterDrop, settleMoves, rows, cols, dir)`: inputs in the internal CW frame (`afterDrop` = the board right after the drop on a tilt ply, `settleMoves` = the state's `lastTilt`); output in the **display** frame: `rotateDeg` (`90` for `cw`, `-90` for `ccw`), `rotated` (`rotateCw(afterDrop)`, mirrored for `ccw`) and `falls` (`settleMoves` as `{fromR, fromC, toR, toC}`, mirrored with `mirrorMoves` for `ccw`). `applyFalls(rotated, falls, rows, cols)` moves each piece from `from` to `to` (clearing first, then placing) and returns the new board.
  - **The one animation payload:** `planMove(before, action, dir)` (`before` = the internal `TiltState` before the move, `action` = internal column; `anim.js` imports `tilt.js`) returns, all boards in the **display** frame: `{before (board before the drop), drop: {r, c, player} (where the new piece lands: `r` = landing row, `c` = `action` for `cw`, `cols-1-action` for `ccw`), afterDrop (board right after the drop), tilt (null, or `planTilt(internal afterDrop, after.lastTilt, rows, cols, dir)` when the ply tilted), final (board of the resulting state)}`. Every move (human, AI, demo; tilt or not) is animated from this one payload.
  - In `ui.js`, `animateMove(plan) -> Promise` (M25b passes it to the controller as `deps.animate`): show `plan.before`, animate the new piece falling into `plan.drop`, showing `plan.afterDrop`; if `plan.tilt`: rotate the board group by `tilt.rotateDeg` over `ROTATE_MS` (CSS transform); swap the cells to `tilt.rotated` and reset the rotation in the same frame; animate each fall downward taking `FALL_MS_PER_ROW × (toR - fromR)` ms (all columns at once); then show `plan.final` and resolve. Input is locked during the animation. With `prefers-reduced-motion`, show `plan.final` at once and resolve. The hot-seat page uses `animateMove` too.
- Acceptance checks:
  - Automated (`web/test/M24b.test.js`): for every `kind: "tilt"` case in `settle.json` and both directions, `applyFalls(plan.rotated, plan.falls)` equals `displayBoard(settled, dir)`; `rotateDeg` is 90 / -90; for R5 several falls share a column and still land correctly; with no falls, `applyFalls` returns `rotated` unchanged.
  - `planMove` on R5's start, internal action 3, `ccw` (displayed column 1): `before` = mirror of R5's start; `drop` = `{r: 3, c: 1, player: P2}`; `afterDrop` = mirror of the post-drop board; `tilt.rotateDeg == -90`, `tilt.falls` = `mirrorMoves` of R5's settle moves (several in one column), and `applyFalls(tilt.rotated, tilt.falls)` equals `final` = mirror of R5's settled board. The same position with `cw` gives the unmirrored boards and `rotateDeg == 90`. A non-tilt move gives `tilt: null` and `final == afterDrop`.
  - By hand on desktop and phone: CW and CCW tilts turn the right way and the pieces fall to where the settled board shows them; no flicker at the hand-off; reduced motion skips the animation.
- Depends on: M24a

### M25a: Search worker and client (port of Hex M17) · impl: junior · tests: junior
- Port per §2.8 of Hex's finished `web/worker.js` (keeping M18a's `infer` handler until M29) and `web/search_client.js`, with the §2.6 protocol (Hex SPEC M17). No UI changes. **Fallback if Hex M17 isn't done: impl codex, tests claude.**
- Acceptance checks: Hex M17's `MessageChannel` tests ported (out-of-order loads, superseded searches, cancel within `yieldEvery`, stale errors, `"no model"`, `"size mismatch"` for a 6×7 search on a 7×7 session, session replacement during an in-flight `run()`), plus: the chosen action is a legal internal column on tilt and classic positions, including one with `plies_until_tilt() == 1`. M18a's tests still pass.
- Depends on: M18a

### M25b: Controller and first AI opponent · impl: claude · tests: claude
- Build: the first version of `web/controller.js` (play mode only) and its use in `ui.js`. All game logic lives in the controller; `ui.js` only renders the view model and forwards clicks.
  - **`deps.client`** (the only search API the controller uses): `load({modelUrl, rows, cols}) -> Promise<{rows, cols, ms} | null>` (`null` = superseded by a newer load; rejects on failure), `search({gameId, ply, rows, cols, tiltEvery, moves, sims, temperature, seed}, onProgress) -> Promise<{action, visits, q, sims, stopped} | null>` (`null` = superseded or cancelled; rejects on failure; `onProgress({gameId, ply, visits, q, sims})`), `cancel()`. `moves`, `action` and `visits` are internal CW. If the ported `SearchClient`'s signatures differ, `ui.js` passes a thin wrapper (`makeClient(searchClient)`, exported from `controller.js`) with exactly this shape.
  - **`createController(deps)`** returns `{start(), newGame({preset, interval, dir}), clickColumn(d), clickButton(name), viewModel()}`. `deps = {client, manifest, setTimeout, clearTimeout, render, animate}` (§2.6). `render(vm)` is called after every change; `animate(plan) -> Promise` takes M24b's `planMove(before, action, dir)` payload for every move. **Hand-off:** while `animate` is pending, `vm.board` stays `plan.before` and `locked` is true; when it resolves (and the game is still current) the controller sets `vm.board = plan.final` and renders.
  - **View model** (all fields always present; fields a later milestone fills are `null` until then): `{mode ("play" now; "prompt", "demo" from M27a/M27b), preset, interval, dir, level, rows, cols, board (display-frame Int8Array), status (statusText), countdown (countdownText), locked (bool), loading (bool), thinking (bool), error (null | string), bars (null; M26), outlook (null; M26), ghost (null; M26), prompt (null; M27a), pickers (null; M27a)}`.
  - **Play:** human P1, AI P2 at the first level of the current preset in `manifest`. A game has a `gameId` (incremented on every new game) and the internal `TiltState`. `clickColumn(d)` is ignored unless it's the human's turn, `locked` is false and `displayToAction(d)` is legal; otherwise it plays, animates (via `animate`, locked until it resolves), then starts the AI turn.
  - **Model loading:** before any AI search the controller makes sure the loaded model is the current level's `file` at the preset's `rows`/`cols`; if not, it calls `load` with `loading: true`, `locked: true`, status `"Loading AI…"`. This one rule covers the first entry, preset or level changes and (M27b) the return to the demo.
  - **AI turn:** `thinking: true`, `locked: true`; `search` with the level's `sims` and `temperature` and `seed = (gameId * 1009 + ply) >>> 0`. The controller **captures** the request's `gameId` and `ply` in the callback closure when it calls `search` (the result object doesn't carry them; §2.6's `result` message does, but `makeClient` doesn't need to pass them on). A result or progress is applied only if it is non-null **and** the captured `gameId`/`ply` equal the current game's `gameId` and the state's `ply`; the move is animated like a human's, then `thinking`/`locked` clear. The same capture rule applies to `load` (captured load request vs the currently wanted model).
  - **Failures:** a rejected `load` or `search` sets `error` (`"Couldn't load the AI."` / `"The AI hit an error."`), keeps the board locked and shows a **Retry** button; `clickButton("retry")` clears `error` and repeats the failed load or the search for the same position. `newGame` also clears `error`.
  - **New game:** `newGame(settings)` calls `client.cancel()`, bumps `gameId`, resets the board and clears `thinking`/`error`. Anything from an older game (progress, result, rejection, animation finishing) changes nothing.
- Acceptance checks (`web/test/M25b.test.js`, controller only, with a fake client whose `load`/`search` return **deferred** promises the test resolves or rejects by hand, a fake `animate` returning deferred promises, fake timers and a recording `render`):
  - A full scripted game: human click → `animate` called with a display-frame plan → AI search requested with the internal `moves`, the level's `sims`/`temperature`, the seed formula → result → AI move animated → human's turn, `locked: false`.
  - Clicks while `locked` (AI thinking, animating, loading, error) and on a full column are ignored (no `play`, no `search`).
  - In a CCW game `clickColumn(d)` plays internal column `cols-1-d`; the client receives internal moves; the AI's internal action is shown mirrored.
  - First AI turn calls `load` with the first level's file and the preset's rows/cols, with `loading: true` until it resolves; a second AI turn with the same model doesn't load again; a `newGame` on the other preset loads the other model.
  - A rejected `load` and a rejected `search` each give `error` non-null, `locked: true`, and `retry` repeats exactly that call; after it succeeds play continues.
  - **Stale callbacks:** start a search, call `newGame`, then resolve the old search (and fire an old progress event, and reject another old search): the displayed board, `bars`, `outlook`, `locked`, `error` and the number of pending fake timers are unchanged, and nothing is played.
  - **Through the real adapter:** the controller with `makeClient(new SearchClient(...))` (M25a's `SearchClient`) on the same fake Worker M25a's tests use (it answers `load` and `search` with scripted replies whose shape is exactly §2.6's): one current search result is applied and played; one result for a previous position (the fake replies after the controller has moved on via `newGame`) changes nothing. The fake client in the other tests returns only `{action, visits, q, sims, stopped}`, so no test passes by relying on fields production doesn't supply.
  - By hand: a game vs the dev model in CW and CCW; New game mid-think never shows an old move on the new board.
- Depends on: M24b, M25a

### M26: Outlook, column bars and ghost preview · impl: junior · tests: claude
- Build: pure helpers in `controller.js` and the `bars` / `outlook` / `ghost` view-model fields (rendered by `ui.js`), following M25b's patterns:
  - Helpers: `columnShares(visits) -> number[]` (each visit / total; all zeros if total is 0); `displayShares(visits, dir) -> number[]` = `columnShares(visits)` for `cw`, **reversed** for `ccw` (index = displayed column); `outlookPercent(q, aiIsRootMover) -> integer` = `round(100 * (1 + qAi) / 2)` with `qAi = aiIsRootMover ? q : -q`; `terminalOutlook(outcome, aiPlayer) -> 100 | 50 | 0`; `outlookText(percent, label = "AI's outlook (draw = half)") -> string` like `"AI's outlook (draw = half): 63%"`; `ghostBoard(state, action, dir) -> {board, tilted} | null`: `null` if `action` is a full column or the game is over; else plays the internal action on a copy and returns the **display** board after the drop and any tilt.
  - **Bars:** `bars = displayShares(visits, dir)` from every `progress`/`result` of the current AI search; `null` as soon as the position changes (any move, new game).
  - **Outlook** (always the AI's view): the AI only searches on its own turns, so the root mover is always the AI: `outlook = outlookText(outlookPercent(q, true))`, updated on every current-search `progress`/`result`. On the human's turn it **keeps the value from the AI's last completed search** (no new search). When the game is over, `outlookText(terminalOutlook(outcome, P2))`. `null` at the start of a game until the first AI progress.
  - **Preview tilt** toggle (`tilt` preset only, off by default; `clickButton("preview")`): when on, on the human's turn and `plies_until_tilt() == 1`, the new controller method `hoverColumn(d)` (desktop hover, or the first tap on touch; a second tap on the same column plays it) sets `ghost = ghostBoard(state, displayToAction(d), dir)?.board ?? null`, shown as translucent pieces (`--ghost`). `ghost` and the pending first tap reset to `null` whenever the position changes or a new game starts.
- Acceptance checks (`web/test/M26.test.js`):
  - `columnShares` sums to 1 (within 1e-9) whenever total > 0, and is all zeros for all-zero visits. `displayShares([1, 2, 3, 0, 0, 0, 4], "ccw")` is the reverse of the `cw` result (asymmetric vector, so a missing reverse fails).
  - `outlookPercent(0.5, true) == 75`, `outlookPercent(0.5, false) == 25`, `outlookPercent(-1, true) == 0`, `outlookPercent(0, true) == 50`; `terminalOutlook` for an AI win, a draw and a loss.
  - `ghostBoard` on R3's start with action 4 returns R3's settled board (`cw`) and its mirror (`ccw`), with `tilted: true`; on a non-tilt ply it returns the post-drop board with `tilted: false`; for a full column it returns `null`.
  - With M25b's controller and deferred fakes: during an AI search in a CCW game, `vm.bars` is the reversed share vector; after the AI moves, `bars` is `null` and `outlook` still shows the last result's value through the human's turn; a terminal position shows the `terminalOutlook` text; a new game resets `outlook`, `bars` and `ghost` to `null`; with preview on, `hoverColumn` on a full column leaves `ghost` `null`, and a played move clears `ghost`.
  - By hand: bars follow the search live; the outlook doesn't flip between turns; the preview shows where pieces will land in both directions.
- Depends on: M25b

### M27a: Levels, presets, pickers and escalation · impl: claude · tests: claude
- Build: in `controller.js` and `ui.js` (and `index.html`/`style.css` as needed), extending M25b's controller, following Hex SPEC M19's structure. After this milestone the page opens straight into a game against Beginner (the demo comes in M27b).
  - **Dev manifest first:** replace `web/models/manifest.json` with a deterministic dev manifest: `tilt` (7×7, `intervals` and `default_interval` from the last lines of `docs/EXPERIMENT.md`) and `classic` (6×7, `[0]`, 0), each with 4 levels pointing at its dev model: `beginner` (sims 8, temperature 1.0), `casual` (32, 0.5), `strong` (100, 0), `max` (200, 0), `eval: {}`. M28b replaces it.
  - A pure, exported `nextUiState(state, event) -> state`. State: `{mode ("play" | "prompt"; M27b adds "demo"), preset, interval, dir, level, gameId, pending (null | {kind, value}: a setting change waiting for confirmation), prompt (null | {text, buttons})}`. Events (objects `{type, value?}`): `human_won`, `ai_won`, `draw`, `accept_next`, `decline`, `rematch`, `easier`, `pick_level`, `pick_preset`, `pick_interval`, `toggle_dir`, `confirm`, `cancel_change`. Any event that starts a new game increments `gameId`; the controller compares `gameId` before/after to know when to call its new-game path.
  - **Escalation:** human wins → prompt `"You beat <Level>! Try <Next level>?"` with buttons `accept_next` / `decline` ("Yes" / "Not now"); after beating Max: `"You beat the strongest AI!"` with `rematch`; AI wins → `rematch` and `easier` (no `easier` at Beginner); a draw → `rematch`.
  - **Pickers:** level (the preset's levels in order), preset (`tilt` / `classic`), interval (the preset's `intervals`; hidden for classic), direction CW/CCW (hidden for classic). Changing any of them while a game is in progress sets `pending` and a confirmation prompt; `confirm` starts a new game with the change (cancelling any search), `cancel_change` drops it. Between games (game over) a pick applies at once with a new game. Nothing changes mid-game. A preset change resets the level to that preset's first level and the interval to its `default_interval`.
  - The view model's `prompt` and `pickers` (`{levels: [{id, name}], intervals: number[] | null, dirVisible: bool}`) fields are now filled; `clickButton(name)` forwards the prompt buttons and pickers as `nextUiState` events.
- Acceptance checks:
  - Automated (`nextUiState`): `human_won` at `casual` → prompt offering `strong`; `accept_next` → `play` at `strong` with `gameId + 1`; `decline` → `play`, same level, same `gameId`; `human_won` at `max` → final message; `ai_won` → `rematch` and `easier`, no `easier` at `beginner`; `draw` → `rematch` only; `pick_interval` / `toggle_dir` / `pick_preset` / `pick_level` mid-game → `pending` set, then `confirm` → new game with the change, or `cancel_change` → unchanged state and `gameId`; `pick_preset` to `classic` → interval 0, `beginner`, pickers hide interval and direction.
  - Automated (controller, deferred fakes as in M25b): a scripted human win at `beginner` shows "Try Casual?"; `accept_next` loads the `casual` file (if different) and starts a new game; `confirm` of a preset change during an AI search calls `cancel()`, and resolving the old search afterwards changes nothing (M25b's stale-callback check, repeated through this path); a level change loads that level's model before the next AI search.
  - By hand: play → win → escalate; pick a level; change interval and direction mid-game with confirm; switch to classic and back.
- Depends on: M10, M26

### M27b: Self-play demo and Play Against AI · impl: claude · tests: claude
- Build: demo mode in `controller.js` and `ui.js`.
  - **Demo on load:** `start()` now begins in `mode: "demo"`: the AI plays itself on `tilt` at the default interval, CW, with the `max` level for both sides, column bars (`displayShares` of each search), an outlook line labelled `"Coral's outlook (draw = half)"` (`outlookPercent(q, rootMover === P1)`, keeping the last value between moves; terminal → `terminalOutlook(outcome, P1)`), the countdown and full tilt animations, 500 ms between moves (timer set after any animation resolves) and a new game 3000 ms after each finish. Input on the board is ignored in demo mode. Visible header button **Play Against AI** (`clickButton("play")`).
  - **Timers:** every pending demo timer is created through `deps.setTimeout` and held by the controller; all are cleared with `deps.clearTimeout` when leaving demo mode, on restart and on any new game. A timer callback first checks that its `gameId` and mode are still current, so even an uncleared one never plays a move.
  - **Play Against AI:** `nextUiState` event `start_play` (demo → `play` at `beginner`, new `gameId`) stops the demo (`cancel()` + clear timers) and starts a game with the human as P1 on the current preset, interval and direction. **Watch AI vs AI** (`clickButton("watch")`, event `watch_demo`) returns to the demo on `tilt`, default interval, CW, loading the `max` model (M25b's loading rule).
- Acceptance checks (controller with deferred fake client, deferred `animate`, fake timers, recording `render`):
  - `start()` → `mode: "demo"` on `tilt`, default interval, `cw`, level `max`; the first demo search uses the `max` sims/temperature.
  - A demo move on a tilt ply calls `animate` and sets the next 500 ms timer only after `animate` resolves; a finished demo game sets exactly one 3000 ms timer.
  - `start_play` during a pending demo search and a pending timer: every timer is cleared, `cancel()` is called, the mode is `play` at `beginner`; resolving the old demo search and firing the old timer callback (captured before clearing) change nothing.
  - `watch_demo` from a game restarts the demo with exactly one pending timer or search and loads the `max` model if a different one is loaded.
  - The demo outlook is from Coral's view: a progress with `q = 0.5` when Teal is the root mover shows 25%.
  - By hand: the full flow on desktop and phone (demo → play → win → escalate → watch demo again).
- Depends on: M27a

### M28: Level qualification script · impl: claude · tests: claude
- Build: `scripts/pick_levels.py`, following Hex SPEC M20's contract (importable functions; fixed openings and seed for every match; gap bar 0.60; baseline report only; export each level from its own checkpoint with parity; hashed names; manifest written last; cleanup only after a successful manifest write; exit codes 0 / 1 / 2), with these differences:
  - **Input** (`--levels configs/levels_<preset>.toml`): keys `preset` (`"tilt"` or `"classic"`), `run`, `rows`, `cols`, `intervals` (list), `default_interval`, `max_sims` (from `docs/SPIKE.md`'s `max_sims_<preset>`), `openings` (default 16), `seed` (default 0), and tables `[beginner]`, `[casual]`, `[strong]`, `[max]` with `step`, `sims`, `temperature`. `load_levels` raises `ValueError` (exit 2) as Hex's does, plus: `preset` `tilt` without `rows = cols = 7` or `classic` without `rows = 6, cols = 7` (the real preset dimensions are part of the contract); `intervals` not a non-empty subset of the run's `tilt_intervals`; `default_interval` not in `intervals`; `classic` with `intervals != [0]` or `tilt` with a 0; `openings > cols ** 2`; a checkpoint's `rows`/`cols` differing from the file's.
  - **Evaluation:** `openings_list = make_openings(cols, openings, seed)`. Each adjacent pair is evaluated at **each** interval in `intervals` with `a_score` (draws count half); a gap passes if `a_score >= 0.60`. Each level vs `baseline` per interval is report only.
  - **Report** (`--report`, default `docs/levels_report_<preset>.json`), exactly: `{"preset", "run", "openings", "seed", "intervals", "default_interval", "levels": [{"level", "step", "sims", "temperature", "file", "sha256"}], "gaps": [{"a", "b", "interval", "a_score", "games", "pass"}], "baseline": [{"level", "interval", "a_score", "games"}], "ok": bool}` (`a`/`b` are level ids, `a` the stronger). Each manifest level's `eval` (§2.6) is built from the `baseline` rows of that level.
  - **Output** (`--out web/models`): files `<preset>_<level>_<sha8>.onnx`. The manifest step reads the existing `manifest.json` (if any), replaces only `presets[<preset>]` (§2.6) and sets `ort_version` from `--ort-version-file`. Cleanup deletes only `<preset>_*_<sha8>.onnx` files the new manifest doesn't name; never `*_dev.onnx` or the other preset's files.
- Acceptance checks: Hex M20's checks ported, using **tiny checkpoints at the real preset sizes** (`blocks 1, channels 8`, 7×7 for `tilt` with `tilt_intervals [3, 4]`, 6×7 for `classic`; four checkpoints with different `torch.manual_seed`, stubbed `match_fn`; valid run, each exported file matching its own checkpoint and not the others; recorded calls with identical openings and seed, 3 gap calls and 4 baseline calls **per interval**; injected gap failure with `--out` unchanged and the `--allow-fail` path; failed publication keeping the previous release; old-file cleanup; low baseline score not failing), plus: running for `tilt` keeps an existing `classic` entry and its files untouched, and the reverse; `load_levels` rejects each of the new cases above (including a 4×4 `tilt` file); the written report has exactly the keys above, with one `gaps` row per adjacent pair per interval and one `baseline` row per level per interval; every manifest level's `eval` has exactly the §2.6 keys, `vs_baseline` keys equal the preset's intervals as strings, and no `winrate` key appears anywhere; a stubbed `match_fn` that raises during the third gap leaves `--out` and the previous manifest unchanged.
- Depends on: M17, M18a, M20

### M28b: Pick and qualify the shipped levels · impl: keith · tests: none
- Build, for each preset (`classic` from M21's run, `tilt` from M23's):
  1. From the candidate checkpoints in `docs/TRAINING.md`, write `configs/levels_<preset>.toml` (Beginner: the earliest candidate, low sims e.g. 8, temperature ≥ 0.5; all `sims <= max_sims_<preset>`; for `tilt`, `intervals` and `default_interval` copied from `docs/tilt_offer.json`, nothing else; for `classic`, `[0]` and 0).
  2. `.venv/bin/python scripts/pick_levels.py --levels configs/levels_<preset>.toml --out web/models --ort-version-file web/vendor/ort/VERSION`.
  3. If gaps fail, retune (other steps or sims of the same run; same `openings` and `seed`) at most twice.
  4. **Release timing recheck** (before committing): on the same phone, with the M18a spike page (still present until M29), enter each preset's shipped `max` model file and time cold load and the whole move at that level's `sims` on the timing positions; record in `docs/LEVELS.md`. If either misses the budget (cold load < 5 s, move < 2 s), lower that `max` level's `sims` to the largest value that fits and rerun step 2 (this counts as one of step 3's retunes, so qualification is rerun at the new setting).
  5. Informal playtest of the `tilt` preset on a local server (`python -m http.server` one level above `web/`): 3–5 people, ~3 games each; notes in `docs/LEVELS.md`.
- Acceptance checks (by hand):
  - `pick_levels.py` exits 0 for both presets; `web/models/` holds 8 level models and the manifest; the tables (with openings count and seed) and playtest notes are in `docs/LEVELS.md`; commit them.
  - **If four levels can't qualify for a preset after two retunes:** don't ship that preset's levels; write the failing tables to `docs/LEVELS.md`, mark M28b BLOCKED in STATUS.md, and ask the user (more training, or hold the release). Shipping fewer than 4 levels is **not** a path inside this plan (M27a, M27b, M28 and M29 all assume the 4 level ids); if the user wants it, it becomes a follow-up plan, and publication (M29, M30) waits for it.
- Depends on: M21, M23, M27b, M28

### M29: Ship-ready build · impl: junior · tests: junior
- Build:
  - `vercel.json` at the repo root, as Hex SPEC M21: static output from `web/` (`"outputDirectory": "web"`, no build command, no framework), `Content-Type: application/wasm` for `*.wasm`, `Cache-Control: public, max-age=31536000, immutable` for `/vendor/ort/:version/(.*)` and `/models/(.*)_([0-9a-f]{8}).onnx`, `Cache-Control: no-cache` for `/models/manifest.json` and every `.html`/`.js`/`.css` file.
  - Delete `web/spike/`, `web/models/*_dev.onnx` and the spike-only `infer` handler in `web/worker.js`. The temporary `web/test/spike.test.js` is deleted by **M29's test-writer** (milestone tests are read-only for the implementer); the permanent milestone tests (M18a, M25a–M27b) cover only the production Worker contract and durable files, so they keep passing. If one of them does read a dev model, the test-writer switches it to a fixture built in the test (e.g. a fake `ort`), never the implementer.
  - `docs/DEPLOY.md`: how to deploy (Vercel from the repo; Firebase hosting as the fallback for model files if ever needed), how to release new models (`pick_levels.py`, commit, deploy), and a placeholder section for the AI Playground integration that M30 fills in.
- Acceptance checks (`tests/milestones/test_M29.py`):
  - Every file in `manifest.json` exists, is < 5 MB, and its name's 8 hex chars match its sha256; `ort_version` equals `web/vendor/ort/VERSION`, that folder exists, and `web/worker.js` contains `vendor/ort/<VERSION>/`.
  - The manifest has both presets with exactly the 4 levels `beginner`, `casual`, `strong`, `max`, in that order; `tilt` has `default_interval` in `intervals` and equals `docs/tilt_offer.json`; `classic` has `intervals == [0]`; every level's `eval` has exactly the §2.6 shape with `vs_baseline` keys equal to its preset's intervals; `docs/levels_report_<preset>.json` exists for both presets with `ok: true`.
  - No `*_dev.onnx` remains, `web/spike/` is gone, `web/worker.js` doesn't contain `"infer"`; no `web/` HTML/JS/CSS file contains an absolute URL path (`src="/`, `href="/`, `fetch("/`, `from "/`); `vercel.json` parses with the settings above.
  - `web/test/spike.test.js` is gone. After the cleanup, `scripts/referee.sh M<n>` passes for every milestone with a milestone test (in particular M18a, M25a, M25b, M26, M27a, M27b, M29), i.e. the full pytest + node suite is green; recorded in STATUS.md.
  - By hand: `python -m http.server` one level above `web/` and the full M27b flow works at `/web/`.
- Depends on: M27b, M28b

### M30: Deploy and live verification · impl: keith · tests: none
- **External dependency (owner: the user):** how the exhibit joins the AI Playground on keithbsmith.com (a link, an iframe, or a subpath rewrite; the same choice as Hex's M22 if made) and access to what that needs. Recorded in `_dev/DECISIONS.md`; Claude asks for it in STATUS.md as soon as M29 starts.
- Build: deploy the repo to Vercel (production: only the qualified M28b release); do the agreed AI Playground integration; fill in `docs/DEPLOY.md`'s integration section.
- Acceptance checks (by hand, recorded in `docs/DEPLOY.md`):
  - On the live URL, reached from the AI Playground, on a phone: cold load < 5 s, AI move < 2 s at Max for both presets; the full M27b flow works (demo on landing, Play Against AI at Beginner, escalation, interval/direction/preset changes start new games); response headers match `vercel.json`.
  - A desktop browser check of the same flow, including a CCW game and a tilt animation.
- Depends on: M29
