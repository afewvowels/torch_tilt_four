# PROMISES.md
Work pushed to a later milestone, so nobody forgets it. The orchestrator copies the entries due by the current
milestone into BRIEF.md, and reviewers treat an open entry that is due as a blocking item.

Rules:
- Anyone who defers something adds a line: `- [ ] M<n>: what to do (from R12 / M3)`. M<n> = the milestone it's due in.
- `- [ ] M<n> (tests): ...` is for M<n>'s test-writer (checks to add), not the implementer, and never blocks a code review.
- Tick it `- [x]` when it's done. Never delete or reword someone else's line.

