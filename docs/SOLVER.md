# Connect 4 solver (6×7 ground truth)

- Repo: https://github.com/PascalPons/connect4
- Commit: d6ba50d8aaf2308c769d9bf2abd42d90f34baf41
- Build: `git clone https://github.com/PascalPons/connect4 ~/tools/connect4 && cd ~/tools/connect4 && git checkout d6ba50d8aaf2308c769d9bf2abd42d90f34baf41 && make`
- No opening book: it runs from an empty temp folder, so no `7x6.book` is found.
- Licence: AGPL v3. A local tool only, never vendored into this repo or shipped.
- Conventions confirmed: digit 1 = our column 0; full columns score exactly -1000; positive = the side to move wins; an immediate win at ply p scores (43 - p) // 2.
- Labelling `tests/fixtures/c4_heldout.json` (1000 positions, seed 11) took about N minutes on the Beelink (N95).
