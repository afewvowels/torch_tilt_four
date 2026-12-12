# PIPELINE.md
Written by the orchestrator. Don't edit by hand.

**Mod:** torch_tilt_four  
**Status:** paused: M8: the test-writer and claude couldn't produce a valid test. Last problems: The test reviewer asked for changes (this list is final):
the `posix_user` purelib (lines 325–326). Port it the same way as `test_M6a.py:553-555`:
   - Copy `ROOT / "tiltaz"` into `tmp_path / "pkg" / "tiltaz"`, ignoring `__pycache__`.
   - Set `env["PYTHONPATH"] = str(tmp_path / "pkg")`.
   - Set `e. Needs you; resume with --retry.  
**Updated:** 2026-12-12 15:46

To pause: `touch /home/user/projects/projects/torch_tilt_four/_dev/PAUSE`. To resume: delete it and run `python3 /home/keith/ai-projects/orchestrator/orchestrate.py run torch_tilt_four`.

| Milestone | Phase | Attempts | Review rounds | Escalations | Last ftest |
|---|---|---|---|---|---|
| M0 Project skeleton, config, storage helper | done | 3 | 2 | 1 | RESULT: M0 PASSED (83 passed; node 1 passed) |
| M1 Rules · impl: junior · tests: claude | done | 1 | 1 | 0 | RESULT: M1 PASSED (224 passed; node 1 passed) |
| M2 Encoding, legal mask and mirroring · imp | implement | 0 | 0 | 0 |  |
| M3 Exact solver for tiny boards · impl: jun | done | 1 | 1 | 0 | RESULT: M3 PASSED (248 passed, 3 deselected; node 1 passed) |
| M4a Rules fixtures (games, settle, encode) · | done | 1 | 1 | 0 | RESULT: M4a PASSED (351 passed, 3 deselected; node 1 passed) |
| M4b JS rules port · impl: junior · tests: ju | done | 1 | 1 | 0 | RESULT: M4b PASSED (351 passed, 3 deselected; node 20 passed) |
| M5a Pons wrapper and position sampler · impl | done | 2 | 2 | 0 | RESULT: M5a PASSED (283 passed, 3 deselected; node 1 passed) |
| M5b Label the 6×7 held-out set with Pons · i | implement | 0 | 0 | 0 |  |
| M6a Python serial MCTS and the search fixtur | done | 1 | 1 | 0 | RESULT: M6a PASSED (406 passed, 3 deselected; node 20 passed) |
| M6b Batched leaf evaluation with virtual los | done | 2 | 2 | 0 | RESULT: M6b PASSED (461 passed, 3 deselected; node 38 passed) |
| M7 JS MCTS · impl: junior · tests: junior | done | 1 | 1 | 0 | RESULT: M7 PASSED (406 passed, 3 deselected; node 36 passed) |
| M8 Rollouts, openings and matches · impl: j | write_test | 0 | 0 | 0 |  |
| M9 Interval experiment tool · impl: junior  | implement | 0 | 0 | 0 |  |
| M10 Interval experiment and play check · imp | implement | 0 | 0 | 0 |  |
| M11 Network · impl: junior · tests: junior | implement | 0 | 0 | 0 |  |
| M12 Self-play and shards (single box) · impl | implement | 0 | 0 | 0 |  |
| M13 Trainer with exactly-once ingest and res | implement | 0 | 0 | 0 |  |
| M14 Held-out sets and accuracy · impl: junio | implement | 0 | 0 | 0 |  |
| M14b Generate the 4×5 held-out set · impl: ke | implement | 0 | 0 | 0 |  |
| M15 Local launcher and benchmark script (por | implement | 0 | 0 | 0 |  |
| M16 Plain Connect Four learning proof and th | implement | 0 | 0 | 0 |  |
| M17 ONNX export and parity (port of Hex M11) | implement | 0 | 0 | 0 |  |
| M18a Browser spike build: vendored ORT, first | implement | 0 | 0 | 0 |  |
| M18b Phone and laptop timing, real-browser pa | implement | 0 | 0 | 0 |  |
| M19a Farm hub and HTTP client (port of Hex M1 | implement | 0 | 0 | 0 |  |
| M19b Remote worker over the hub (port of Hex  | implement | 0 | 0 | 0 |  |
| M19c Farm launcher (port of Hex M13c) · impl: | implement | 0 | 0 | 0 |  |
| M19d Farm interrupt/restart proof · impl: kei | implement | 0 | 0 | 0 |  |
| M20 Arena players and CLI · impl: junior · t | implement | 0 | 0 | 0 |  |
| M21 Plain Connect Four 6×7 gate = classic pr | implement | 0 | 0 | 0 |  |
| M22 Tiny-board tilt learning smoke test · im | implement | 0 | 0 | 0 |  |
| M23 Tilt 7×7 farm training · impl: keith · t | implement | 0 | 0 | 0 |  |
| M24a Board page (hot-seat play) · impl: claud | implement | 0 | 0 | 0 |  |
| M24b Rotate-and-tumble animation · impl: clau | implement | 0 | 0 | 0 |  |
| M25a Search worker and client (port of Hex M1 | implement | 0 | 0 | 0 |  |
| M25b Controller and first AI opponent · impl: | implement | 0 | 0 | 0 |  |
| M26 Outlook, column bars and ghost preview · | implement | 0 | 0 | 0 |  |
| M27a Levels, presets, pickers and escalation  | implement | 0 | 0 | 0 |  |
| M27b Self-play demo and Play Against AI · imp | implement | 0 | 0 | 0 |  |
| M28 Level qualification script · impl: claud | implement | 0 | 0 | 0 |  |
| M28b Pick and qualify the shipped levels · im | implement | 0 | 0 | 0 |  |
| M29 Ship-ready build · impl: junior · tests: | implement | 0 | 0 | 0 |  |
| M30 Deploy and live verification · impl: kei | implement | 0 | 0 | 0 |  |

## Events (newest first)
- 2026-12-12 15:46  PAUSED: M8: the test-writer and claude couldn't produce a valid test. Last problems: The test reviewer asked for changes (this list is final):
the `posix_user` purelib (lines 325–326). Port it the same way as `test_M6a.py:553-555`:
   - Copy `ROOT / "tiltaz"` into `tmp_path / "pkg" / "tiltaz"`, ignoring `__pycache__`.
   - Set `env["PYTHONPATH"] = str(tmp_path / "pkg")`.
   - Set `e. Needs you; resume with --retry.
- 2026-12-12 15:46  M8: test review: CHANGES
- 2026-12-12 15:46  M8: claude reviews the new test (final say)
- 2026-12-12 15:46  M8: codex first pass recommends CHANGES
- 2026-12-12 15:39  M8: codex reviews the new test (first pass)
- 2026-12-12 15:39  M8: test validation passed
- 2026-12-12 15:39  M8: LANE: test_writer changed `tests/milestones/test_M6a.py`, which isn't theirs to edit - restored it
- 2026-12-12 15:39  M8: LANE: test_writer changed `tests/milestones/test_M4a.py`, which isn't theirs to edit - restored it
- 2026-12-12 15:38  M8: test-writer (claude) attempt 3
- 2026-12-12 15:38  M8: test review: CHANGES
- 2026-12-12 15:38  M8: claude reviews the new test (final say)
- 2026-12-12 15:38  M8: codex first pass recommends CHANGES
- 2026-12-12 15:37  M8: codex reviews the new test (first pass)
- 2026-12-12 15:37  M8: test validation passed
- 2026-12-12 15:37  M8: LANE: test_writer changed `tests/milestones/test_M6a.py`, which isn't theirs to edit - restored it
- 2026-12-12 15:37  M8: LANE: test_writer changed `tests/milestones/test_M4a.py`, which isn't theirs to edit - restored it
- 2026-12-12 15:34  M8: test-writer (claude) attempt 2
- 2026-12-12 15:34  M8: SPEC says claude writes this test
- 2026-12-12 15:34  M8: test review: CHANGES
- 2026-12-12 15:33  M8: claude reviews the new test (final say)
- 2026-12-12 15:33  M8: codex first pass recommends CHANGES
- 2026-12-12 15:26  M8: codex reviews the new test (first pass)
- 2026-12-12 15:26  M8: its test was written but never approved - reviewing it before the build starts
- 2026-12-12 15:26  run started (M8 to M8)
- 2026-12-12 15:26  M8: --retry: counters reset, starting again with the junior
- 2026-12-12 15:01  PAUSED: M8: the test-writer and claude couldn't produce a valid test. Last problems: The test reviewer asked for changes (this list is final):
$ claude -p --max-turns 60 --allowedTools Read,Grep,Glob,Edit(_dev/REVIEW.md),Edit(//home/keith/ai-pro...

I checked the test file against last round's list and against BRIEF's M8 section. All three required fixes are in, but one line I had m. Needs you; resume with --retry.
- 2026-12-12 15:01  M8: test review: CHANGES
- 2026-12-12 15:00  M8: claude reviews the new test (final say)
- 2026-12-12 15:00  M8: codex first pass recommends APPROVED
- 2026-12-12 14:59  M8: codex reviews the new test (first pass)
- 2026-12-12 14:59  M8: test validation passed
- 2026-12-12 14:58  M8: test-writer (claude) attempt 2
- 2026-12-12 14:58  M8: test review: CHANGES
- 2026-12-12 14:56  M8: claude reviews the new test (final say)
- 2026-12-12 14:56  M8: codex first pass recommends CHANGES
- 2026-12-12 14:55  M8: codex reviews the new test (first pass)
- 2026-12-12 14:55  M8: test validation passed
- 2026-12-12 14:49  M8: test-writer (claude) attempt 1
- 2026-12-12 14:49  M8: SPEC says claude writes this test
- 2026-12-12 14:49  M8: the test has no [M8] checks yet - the test-writer goes first
- 2026-12-12 14:49  run started (M8 to M8)
- 2026-12-12 14:18  M7: _dev compacted for the next milestone: REVIEW + STATUS 20 KB -> 12 KB (history in _dev/archive/)
- 2026-12-12 14:18  M7: VERDICT APPROVED
- 2026-12-12 14:18  M7: kept 2 open first-pass item(s) in REVIEW.md
- 2026-12-12 14:12  M7: codex first pass recommends CHANGES
- 2026-12-12 14:10  M7: review round 1 by codex or gemini then claude
- 2026-12-12 14:10  M7: junior exited 0; orchestrator ftest -> RESULT: M7 PASSED (406 passed, 3 deselected; node 36 passed)
- 2026-12-12 14:00  M7: junior attempt 1/3
- 2026-12-12 13:59  M7: test approved - the implementer starts
- 2026-12-12 13:58  M7: claude reviews the new test
- 2026-12-12 13:58  M7: test validation passed
- 2026-12-12 13:54  M7: test-writer (codex) attempt 1
- 2026-12-12 13:54  M7: the test has no [M7] checks yet - the test-writer goes first
- 2026-12-12 13:54  run started (M7 to M7)
- 2026-12-12 13:17  M6a: _dev compacted for the next milestone: REVIEW + STATUS 17 KB -> 11 KB (history in _dev/archive/)
- 2026-12-12 13:17  M6a: VERDICT APPROVED
- 2026-12-12 13:14  M6a: codex first pass recommends CHANGES
- 2026-12-12 13:11  M6a: review round 1 by codex or gemini then claude
- 2026-12-12 13:11  M6a: claude exited 0; orchestrator ftest -> RESULT: M6a PASSED (406 passed, 3 deselected; node 20 passed)
- 2026-12-12 13:07  M6a: claude attempt 1/3
- 2026-12-12 13:06  M6a: test approved - the implementer starts
- 2026-12-12 13:06  M6a: 1 test idea(s) from the review became promises for M6b's test-writer
- 2026-12-12 13:05  M6a: claude reviews the new test (final say)
- 2026-12-12 13:05  M6a: codex first pass recommends APPROVED
- 2026-12-12 13:04  M6a: codex reviews the new test (first pass)
- 2026-12-12 13:04  M6a: test validation passed
- 2026-12-12 13:03  M6a: test-writer (claude) attempt 2
- 2026-12-12 13:03  M6a: test review: CHANGES
- 2026-12-12 13:02  M6a: claude reviews the new test (final say)
- 2026-12-12 13:02  M6a: codex first pass recommends CHANGES
- 2026-12-12 13:01  M6a: codex reviews the new test (first pass)
- 2026-12-12 13:01  M6a: test validation passed
- 2026-12-12 12:52  M6a: test-writer (claude) attempt 1
- 2026-12-12 12:52  M6a: SPEC says claude writes this test
- 2026-12-12 12:52  M6a: the test has no [M6a] checks yet - the test-writer goes first
- 2026-12-12 12:52  run started (M6a to M6a)
- 2026-12-11 18:45  M4b: _dev compacted for the next milestone: REVIEW + STATUS 17 KB -> 8 KB (history in _dev/archive/)
- 2026-12-11 18:45  M4b: VERDICT APPROVED
- 2026-12-11 18:43  M4b: codex first pass recommends CHANGES
- 2026-12-11 18:42  M4b: review round 1 by codex or gemini then claude
