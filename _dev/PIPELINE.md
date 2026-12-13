# PIPELINE.md
Written by the orchestrator. Don't edit by hand.

**Mod:** torch_tilt_four  
**Status:** running  
**Updated:** 2026-12-13 13:25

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
| M8 Rollouts, openings and matches · impl: j | done | 2 | 2 | 0 | RESULT: M8 PASSED (501 passed, 3 deselected; node 38 passed) |
| M9 Interval experiment tool · impl: junior  | done | 1 | 1 | 0 | RESULT: M9 PASSED (522 passed, 3 deselected; node 38 passed) |
| M10 Interval experiment and play check · imp | implement | 0 | 0 | 0 |  |
| M11 Network · impl: junior · tests: junior | done | 1 | 1 | 0 | RESULT: M11 PASSED (546 passed, 3 deselected; node 38 passed) |
| M12 Self-play and shards (single box) · impl | done | 1 | 1 | 0 | RESULT: M12 PASSED (652 passed, 3 deselected; node 38 passed) |
| M13 Trainer with exactly-once ingest and res | done | 1 | 1 | 0 | RESULT: M13 PASSED (695 passed, 3 deselected; node 38 passed) |
| M14 Held-out sets and accuracy · impl: junio | done | 1 | 1 | 0 | RESULT: M14 PASSED (727 passed, 3 deselected; node 38 passed) |
| M14b Generate the 4×5 held-out set · impl: ke | implement | 0 | 0 | 0 |  |
| M15 Local launcher and benchmark script (por | fix_review | 2 | 1 | 0 | RESULT: M15 PASSED (753 passed, 3 deselected; node 38 passed) |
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
- 2026-12-13 13:25  M15: junior exited 0; orchestrator ftest -> RESULT: M15 PASSED (753 passed, 3 deselected; node 38 passed)
- 2026-12-13 13:18  M15: junior attempt 2/3 (fixing review items)
- 2026-12-13 13:18  M15: VERDICT CHANGES
- 2026-12-13 13:12  M15: codex first pass recommends CHANGES
- 2026-12-13 13:09  M15: review round 1 by codex or gemini then claude
- 2026-12-13 13:09  M15: junior exited 0; orchestrator ftest -> RESULT: M15 PASSED (749 passed, 3 deselected; node 38 passed)
- 2026-12-13 12:20  M15: junior attempt 1/3
- 2026-12-13 12:20  M15: test approved - the implementer starts
- 2026-12-13 12:20  M15: 1 test idea(s) from the review became promises for M16's test-writer
- 2026-12-13 12:20  M15: claude reviews the new test
- 2026-12-13 12:19  M15: test validation passed
- 2026-12-13 12:19  M15: test-writer (codex) attempt 2
- 2026-12-13 12:19  M15: test review: CHANGES
- 2026-12-13 12:17  M15: claude reviews the new test
- 2026-12-13 12:17  M15: test validation passed
- 2026-12-13 12:14  M15: test-writer (codex) attempt 1
- 2026-12-13 12:14  M15: the test has no [M15] checks yet - the test-writer goes first
- 2026-12-13 12:14  run started (M15 to M15)
- 2026-12-12 23:55  M14: _dev compacted for the next milestone: REVIEW + STATUS 30 KB -> 21 KB (history in _dev/archive/)
- 2026-12-12 23:55  M14: VERDICT APPROVED
- 2026-12-12 23:50  M14: codex first pass recommends CHANGES
- 2026-12-12 23:48  M14: review round 1 by codex or gemini then claude
- 2026-12-12 23:48  M14: junior exited 0; orchestrator ftest -> RESULT: M14 PASSED (727 passed, 3 deselected; node 38 passed)
- 2026-12-12 23:32  M14: junior attempt 1/3
- 2026-12-12 23:32  M14: test approved - the implementer starts
- 2026-12-12 23:30  M14: claude reviews the new test
- 2026-12-12 23:30  M14: test validation passed
- 2026-12-12 23:27  M14: test-writer (codex) attempt 1
- 2026-12-12 23:27  M14: the test has no [M14] checks yet - the test-writer goes first
- 2026-12-12 23:27  run started (M14 to M14)
- 2026-12-12 23:26  M13: _dev compacted for the next milestone: REVIEW + STATUS 27 KB -> 18 KB (history in _dev/archive/)
- 2026-12-12 23:26  M13: VERDICT APPROVED
- 2026-12-12 23:21  M13: codex first pass recommends CHANGES
- 2026-12-12 23:19  M13: review round 1 by codex or gemini then claude
- 2026-12-12 23:19  M13: claude exited 0; orchestrator ftest -> RESULT: M13 PASSED (695 passed, 3 deselected; node 38 passed)
- 2026-12-12 23:13  M13: claude attempt 1/3
- 2026-12-12 23:13  M13: test approved - the implementer starts
- 2026-12-12 23:13  M13: 1 test idea(s) from the review became promises for M14's test-writer
- 2026-12-12 23:13  M13: claude reviews the new test (final say)
- 2026-12-12 23:13  M13: codex first pass recommends APPROVED
- 2026-12-12 23:12  M13: codex reviews the new test (first pass)
- 2026-12-12 23:12  M13: test validation passed
- 2026-12-12 23:10  M13: test-writer (claude) attempt 2
- 2026-12-12 23:10  M13: test review: CHANGES
- 2026-12-12 23:09  M13: claude reviews the new test (final say)
- 2026-12-12 23:09  M13: codex first pass recommends CHANGES
- 2026-12-12 23:08  M13: codex reviews the new test (first pass)
- 2026-12-12 23:08  M13: test validation passed
- 2026-12-12 23:01  M13: test-writer (claude) attempt 1
- 2026-12-12 23:01  M13: SPEC says claude writes this test
- 2026-12-12 23:01  M13: the test has no [M13] checks yet - the test-writer goes first
- 2026-12-12 23:01  run started (M13 to M13)
- 2026-12-12 23:00  M12: _dev compacted for the next milestone: REVIEW + STATUS 28 KB -> 18 KB (history in _dev/archive/)
- 2026-12-12 23:00  M12: VERDICT APPROVED
- 2026-12-12 22:57  M12: codex first pass recommends CHANGES
- 2026-12-12 22:55  M12: review round 1 by codex or gemini then claude
- 2026-12-12 22:55  M12: claude exited 0; orchestrator ftest -> RESULT: M12 PASSED (652 passed, 3 deselected; node 38 passed)
- 2026-12-12 22:48  M12: claude attempt 1/3
- 2026-12-12 22:48  M12: test approved - the implementer starts
- 2026-12-12 22:47  M12: claude reviews the new test (final say)
- 2026-12-12 22:47  M12: codex first pass recommends APPROVED
- 2026-12-12 22:47  M12: codex reviews the new test (first pass)
- 2026-12-12 22:47  M12: test validation passed
- 2026-12-12 22:45  M12: test-writer (claude) attempt 2
- 2026-12-12 22:45  M12: test review: CHANGES
- 2026-12-12 22:44  M12: claude reviews the new test (final say)
- 2026-12-12 22:44  M12: codex first pass recommends CHANGES
- 2026-12-12 22:42  M12: codex reviews the new test (first pass)
- 2026-12-12 22:42  M12: test validation passed
- 2026-12-12 22:32  M12: test-writer (claude) attempt 1
- 2026-12-12 22:32  M12: SPEC says claude writes this test
- 2026-12-12 22:32  M12: the test has no [M12] checks yet - the test-writer goes first
- 2026-12-12 22:32  run started (M12 to M12)
- 2026-12-12 22:32  M11: _dev compacted for the next milestone: REVIEW + STATUS 25 KB -> 17 KB (history in _dev/archive/)
- 2026-12-12 22:31  M11: VERDICT APPROVED
- 2026-12-12 22:31  M11: kept 1 open first-pass item(s) in REVIEW.md
- 2026-12-12 22:29  M11: codex first pass recommends CHANGES
- 2026-12-12 22:28  M11: review round 1 by codex or gemini then claude
- 2026-12-12 22:28  M11: junior exited 0; orchestrator ftest -> RESULT: M11 PASSED (546 passed, 3 deselected; node 38 passed)
- 2026-12-12 22:13  M11: junior attempt 1/3
