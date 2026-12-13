"""Own unit test for `scripts/bench_selfplay.py` beyond the M15 grader.

R81(b): the bench draws each game's tilt interval from the full configured
`tilt_intervals`, one fresh `np.random.default_rng(seed)` per leaf batch. The
spy below consumes no randomness, so the bench's rng advances only through
its own per-game `rng.choice` draws: the recorded `rules[2]` sequence must
equal successive draws from an independently seeded generator.
"""

import numpy as np

from scripts import bench_selfplay


def test_bench_draws_one_interval_per_game_from_the_configured_set(monkeypatch):
    cfg = {
        "run": "bench_intervals",
        "rows": 7,
        "cols": 7,
        "tilt_intervals": [3, 4, 5],
        "blocks": 1,
        "channels": 4,
        "sims_selfplay": 1,
        "seed": 5,
    }
    recorded = []

    def spy(evaluator, rules, run_cfg, rng):
        recorded.append(tuple(rules))
        return {"z": np.zeros(2, dtype=np.int8)}, None

    monkeypatch.setattr(bench_selfplay, "play_game", spy)
    games = 5
    rows = bench_selfplay.bench(cfg, games, [1, 8])
    assert len(rows) == 2
    assert all(r["games"] == games for r in rows)
    assert all(r["positions"] == 2 * games for r in rows)

    # The spy consumes no randomness, so within each leaf batch the bench's
    # rng advances only by its own interval draws: successive
    # default_rng(seed).choice([3, 4, 5]) draws, and the rng is fresh again
    # for the next batch.
    expected_rng = np.random.default_rng(cfg["seed"])
    expected = [int(expected_rng.choice([3, 4, 5])) for _ in range(games)]
    assert [rules[2] for rules in recorded] == expected * 2
    assert all(rules[:2] == (7, 7) for rules in recorded)
    assert {rules[2] for rules in recorded} <= {3, 4, 5}