"""Unit tests for tiltaz.model beyond the M11 grader: size invariance over the
whole legal board range, gradient flow, checkpoint/ledger semantics, the
runio write path and a NetEvaluator end-to-end search."""

import math
from pathlib import Path

import numpy as np
import pytest
import torch

from tiltaz import model, runio
from tiltaz.config import load_config, validate_config
from tiltaz.game import TiltState
from tiltaz.mcts import MCTS, NetEvaluator
from tiltaz.model import TiltNet, load_net, make_net, save_checkpoint

ROOT = Path(__file__).resolve().parents[1]


def _cfg(**over):
    base = {"run": "model-unit", "rows": 4, "cols": 4, "tilt_intervals": [0]}
    base.update(over)
    return validate_config(base)


def test_forward_is_size_invariant_over_the_whole_legal_range():
    torch.manual_seed(3)
    net = TiltNet(blocks=1, channels=8).eval()
    with torch.no_grad():
        for rows in range(4, 10):
            for cols in range(4, 10):
                logits, values = net(torch.randn(2, 4, rows, cols))
                assert logits.shape == (2, cols)
                assert values.shape == (2, 1)
                assert torch.all((values >= -1) & (values <= 1))


def test_values_stay_bounded_for_extreme_inputs():
    torch.manual_seed(4)
    net = TiltNet(blocks=1, channels=8).eval()
    with torch.no_grad():
        _, values = net(torch.randn(3, 4, 4, 4) * 1000.0)
        assert torch.all((values >= -1) & (values <= 1))
        assert torch.all(torch.isfinite(values))


def test_make_net_uses_configured_depth_and_width():
    cfg = _cfg(blocks=3, channels=12)
    net = make_net(cfg)
    assert isinstance(net, TiltNet)
    assert len(net.blocks) == 3
    assert net.stem[0].in_channels == 4 and net.stem[0].out_channels == 12
    assert net.policy_conv.in_channels == 12 and net.policy_conv.out_channels == 2
    assert net.value_head[0].in_features == 12


def test_value_head_applies_tanh_after_the_final_linear():
    torch.manual_seed(5)
    net = TiltNet(blocks=1, channels=8).eval()
    final_linear = next(
        layer for layer in net.modules()
        if isinstance(layer, torch.nn.Linear) and layer.out_features == 1
    )
    raw = [-4.0, -0.25, 0.25, 4.0]
    final_linear.register_forward_hook(
        lambda _layer, _inputs, output: output.new_tensor([[v] for v in raw]),
    )
    with torch.no_grad():
        _, values = net(torch.randn(4, 4, 4, 4))
    assert [v for [v] in values.tolist()] == pytest.approx(
        [math.tanh(v) for v in raw], rel=1e-6,
    )


def test_gradients_reach_every_parameter():
    torch.manual_seed(6)
    net = TiltNet(blocks=2, channels=8)
    x = torch.randn(2, 4, 5, 5)
    policy, value = net(x)
    (policy.sum() + value.sum()).backward()
    for name, p in net.named_parameters():
        assert p.grad is not None, f"no gradient reached {name}"
        assert torch.isfinite(p.grad).all()


def test_parameter_budgets_default_and_tiny():
    default = sum(p.numel() for p in TiltNet().parameters())
    tiny_cfg = load_config(ROOT / "configs" / "tilt_4x4.toml")
    tiny = sum(p.numel() for p in make_net(tiny_cfg).parameters())
    assert default < 600_000
    assert tiny < 60_000


def test_checkpoint_roundtrip_weights_buffers_metadata_and_no_temp_files(tmp_path):
    torch.manual_seed(7)
    cfg = _cfg(rows=6, cols=7, tilt_intervals=[0], blocks=2, channels=8)
    net = make_net(cfg)
    optimizer = torch.optim.Adam(net.parameters(), lr=1e-3, weight_decay=1e-4)
    # Train-mode forward so BatchNorm buffers differ from their initial values.
    net.train()(torch.randn(2, 4, 6, 7))
    net.eval()
    path = tmp_path / "nested" / "ckpt.pt"
    path.parent.mkdir(parents=True)
    save_checkpoint(path, net, optimizer, 42, cfg)
    assert path.is_file()
    assert not list(tmp_path.rglob(".tmp_*"))

    restored, ckpt = load_net(path)
    assert set(ckpt) == {
        "model", "optimizer", "step", "config", "rows", "cols",
        "tilt_intervals", "ledger",
    }
    assert ckpt["step"] == 42
    assert ckpt["config"] == cfg
    assert (ckpt["rows"], ckpt["cols"], ckpt["tilt_intervals"]) == (6, 7, [0])
    assert ckpt["ledger"] == {"shards": [], "rejected": [], "games_ingested": 0}
    assert ckpt["optimizer"] == optimizer.state_dict()
    assert not restored.training
    torch.testing.assert_close(restored.state_dict(), net.state_dict(), rtol=0, atol=0)
    x = torch.randn(3, 4, 6, 7)
    with torch.no_grad():
        torch.testing.assert_close(restored(x), net(x), rtol=0, atol=0)


def test_checkpoint_ledger_is_a_copy_and_survives_later_mutation(tmp_path):
    torch.manual_seed(8)
    cfg = _cfg(blocks=1, channels=4)
    net = make_net(cfg)
    optimizer = torch.optim.SGD(net.parameters(), lr=0.01)
    ledger = {"shards": ["w_a", "w_b"], "rejected": ["w_c"], "games_ingested": 7}
    path = tmp_path / "ckpt.pt"
    save_checkpoint(path, net, optimizer, 1, cfg, ledger=ledger)
    ledger["shards"].append("w_late")
    ledger["rejected"].clear()
    ledger["games_ingested"] = 999
    _, ckpt = load_net(path)
    assert ckpt["ledger"] == {
        "shards": ["w_a", "w_b"], "rejected": ["w_c"], "games_ingested": 7,
    }


def test_save_checkpoint_writes_through_runio_atomic_write_bytes(monkeypatch, tmp_path):
    torch.manual_seed(9)
    cfg = _cfg(blocks=1, channels=4)
    net = make_net(cfg)
    optimizer = torch.optim.SGD(net.parameters(), lr=0.01)
    seen = []
    real = runio.atomic_write_bytes

    def spy(path, data):
        seen.append((Path(path), data))
        real(path, data)

    monkeypatch.setattr(runio, "atomic_write_bytes", spy)
    target = tmp_path / "ckpt.pt"
    save_checkpoint(target, net, optimizer, 3, cfg)
    assert len(seen) == 1
    wrote, data = seen[0]
    assert wrote == target
    assert isinstance(data, bytes)
    reloaded = torch.load(wrote, map_location="cpu", weights_only=True)
    assert reloaded["step"] == 3
    assert target.is_file()


def test_load_net_moves_to_the_requested_device(tmp_path):
    torch.manual_seed(10)
    cfg = _cfg(blocks=1, channels=4)
    net = make_net(cfg)
    optimizer = torch.optim.SGD(net.parameters(), lr=0.01)
    path = tmp_path / "ckpt.pt"
    save_checkpoint(path, net, optimizer, 0, cfg)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    restored, _ = load_net(path, device)
    assert next(restored.parameters()).device.type == torch.device(device).type
    with torch.no_grad():
        logits, values = restored(torch.randn(2, 4, 4, 4, device=device))
    assert logits.shape == (2, 4) and values.shape == (2, 1)


def test_net_evaluator_drives_a_search_on_a_real_tilt_net():
    torch.manual_seed(11)
    net = TiltNet(blocks=1, channels=8)
    evaluator = NetEvaluator(net)
    state = TiltState.from_moves(4, 4, 3, [1, 2, 1])
    result = MCTS(evaluator).search(state, 16)
    assert result.visits.sum() == 16
    assert -1 <= result.q <= 1
    assert all(p >= 0 for p in result.priors)
    # A terminal state must be rejected by the search, not evaluated.
    done = TiltState.from_moves(4, 4, 0, [0, 1, 0, 1, 0, 1, 0])
    assert done.is_terminal()
    with pytest.raises(ValueError):
        MCTS(evaluator).search(done, 4)