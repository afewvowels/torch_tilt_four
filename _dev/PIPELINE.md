# PIPELINE.md
Written by the orchestrator. Don't edit by hand.

**Mod:** torch_tilt_four  
**Status:** paused: M2: the test-writer and codex couldn't produce a valid test. Last problems: The test reviewer asked for changes (this list is final):
$ claude -p --max-turns 60 --allowedTools Read,Grep,Glob,Edit(_dev/REVIEW.md),Edit(//home/keith/ai-pro...

The test itself is fine, but item 3 is still not done, so this goes back to the test-writer.

1. **Item 1, the `augment_mirror` snapsho. Needs you; resume with --retry.  
**Updated:** 2026-12-11 14:05

To pause: `touch /home/user/projects/projects/torch_tilt_four/_dev/PAUSE`. To resume: delete it and run `python3 /home/keith/ai-projects/orchestrator/orchestrate.py run torch_tilt_four`.

| Milestone | Phase | Attempts | Review rounds | Escalations | Last ftest |
|---|---|---|---|---|---|
| M0 Project skeleton, config, storage helper | done | 3 | 2 | 1 | RESULT: M0 PASSED (83 passed; node 1 passed) |
| M1 Rules · impl: junior · tests: claude | done | 1 | 1 | 0 | RESULT: M1 PASSED (224 passed; node 1 passed) |
| M2 Encoding, legal mask and mirroring · imp | write_test | 0 | 0 | 0 |  |
| M3 Exact solver for tiny boards · impl: jun | implement | 0 | 0 | 0 |  |
| M4a Rules fixtures (games, settle, encode) · | implement | 0 | 0 | 0 |  |
| M4b JS rules port · impl: junior · tests: ju | implement | 0 | 0 | 0 |  |
| M5a Pons wrapper and position sampler · impl | implement | 0 | 0 | 0 |  |
| M5b Label the 6×7 held-out set with Pons · i | implement | 0 | 0 | 0 |  |
| M6a Python serial MCTS and the search fixtur | implement | 0 | 0 | 0 |  |
| M6b Batched leaf evaluation with virtual los | implement | 0 | 0 | 0 |  |
| M7 JS MCTS · impl: junior · tests: junior | implement | 0 | 0 | 0 |  |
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
- 2026-12-11 14:05  PAUSED: M2: the test-writer and codex couldn't produce a valid test. Last problems: The test reviewer asked for changes (this list is final):
$ claude -p --max-turns 60 --allowedTools Read,Grep,Glob,Edit(_dev/REVIEW.md),Edit(//home/keith/ai-pro...

The test itself is fine, but item 3 is still not done, so this goes back to the test-writer.

1. **Item 1, the `augment_mirror` snapsho. Needs you; resume with --retry.
- 2026-12-11 14:05  M2: test review: CHANGES
- 2026-12-11 14:05  M2: claude reviews the new test
- 2026-12-11 14:05  M2: test validation passed
- 2026-12-11 14:04  M2: LANE: test_writer created `tests/milestones/test_M0.py`, which isn't allowed - removed it
- 2026-12-11 14:03  M2: test-writer (codex) attempt 4
- 2026-12-11 14:03  M2: test review: CHANGES
- 2026-12-11 14:03  M2: claude reviews the new test
- 2026-12-11 14:03  M2: test validation passed
- 2026-12-11 14:03  M2: LANE: test_writer created `tests/milestones/test_M0.py`, which isn't allowed - removed it
- 2026-12-11 14:02  M2: test-writer (codex) attempt 3
- 2026-12-11 14:02  M2: test-writer used 2 tries - escalating to codex
- 2026-12-11 14:02  M2: test review: CHANGES
- 2026-12-11 14:01  M2: claude reviews the new test (final say)
- 2026-12-11 14:01  M2: codex first pass recommends CHANGES
- 2026-12-11 14:01  M2: codex reviews the new test (first pass)
- 2026-12-11 14:01  M2: test validation passed
- 2026-12-11 14:01  M2: LANE: test_writer created `tests/milestones/test_M0.py`, which isn't allowed - removed it
- 2026-12-11 13:50  M2: test-writer (junior) attempt 2
- 2026-12-11 13:50  M2: test review: CHANGES
- 2026-12-11 13:50  M2: claude reviews the new test (final say)
- 2026-12-11 13:50  M2: codex first pass recommends CHANGES
- 2026-12-11 13:49  M2: codex reviews the new test (first pass)
- 2026-12-11 13:49  M2: test validation passed
- 2026-12-11 13:49  M2: LANE: test_writer created `tests/milestones/test_M0.py`, which isn't allowed - removed it
- 2026-12-11 13:31  M2: test-writer (junior) attempt 1
- 2026-12-11 13:31  M2: the test has no [M2] checks yet - the test-writer goes first
- 2026-12-11 13:31  run started (M2 to M2)
- 2026-12-11 13:30  M1: _dev compacted for the next milestone: REVIEW + STATUS 23 KB -> 9 KB (history in _dev/archive/)
- 2026-12-11 13:30  M1: VERDICT APPROVED
- 2026-12-11 13:29  M1: codex first pass recommends CHANGES
- 2026-12-11 13:27  M1: review round 1 by codex or gemini then claude
- 2026-12-11 13:27  M1: junior exited 0; orchestrator ftest -> RESULT: M1 PASSED (224 passed; node 1 passed)
- 2026-12-11 13:15  M1: junior attempt 1/3
- 2026-12-11 13:15  M1: test approved - the implementer starts
- 2026-12-11 13:15  M1: 2 test idea(s) from the review became promises for M2's test-writer
- 2026-12-11 13:14  M1: claude reviews the new test (final say)
- 2026-12-11 13:14  M1: codex first pass recommends CHANGES
- 2026-12-11 13:14  M1: codex reviews the new test (first pass)
- 2026-12-11 13:13  M1: test validation passed
- 2026-12-11 13:13  M1: LANE: test_writer created `tests/milestones/test_M0.py`, which isn't allowed - removed it
- 2026-12-11 13:12  M1: test-writer (claude) attempt 3
- 2026-12-11 13:12  M1: test review: CHANGES
- 2026-12-11 13:12  M1: claude reviews the new test (final say)
- 2026-12-11 13:12  M1: codex first pass recommends CHANGES
- 2026-12-11 13:11  M1: codex reviews the new test (first pass)
- 2026-12-11 13:11  M1: test validation passed
- 2026-12-11 13:11  M1: LANE: test_writer created `tests/milestones/test_M0.py`, which isn't allowed - removed it
- 2026-12-11 13:09  M1: test-writer (claude) attempt 2
- 2026-12-11 13:09  M1: SPEC says claude writes this test
- 2026-12-11 13:09  M1: test review: CHANGES
- 2026-12-11 13:09  M1: claude reviews the new test (final say)
- 2026-12-11 13:09  M1: codex first pass recommends CHANGES
- 2026-12-11 13:07  M1: codex reviews the new test (first pass)
- 2026-12-11 13:07  M1: its test was written but never approved - reviewing it before the build starts
- 2026-12-11 13:07  run started (M1 to M1)
- 2026-12-11 13:07  M1: --retry: counters reset, starting again with the junior
- 2026-12-11 11:13  PAUSED: M1: the test-writer and claude couldn't produce a valid test. Last problems: The test reviewer asked for changes (this list is final):
$ claude -p --max-turns 60 --allowedTools Read,Grep,Glob,Edit(_dev/REVIEW.md),Edit(//home/keith/ai-pro...

I'm asking for changes again. Items 1 and 2 from the last list are done. Item 3 was added but its fixture breaks SPEC, so the test is w. Needs you; resume with --retry.
- 2026-12-11 11:13  M1: test review: CHANGES
- 2026-12-11 11:13  M1: claude reviews the new test (final say)
- 2026-12-11 11:13  M1: codex first pass recommends CHANGES
- 2026-12-11 11:11  M1: codex reviews the new test (first pass)
- 2026-12-11 11:11  M1: test validation passed
- 2026-12-11 11:10  M1: test-writer (claude) attempt 2
- 2026-12-11 11:10  M1: test review: CHANGES
- 2026-12-11 11:09  M1: claude reviews the new test (final say)
- 2026-12-11 11:09  M1: codex first pass recommends CHANGES
- 2026-12-11 11:08  M1: codex reviews the new test (first pass)
- 2026-12-11 11:08  M1: test validation passed
- 2026-12-11 11:03  M1: test-writer (claude) attempt 1
- 2026-12-11 11:03  M1: SPEC says claude writes this test
- 2026-12-11 11:03  M1: the test has no [M1] checks yet - the test-writer goes first
- 2026-12-11 11:03  run started (M1 to M1)
- 2026-12-11 11:02  M0: _dev compacted for the next milestone: REVIEW + STATUS 15 KB -> 14 KB (history in _dev/archive/)
- 2026-12-11 11:02  M0: VERDICT APPROVED
- 2026-12-11 11:02  M0: codex first pass recommends CHANGES
- 2026-12-11 11:01  M0: review round 2 by codex or gemini then claude
- 2026-12-11 11:01  M0: codex exited 0; orchestrator ftest -> RESULT: M0 PASSED (83 passed; node 1 passed)
- 2026-12-11 11:01  M0: LANE: escalation changed `/home/keith/ai-projects/projects/torch_tilt_four/tests/milestones/test_M0.py` - restored it (tests and WORKFLOW are read only)
- 2026-12-11 10:59  M0: codex fixes review items (fix 1)
