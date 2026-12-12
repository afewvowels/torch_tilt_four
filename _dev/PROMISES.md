# PROMISES.md
Work pushed to a later milestone, so nobody forgets it. The orchestrator copies the entries due by the current
milestone into BRIEF.md, and reviewers treat an open entry that is due as a blocking item.

Rules:
- Anyone who defers something adds a line: `- [ ] M<n>: what to do (from R12 / M3)`. M<n> = the milestone it's due in.
- `- [ ] M<n> (tests): ...` is for M<n>'s test-writer (checks to add), not the implementer, and never blocks a code review.
- Tick it `- [x]` when it's done. Never delete or reword someone else's line.

- [x] M0 (tests): write `tests/milestones/test_M0.py` with BRIEF M0's acceptance checks (referee run only on a copy in a fake tree; also assert `scripts/referee.sh` is executable), so `scripts/referee.sh M0` passes (from R2 / M0)
- [x] M16: `tests/test_config.py::test_only_five_committed_configs` must allow later presets (`c4_4x5_t<k>.toml`, `levels_<preset>.toml`): assert the five M0 presets exist instead of an exact glob match (from R3 / M0)
- [ ] M12 (tests): check that `runio` fsyncs the complete temp file before `os.replace`/`os.link`, and that `save_config` writes through `runio.atomic_write_bytes` (from R4 / M0)
- [ ] M11: Verify the documented dependency install and editable import from outside the checkout with an index that provides torch (from M0)

- [x] M0 (tests): actually commit `tests/milestones/test_M0.py` (the earlier M0 (tests) line was ticked but the file is not in git or the checkout); BRIEF M0 acceptance checks, referee only in a fake tree, executable-bit check; then confirm `scripts/referee.sh M0` prints `RESULT: PASS` (from R6 / M0)
- [x] M2 (tests): **M0 (tests):** create and `git add` `tests/milestones/test_M0.py` with BRIEF M0's acceptance checks. The referee should run only on a copied fake tree, and the test should assert that `scripts/referee.sh` is executable. Then confirm `scripts/referee.sh M0` prints `RESULT: PASS`, tick `_dev/PROMISES.md:15`, and un-tick or correct the false tick on line 10. (from the M1 test review)
- [x] M2 (tests): **(nit)** `as_lists` uses `int()` (carried over from last review). (from the M1 test review)
- [x] M2 (tests): `drop` on a 4×4 board whose target column is `[., ., X, .]` (top to bottom): dropping O returns row 3, X stays at row 2, input unchanged (from R8 / M1)
- [x] M2 (tests): `copy()` of the R3 terminal state keeps outcome P1, `terminal_value() == 1.0`, `legal_actions() == []`; mutating the copy's `last_tilt` list leaves the original's unchanged (from R9 / M1)
- [x] M4a (tests): ** nothing new. (from the M3 test review)
- [x] M4a (tests): a fast rectangular solver check in `tests/test_solver.py`: `TiltState.from_moves(4, 5, 0, [1, 2, 0, 3, 3, 1, 0, 0, 0, 4, 3, 1, 2, 3, 2, 1, 2, 4, 4])` gives `move_values == [None, None, None, None, 0]` and `best_actions == [4]`, so a `move_values` truncated to `rows` is caught (from R13 / M3)
- [x] M5b (tests): run `scripts/make_c4_heldout.py` as a subprocess (`sys.executable`, documented setup) with a caller-relative `--solver ./…` fake. Assert the fake runs in an empty cwd and that a valid document is written (from R17 / M5a)
- [x] M5b (tests): pin `candidates`' move policy with a controlled RNG: the target range, both branches around the 0.8 cutoff, and the same RNG reused after a discarded early-terminal game, so that `HEURISTIC_P = 0.0` fails (from R18 / M5a)
- [x] M5b (tests): spy on `runio.atomic_write_bytes` in a `main()` test and check the destination and the serialized bytes passed to it (from R19 / M5a)
- [x] M5b (tests): use a Pons fake that writes the complete valid response before exiting 1 and assert the wrapper reports the exit code (from R25 / M5a)
- [x] M6a (tests): in the M6a grader's port of the make_fixtures reproduction test, give the isolated subprocess `tiltaz` through `PYTHONPATH=<copied package dir>`, not `PYTHONUSERBASE`. Venvs turn user-site off, so today the test passes only because of `_ensure_tiltaz`'s user-site fallback. Keep the two byte comparisons and the format check (from R27 / M4a)
- [x] M6a: once the M6a (tests) line above lands, drop the `PYTHONUSERBASE` branch of `scripts/make_fixtures.py::_ensure_tiltaz`. Keep the plain import and the checkout-root fallback, which `python scripts/make_fixtures.py` needs without an editable install (from R26 / M4a)
- [x] M6a (tests): pin the fixture seed independently. Monkeypatch `scripts.make_fixtures.random.Random` with a subclass that records its seed, call `make_games`/`make_settle`/`make_encode`, and assert every seed is 1234. A changed `SEED` plus regenerated fixtures should then fail (from R28 / M4a)
- [x] M7 (tests): pin three `web/tilt.js` behaviours the JS tests don't reach: a terminal state with empty columns (`fromMoves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0])`) gives `legalActions() == []`; `copy()` of the R3 non-mover win keeps `outcome == P1`, `isTerminal()` and `terminalValue() == 1`; mutating the array passed to `fromBoard` after construction leaves the state's board unchanged (from R29, R30, R31 / M4b)
- [x] M6b (tests): Add a `NetEvaluator` test: it should run under no-grad (`torch.is_grad_enabled()` false inside the net's forward), give zero prior to illegal columns, and return priors that sum to 1. (from the M6a test review)
- [ ] M6b (tests): `tests/milestones/test_M4a.py::test_script_reproduces_committed_fixture_bytes_twice` still hands the subprocess `tiltaz` through a `PYTHONUSERBASE` user base, so `_ensure_tiltaz` keeps a `site.getusersitepackages()` fallback for it. Retire or port that test (M6a's grader already covers the PYTHONPATH route), then the implementer drops the user-site fallback (from U16 / M6a)
- [x] M6b (tests): `NetEvaluator` uses both heads. Use a deterministic net with distinct non-uniform logits and distinct signed values for two states, check that the batch equals the stacked `encode()`s, and check that each prior row equals the masked softmax and each value is exact (from R33 / M6a)
- [ ] M18a (tests): pin a nonzero progress `q` in `web/mcts.js::MCTS.search`. With `stubEvaluate` on an empty 4×4 board, `progressEvery: 1`, assert each report's `visits` and `q` equal a hand-computed or Python-derived snapshot (e.g. `q == 0.5` with visits `[0, 0, 2, 0]` at sims 2), so a constant-zero progress `q` fails (from R38 / M7)
- [ ] M18a (tests): pin the yield cadence of `MCTS.search`: with `yieldEvery: 2` a timer queued during the root evaluation is still pending at progress 1 and has run by progress 2; a `shouldStop` flipped by that timer stops before simulation 3; also check the default `yieldEvery = 16` (no timer run before sim 16) (from R39 / M7)
- [x] M6b (tests): root noise consumes the caller's generator. Run two searches with one shared `rng` and check that the two root prior vectors match two successive `dirichlet` draws from an independently seeded generator (from R34 / M6a)
