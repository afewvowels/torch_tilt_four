# Self-play benchmark

Appended by `scripts/bench_selfplay.py`; rates are games per hour per core (one single-threaded worker).

## 2026-12-13T12:57:18 · factorio-server-0 · Intel(R) N95

- config: `configs/tilt_4x4.toml` (run tilt_4x4, 4x4, 2 blocks x 32 channels, sims_selfplay 64, tilt_intervals [3])
- machine: factorio-server-0, CPU: Intel(R) N95, 4 logical CPUs, torch 2.15.0+cpu, untrained net, 1 torch thread

| leaf batch | games | positions | seconds | games/hour/core |
|---:|---:|---:|---:|---:|
| 1 | 2 | 32 | 1.11 | 6486.4 |
| 4 | 2 | 32 | 0.62 | 11692.1 |
