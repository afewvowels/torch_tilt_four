# M10: Tilt interval experiment

Board 7×7, rollout MCTS at 200 sims, 24 openings × both seats = 48 games per interval, seed 0.
Run on the Beelink (Intel N95), `--jobs 3`. With 48 games, each rate is roughly ±0.07.

## Self-play sweep (`docs/experiment_sweep.json`)

| interval | games | p1_win | p2_win | draw | mean_plies | decided_by_tilt | tilt_win_trigger | tilt_win_other | tilt_draw |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 48 | 0.562 | 0.396 | 0.042 | 34.90 | 0.000 | 0.000 | 0.000 | 0.000 |
| 2 | 48 | 0.375 | 0.562 | 0.062 | 15.31 | 0.312 | 0.229 | 0.021 | 0.062 |
| 3 | 48 | 0.708 | 0.271 | 0.021 | 13.44 | 0.292 | 0.271 | 0.000 | 0.021 |
| 4 | 48 | 0.562 | 0.375 | 0.062 | 16.94 | 0.167 | 0.104 | 0.000 | 0.062 |
| 5 | 48 | 0.500 | 0.396 | 0.104 | 17.04 | 0.292 | 0.188 | 0.000 | 0.104 |
| 6 | 48 | 0.417 | 0.500 | 0.083 | 20.50 | 0.271 | 0.188 | 0.000 | 0.083 |
| 8 | 48 | 0.479 | 0.396 | 0.125 | 20.33 | 0.292 | 0.146 | 0.021 | 0.125 |

## Aware vs blind (`docs/experiment_blind.json`)

| interval | games | aware_score | aware_as_p1_score | aware_as_p2_score |
|---|---|---|---|---|
| 2 | 48 | 0.781 | 0.792 | 0.771 |
| 3 | 48 | 0.885 | 0.917 | 0.854 |
| 4 | 48 | 0.958 | 0.958 | 0.958 |
| 5 | 48 | 0.854 | 1.000 | 0.708 |
| 6 | 48 | 0.885 | 0.979 | 0.792 |
| 8 | 48 | 0.823 | 0.917 | 0.729 |

## Reading the tables

- Every interval passes the aware ≥ 0.65 bar, so knowing about tilts always pays off.
- **3 is out:** P1 wins 71% vs 27%.
- **2** is fair-ish but frantic (about 15 plies a game).
- **8** has the most draws (12.5%).
- Tilt shortens games a lot: about 35 plies with no tilt vs 17–20 with it.
- **Shortlist: 4, 5, 6.**
  - 5 and 6 are the most balanced between seats, with tilts deciding about 27–29% of games.
  - 4 rewards tilt awareness most (0.96), but tilts decide fewer games (17%), and P1 keeps its no-tilt edge.

## Play notes (`play --size 7 --sims 400`)

| interval | game | seat / dir | result | notes |
|---|---|---|---|---|
| 4 | 1 | P1, cw | <win/loss/draw> | <were tilts predictable? could you use them?> |
| 4 | 2 | P2 (`--human 2`), cw | | |
| 4 | 3 | P1, ccw (`--dir ccw`) | | |
| 5 | 1 | P1, cw | | |
| 5 | 2 | P2, cw | | |
| 5 | 3 | P1, ccw | | |
| 6 | 1 | P1, cw | | |
| 6 | 2 | P2, cw | | |
| 6 | 3 | P1, ccw | | |

4 feels very fast with the rotations. I'd have to play several hours to get familiar with the rotation mechanic and start winning matches regularly. The main thing I would note is that with a fixed rotation direction per game everything ends up in one corner or the other. So it leaves a big chunk of the board open every few rounds.

## Choice

Default **<6>**, offered set **<4, 6, 8>**, because anything faster and the only plays on the low side of the board are on the first lowest row and its difficult to get more complicated or higher row plays established.

default_interval = 4
intervals = [4, 6, 8]
