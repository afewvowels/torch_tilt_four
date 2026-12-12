"""The policy/value network and checkpoint IO (SPEC M11; port of Hex M7).

`TiltNet` is a small residual conv net with a column policy head and a tanh
value head. No layer depends on `rows` or `cols`: every conv keeps the spatial
shape, the policy head pools the mean and the max over rows into per-column
features, and both heads read the trunk globally, so one set of weights serves
any board size in [4, 9] x [4, 9].

`save_checkpoint` is the only checkpoint writer (SPEC §2.5): it serialises the
{"model", "optimizer", "step", "config", "rows", "cols", "tilt_intervals",
"ledger"} dict with torch.save into a BytesIO and writes it through
`runio.atomic_write_bytes` (module-style call, so tests can patch tiltaz.runio).
`load_net` rebuilds the net from the stored config, loads the weights, sets
eval() and returns (net, ckpt_dict).

Checkpoint data contains tensors and primitive values. load_net uses PyTorch's
restricted weights-only loader, including for checkpoints fetched from a hub.
"""

from __future__ import annotations

import io

import torch
from torch import nn

from tiltaz import runio


class _ResidualBlock(nn.Module):
    """conv3x3-BN-ReLU-conv3x3-BN, add the input, ReLU (SPEC M11)."""

    def __init__(self, channels: int):
        super().__init__()
        self.conv1 = nn.Conv2d(channels, channels, 3, padding=1)
        self.bn1 = nn.BatchNorm2d(channels)
        self.conv2 = nn.Conv2d(channels, channels, 3, padding=1)
        self.bn2 = nn.BatchNorm2d(channels)

    def forward(self, x):
        out = torch.relu(self.bn1(self.conv1(x)))
        out = self.bn2(self.conv2(out))
        return torch.relu(out + x)


class TiltNet(nn.Module):
    """Residual policy/value net; board-size agnostic (SPEC M11).

    forward(x) with x [B, 4, rows, cols] (the §2.3 encoding) returns
    (policy_logits [B, cols], value [B, 1]). The policy head reduces the trunk
    to two channels with a 1x1 conv + BN + ReLU, then concatenates the mean and
    the max over rows into [B, 4, cols] and mixes them with a 1x1 Conv1d into
    one logit per column. The value is the side-to-move's estimate in [-1, 1]
    (tanh) from the global-average-pooled trunk.
    """

    def __init__(self, blocks: int = 6, channels: int = 64):
        super().__init__()
        self.stem = nn.Sequential(
            nn.Conv2d(4, channels, 3, padding=1),
            nn.BatchNorm2d(channels),
            nn.ReLU(),
        )
        self.blocks = nn.ModuleList(_ResidualBlock(channels) for _ in range(blocks))
        # Policy head: two channels per cell, then per-column row pooling.
        self.policy_conv = nn.Conv2d(channels, 2, 1)
        self.policy_bn = nn.BatchNorm2d(2)
        self.policy_mix = nn.Conv1d(4, 1, 1)
        # Value head on the same global-average-pooled trunk.
        self.value_head = nn.Sequential(
            nn.Linear(channels, 64),
            nn.ReLU(),
            nn.Linear(64, 1),
            nn.Tanh(),
        )

    def forward(self, x):
        x = self.stem(x)
        for block in self.blocks:
            x = block(x)
        # Policy: [B, 2, rows, cols] -> mean and max over rows -> [B, 4, cols].
        p = torch.relu(self.policy_bn(self.policy_conv(x)))
        pooled = torch.cat([p.mean(dim=2), p.max(dim=2).values], dim=1)
        policy = self.policy_mix(pooled).flatten(1)  # [B, cols]
        # Value: global average pool -> [B, 1], tanh-bounded.
        value = self.value_head(x.mean(dim=(2, 3)))
        return policy, value


def make_net(cfg) -> TiltNet:
    """Build a TiltNet from a validated config (uses blocks and channels)."""
    return TiltNet(blocks=cfg["blocks"], channels=cfg["channels"])


def save_checkpoint(path, net, optimizer, step, cfg, *, ledger=None) -> None:
    """Write the §2.5 checkpoint dict atomically. The only checkpoint writer.

    `ledger=None` stores the empty ledger {"shards": [], "rejected": [],
    "games_ingested": 0} (standalone fixture checkpoints); otherwise the given
    dict is stored with its lists copied, so later mutation of the caller's
    ledger cannot reach the file. Serialised with torch.save into a BytesIO,
    then written through runio.atomic_write_bytes (module-style, §2.5) --
    exactly one atomic write, no .tmp_ files left behind.
    """
    if ledger is None:
        stored_ledger = {"shards": [], "rejected": [], "games_ingested": 0}
    else:
        stored_ledger = {
            key: (list(value) if isinstance(value, list) else value)
            for key, value in ledger.items()
        }
    ckpt = {
        "model": net.state_dict(),
        "optimizer": optimizer.state_dict(),
        "step": step,
        "config": cfg,
        "rows": cfg["rows"],
        "cols": cfg["cols"],
        "tilt_intervals": cfg["tilt_intervals"],
        "ledger": stored_ledger,
    }
    buf = io.BytesIO()
    torch.save(ckpt, buf)
    runio.atomic_write_bytes(path, buf.getvalue())


def load_net(path, device="cpu"):
    """Rebuild a net from a checkpoint; returns (net, ckpt_dict).

    The net is built from the stored config (same architecture that was saved),
    loaded with the stored weights (including BatchNorm running stats), moved
    to `device` and set to eval(). The raw checkpoint dict is returned too, so
    callers (M13's trainer resume) can read step/ledger/optimizer from it.
    """
    ckpt = torch.load(path, map_location=device, weights_only=True)
    cfg = ckpt["config"]
    net = TiltNet(blocks=cfg["blocks"], channels=cfg["channels"])
    net.load_state_dict(ckpt["model"])
    net.to(device)
    net.eval()
    return net, ckpt