# PIPELINE.md
Written by the orchestrator. Don't edit by hand.

**Mod:** torch_tilt_four  
**Status:** paused: M6b: codex used all its tries and ftest still fails (`RESULT: M6b FAILED (1 failed, 453 passed, 3 deselected)`). Stopping for re-planning: the milestone may need splitting or a clearer spec/test plan. Resume with --retry.  
**Updated:** 2026-12-12 14:48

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
| M6b Batched leaf evaluation with virtual los | escalate_fix | 3 | 0 | 1 | RESULT: M6b FAILED (1 failed, 453 passed, 3 deselected) |
| M7 JS MCTS · impl: junior · tests: junior | done | 1 | 1 | 0 | RESULT: M7 PASSED (406 passed, 3 deselected; node 36 passed) |
| M8 Rollouts, openings and matches · impl: j | implement | 0 | 0 | 0 |  |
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
- 2026-12-12 14:48  PAUSED: M6b: codex used all its tries and ftest still fails (`RESULT: M6b FAILED (1 failed, 453 passed, 3 deselected)`). Stopping for re-planning: the milestone may need splitting or a clearer spec/test plan. Resume with --retry.
- 2026-12-12 14:48  M6b: codex exited 0; orchestrator ftest -> RESULT: M6b FAILED (1 failed, 453 passed, 3 deselected)
- 2026-12-12 14:47  M6b: codex fixes review items (fix 1)
- 2026-12-12 14:47  M6b: codex's work fails ftest - it gets another try
- 2026-12-12 14:47  M6b: codex exited 0; orchestrator ftest -> RESULT: M6b FAILED (1 failed, 453 passed, 3 deselected)
- 2026-12-12 14:45  M6b: escalating to codex
- 2026-12-12 14:45  M6b: junior used 3 attempts without a pass - escalating
- 2026-12-12 14:45  M6b: claude exited 0; orchestrator ftest -> RESULT: M6b FAILED (1 failed, 453 passed, 3 deselected)
- 2026-12-12 14:43  M6b: claude attempt 3/3
- 2026-12-12 14:43  M6b: claude exited 0; orchestrator ftest -> RESULT: M6b FAILED (1 failed, 453 passed, 3 deselected)
- 2026-12-12 14:41  M6b: claude attempt 2/3
- 2026-12-12 14:41  M6b: claude exited 0; orchestrator ftest -> RESULT: M6b FAILED (1 failed, 453 passed, 3 deselected)
- 2026-12-12 14:41  M6b: LANE: junior changed `/home/keith/ai-projects/projects/torch_tilt_four/tests/milestones/test_M6a.py` - restored it (tests and WORKFLOW are read only)
- 2026-12-12 14:36  M6b: claude attempt 1/3
- 2026-12-12 14:36  M6b: test approved - the implementer starts
- 2026-12-12 14:36  M6b: 1 test idea(s) from the review became promises for M7's test-writer
- 2026-12-12 14:36  M6b: claude reviews the new test (final say)
- 2026-12-12 14:36  M6b: codex first pass recommends APPROVED
- 2026-12-12 14:35  M6b: codex reviews the new test (first pass)
- 2026-12-12 14:35  M6b: test validation passed
- 2026-12-12 14:35  M6b: test-writer (claude) attempt 3
- 2026-12-12 14:35  M6b: test review: CHANGES
- 2026-12-12 14:34  M6b: claude reviews the new test (final say)
- 2026-12-12 14:34  M6b: codex first pass recommends CHANGES
- 2026-12-12 14:34  M6b: codex reviews the new test (first pass)
- 2026-12-12 14:34  M6b: test validation passed
- 2026-12-12 14:33  M6b: LANE: test_writer changed `tests/milestones/test_M6a.py`, which isn't theirs to edit - restored it
- 2026-12-12 14:33  M6b: test-writer (claude) attempt 2
- 2026-12-12 14:33  M6b: SPEC says claude writes this test
- 2026-12-12 14:33  M6b: test review: CHANGES
- 2026-12-12 14:32  M6b: claude reviews the new test (final say)
- 2026-12-12 14:32  M6b: codex first pass recommends CHANGES
- 2026-12-12 14:19  M6b: codex reviews the new test (first pass)
- 2026-12-12 14:19  M6b: its test was written but never approved - reviewing it before the build starts
- 2026-12-12 14:19  run started (M6b to M6b)
- 2026-12-12 14:19  M6b: --retry: counters reset, starting again with the junior
- 2026-12-12 13:54  PAUSED: M6b: the test-writer and claude couldn't produce a valid test. Last problems: The test reviewer asked for changes (this list is final):
$ claude -p --max-turns 60 --allowedTools Read,Grep,Glob,Edit(_dev/REVIEW.md),Edit(//home/keith/ai-pro...

I checked both requests from my last review. The two new terminal tests are in. The two fixes to the earlier test files were never made. Needs you; resume with --retry.
- 2026-12-12 13:53  M6b: test review: CHANGES
- 2026-12-12 13:53  M6b: claude reviews the new test (final say)
- 2026-12-12 13:53  M6b: codex first pass recommends CHANGES
- 2026-12-12 13:52  M6b: codex reviews the new test (first pass)
- 2026-12-12 13:52  M6b: test validation passed
- 2026-12-12 13:52  M6b: LANE: test_writer changed `tests/milestones/test_M6a.py`, which isn't theirs to edit - restored it
- 2026-12-12 13:52  M6b: LANE: test_writer changed `tests/milestones/test_M4a.py`, which isn't theirs to edit - restored it
- 2026-12-12 13:50  M6b: test-writer (claude) attempt 2
- 2026-12-12 13:50  M6b: test review: CHANGES
- 2026-12-12 13:49  M6b: claude reviews the new test (final say)
- 2026-12-12 13:49  M6b: codex first pass recommends CHANGES
- 2026-12-12 13:47  M6b: codex reviews the new test (first pass)
- 2026-12-12 13:47  M6b: test validation passed
- 2026-12-12 13:42  M6b: test-writer (claude) attempt 1
- 2026-12-12 13:42  M6b: SPEC says claude writes this test
- 2026-12-12 13:42  M6b: the test has no [M6b] checks yet - the test-writer goes first
- 2026-12-12 13:42  run started (M6b to M6b)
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
