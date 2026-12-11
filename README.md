# torch_tilt_four

Tilt Four: Connect Four where the board turns 90° every few plies. An AlphaZero-style agent learns it by self-play, and a static web page lets visitors play against it.

## Setup

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install -e .
```

## Referee

```
scripts/referee.sh M<n>
```
