"""M11 network acceptance checks and experiment regressions due by M11."""

import io
import json
import math
import sys
from pathlib import Path

import pytest
import torch

from tiltaz import experiment, runio
from tiltaz.config import load_config, validate_config
from tiltaz.game import TiltState
from tiltaz.mcts import MCTS, NetEvaluator, SearchResult

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def device():
    threads = torch.get_num_threads()
    torch.set_num_threads(1)
    torch.manual_seed(11)
    try:
        yield "cuda" if torch.cuda.is_available() else "cpu"
    finally:
        torch.set_num_threads(threads)


def test_same_network_handles_all_three_board_shapes_with_bounded_values(device):
    from tiltaz.model import TiltNet

    net = TiltNet().to(device).eval()
    with torch.no_grad():
        for batch, rows, cols in [(2, 6, 7), (3, 7, 7), (4, 4, 4)]:
            logits, values = net(torch.randn(batch, 4, rows, cols, device=device))
            assert logits.shape == (batch, cols)
            assert values.shape == (batch, 1)
            scores = [score for [score] in values.tolist()]
            assert all(-1 <= score <= 1 for score in scores)
            assert len(set(scores)) > 1
            assert all(len(set(row)) > 1 for row in logits.tolist())

        # Random initialization alone could keep a missing tanh within bounds.
        value_output = next(
            layer for layer in net.modules()
            if isinstance(layer, torch.nn.Linear) and layer.out_features == 1
        )
        raw_values = [-3, -0.5, 0.5, 3]
        value_output.register_forward_hook(
            lambda _layer, _inputs, output: output.new_tensor([[v] for v in raw_values]),
        )
        _, values = net(torch.randn(4, 4, 4, 4, device=device))
        assert [score for [score] in values.tolist()] == pytest.approx(
            [math.tanh(v) for v in raw_values],
        )


def test_default_and_tiny_nets_fit_parameter_budgets_and_use_configured_depth_and_width():
    from tiltaz.model import TiltNet, make_net

    def count(net):
        return sum(parameter.numel() for parameter in net.parameters())

    tiny_cfg = load_config(ROOT / "configs" / "tilt_4x4.toml")
    default, tiny = count(TiltNet()), count(make_net(tiny_cfg))
    # The two 3x3 kernels per block alone give a lower bound, irrespective of bias.
    assert 6 * 2 * 9 * 64**2 < default < 600_000
    assert 2 * 2 * 9 * 32**2 < tiny < 60_000
    shallower = count(make_net({**tiny_cfg, "blocks": 1}))
    narrower = count(make_net({**tiny_cfg, "channels": 16}))
    assert tiny - shallower >= 2 * 9 * 32**2
    assert 0 < narrower < tiny


@pytest.mark.parametrize("with_ledger", [False, True], ids=["empty-ledger", "given-ledger"])
def test_checkpoint_preserves_weights_metadata_and_outputs_without_temp_files(
    tmp_path, device, with_ledger,
):
    from tiltaz.model import load_net, make_net, save_checkpoint

    cfg = validate_config({
        "run": "m11-test", "rows": 5, "cols": 5, "tilt_intervals": [2, 5],
        "blocks": 2, "channels": 8,
    })
    net = make_net(cfg).to(device)
    optimizer = torch.optim.SGD(net.parameters(), lr=0.037, momentum=0.8)
    path = tmp_path / "network.pt"
    ledger = {
        "shards": ["worker_z", "worker_a"],
        "rejected": ["worker_b"],
        "games_ingested": 13,
    }
    x = torch.randn(2, 4, 5, 5, device=device)
    with torch.no_grad():
        net.train()(x)  # Exercise persistence of batch-norm buffers as well as weights.
        expected_outputs = net.eval()(x)

    kwargs = {"ledger": ledger} if with_ledger else {}
    save_checkpoint(path, net, optimizer, 23, cfg, **kwargs)
    assert path.is_file()
    assert not list(tmp_path.rglob(".tmp_*"))
    if with_ledger:
        ledger["shards"].append("worker_later")
        ledger["games_ingested"] = 99

    restored, checkpoint = load_net(path, device)
    assert set(checkpoint) == {
        "model", "optimizer", "step", "config", "rows", "cols", "tilt_intervals", "ledger",
    }
    assert checkpoint["step"] == 23
    assert checkpoint["config"] == cfg
    assert (checkpoint["rows"], checkpoint["cols"], checkpoint["tilt_intervals"]) == (5, 5, [2, 5])
    assert checkpoint["ledger"] == (
        {"shards": ["worker_z", "worker_a"], "rejected": ["worker_b"], "games_ingested": 13}
        if with_ledger else {"shards": [], "rejected": [], "games_ingested": 0}
    )
    assert checkpoint["optimizer"] == optimizer.state_dict()
    assert not restored.training
    torch.testing.assert_close(restored.state_dict(), net.state_dict(), rtol=0, atol=0)
    with torch.no_grad():
        torch.testing.assert_close(restored(x), expected_outputs, rtol=0, atol=0)


@pytest.mark.parametrize("interval", [0, 3], ids=["tilt-off", "tilt-on"])
def test_untrained_net_evaluator_normalizes_only_legal_columns_for_either_seat(device, interval):
    from tiltaz.model import TiltNet

    p1 = TiltState.from_board(4, 4, interval, [
        [1, 0, 0, 0],
        [-1, 0, 0, 0],
        [1, 0, 0, 0],
        [-1, 0, 0, 0],
    ])
    p2 = TiltState.from_board(4, 4, interval, [
        [0, 0, 0, 1],
        [0, 0, 0, -1],
        [0, 0, 0, 1],
        [0, 1, 0, -1],
    ])
    assert [p1.to_move, p2.to_move] == [1, -1]
    evaluator = NetEvaluator(TiltNet(blocks=2, channels=16), device=device)
    priors, _ = evaluator.evaluate([p1, p2])
    assert priors.shape == (2, 4)
    for row, full in zip(priors.tolist(), [0, 3]):
        assert row[full] == 0
        assert all(p > 0 for col, p in enumerate(row) if col != full)
        assert sum(row) == pytest.approx(1)


def test_aware_player_is_match_player_a_and_scores_follow_its_seat(monkeypatch):
    calls = []

    def match(a, b, rules, openings, seed, jobs=1):
        calls.append((a.blind, b.blind))
        return {"records": [{"outcome": winner} for winner in [1, 1, 0, -1]]}

    monkeypatch.setattr(experiment, "run_match", match)
    assert experiment.aware_vs_blind(4, 3, 2, 2, 7) == {
        "interval": 3, "games": 4, "aware_score": 0.625,
        "aware_as_p1_score": 0.75, "aware_as_p2_score": 0.5,
    }
    assert calls == [(False, True)]


def test_sweep_divides_each_tilt_outcome_by_all_games(monkeypatch):
    def match(a, b, rules, openings, seed, jobs=1):
        flags = [True, True, True, False] if rules[2] else [False] * 4
        return {"records": [
            {"outcome": winner, "tilt_trigger": trigger, "decided_by_tilt": tilted,
             "moves": [0] * plies}
            for winner, trigger, tilted, plies in zip(
                [1, -1, 0, 1], [1, 1, -1, 0], flags, [8, 10, 12, 14],
            )
        ]}

    monkeypatch.setattr(experiment, "run_match", match)
    rates = {"games": 4, "p1_win": 0.5, "p2_win": 0.25, "draw": 0.25, "mean_plies": 11}
    assert experiment.sweep(4, [3], 2, 2, 7) == [
        {"interval": 0, **rates, "decided_by_tilt": 0, "tilt_win_trigger": 0,
         "tilt_win_other": 0, "tilt_draw": 0},
        {"interval": 3, **rates, "decided_by_tilt": 0.75, "tilt_win_trigger": 0.25,
         "tilt_win_other": 0.25, "tilt_draw": 0.25},
    ]


def expected_experiment_row(command, interval, records):
    outcomes = [record["outcome"] for record in records]
    games = len(records)
    row = {"interval": interval, "games": games}
    if command == "blind":
        points = [{seat: 1, 0: 0.5, -seat: 0}[winner]
                  for seat, winner in zip([1, -1] * (games // 2), outcomes)]
        return {**row, "aware_score": sum(points) / games,
                "aware_as_p1_score": sum(points[::2]) / (games // 2),
                "aware_as_p2_score": sum(points[1::2]) / (games // 2)}

    tilted = [(r["outcome"], r["tilt_trigger"]) for r in records if r["decided_by_tilt"]]
    return {
        **row, "p1_win": outcomes.count(1) / games, "p2_win": outcomes.count(-1) / games,
        "draw": outcomes.count(0) / games,
        "mean_plies": sum(len(r["moves"]) for r in records) / games,
        "decided_by_tilt": len(tilted) / games,
        "tilt_win_trigger": sum(winner == trigger for winner, trigger in tilted) / games,
        "tilt_win_other": sum(winner == -trigger for winner, trigger in tilted) / games,
        "tilt_draw": sum(winner == 0 for winner, _ in tilted) / games,
    }


@pytest.mark.parametrize(("command", "intervals"), [("sweep", [0, 4, 2]), ("blind", [4, 2])])
def test_experiment_cli_passes_jobs_and_writes_ordered_markdown_and_atomic_json(
    command, intervals, tmp_path, monkeypatch, capsys,
):
    real_match, real_write = experiment.run_match, runio.atomic_write_json
    matches, writes = [], []

    def match(a, b, rules, openings, seed, jobs=1):
        result = real_match(a, b, rules, openings, seed, jobs=jobs)
        matches.append((rules[2], jobs, result["records"]))
        return result

    def write(path, rows):
        writes.append((Path(path), rows))
        real_write(path, rows)

    monkeypatch.setattr(experiment, "run_match", match)
    monkeypatch.setattr(runio, "atomic_write_json", write)
    documents = []
    for jobs in (1, 2):
        matches.clear()
        writes.clear()
        out = tmp_path / f"{command}-{jobs}.json"
        experiment.main([
            command, "--size", "4", "--intervals", "4,2", "--sims", "2",
            "--openings", "2", "--seed", "7", "--jobs", str(jobs), "--out", str(out),
        ])
        assert [(interval, used_jobs) for interval, used_jobs, _ in matches] == [
            (interval, jobs) for interval in intervals
        ]
        rows = [expected_experiment_row(command, interval, records)
                for interval, _, records in matches]
        assert writes == [(out, rows)]
        document = json.loads(out.read_text(encoding="utf-8"))
        assert document == rows
        documents.append(document)

        lines = [line.strip().strip("|").split("|")
                 for line in capsys.readouterr().out.splitlines() if line.strip().startswith("|")]
        header, separator, *body = [[cell.strip() for cell in line] for line in lines]
        assert header == list(rows[0])
        assert len(separator) == len(header)
        assert all(cell.strip(":-") == "" and "-" in cell for cell in separator)
        assert len(body) == len(rows)
        for cells, row in zip(body, rows):
            assert [float(cell) for cell in cells] == pytest.approx(
                list(row.values()), abs=0.0051,
            )

    assert documents[0] == documents[1]


@pytest.mark.parametrize(("size", "direction", "bottom"), [
    (4, "cw", ". X . ."),
    (5, "ccw", ". . . X ."),
])
def test_play_cli_prints_exact_board_rows_with_ai_opening_before_human_two_prompt(
    size, direction, bottom, monkeypatch, capsys,
):
    searches, before_prompts = [], []

    def search(self, state, sims):
        searches.append((list(state.moves), state.to_move, sims))
        visits = [0, sims] + [0] * (size - 2)
        return SearchResult(visits=visits, q=0.0, priors=[0] * size)

    class QuitAtFirstPrompt(io.StringIO):
        def readline(self, *args, **kwargs):
            before_prompts.append(capsys.readouterr().out)
            return super().readline(*args, **kwargs)

    monkeypatch.setattr(MCTS, "search", search)
    monkeypatch.setattr(sys, "stdin", QuitAtFirstPrompt("q\n"))
    experiment.main([
        "play", "--size", str(size), "--interval", "4", "--dir", direction,
        "--sims", "3", "--human", "2",
    ])
    assert searches == [([], 1, 3)]
    assert len(before_prompts) == 1
    lines = before_prompts[0].splitlines()
    header = " ".join(str(column) for column in range(1, size + 1))
    first_row = lines.index(header) + 1
    assert lines[first_row:first_row + size] == [" ".join("." * size)] * (size - 1) + [bottom]


def test_text_board_uses_one_space_between_cells_and_both_player_glyphs(monkeypatch):
    def search(self, state, sims):
        return SearchResult(visits=[0, 0, 0, sims], q=0.0, priors=[0] * 4)

    printed = []
    inputs = iter(["1", "q"])
    monkeypatch.setattr(MCTS, "search", search)
    experiment.play_cli(4, 0, sims=2, input_fn=lambda _: next(inputs), print_fn=printed.append)
    boards = [
        printed[index + 1:index + 5]
        for index, line in enumerate(printed) if line == "1 2 3 4"
    ]
    assert boards == [
        [". . . ."] * 4,
        [". . . ."] * 3 + ["X . . O"],
    ]
