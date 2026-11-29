from __future__ import annotations

import torch
import torch.nn.functional as F
from torch import nn


class AttentionPool(nn.Module):
    def __init__(self, dim: int) -> None:
        super().__init__()
        self.score = nn.Sequential(nn.Linear(dim, dim), nn.Tanh(), nn.Linear(dim, 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        w = torch.softmax(self.score(x), dim=1)
        return (x * w).sum(dim=1)


class FeatureTransformer(nn.Module):
    """Temporal Transformer over precomputed ResNet18 frame features."""

    def __init__(
        self,
        num_classes: int,
        in_dim: int = 512,
        num_frames: int = 16,
        dim: int = 256,
        depth: int = 3,
        heads: int = 8,
        ff_dim: int = 512,
        dropout: float = 0.2,
        max_frames: int = 32,
    ) -> None:
        super().__init__()
        self.proj = nn.Sequential(
            nn.Linear(in_dim, dim),
            nn.LayerNorm(dim),
            nn.GELU(),
            nn.Dropout(dropout),
        )
        self.pos = nn.Parameter(torch.zeros(1, max_frames, dim))
        nn.init.trunc_normal_(self.pos, std=0.02)

        layer = nn.TransformerEncoderLayer(
            d_model=dim,
            nhead=heads,
            dim_feedforward=ff_dim,
            dropout=dropout,
            activation="gelu",
            batch_first=True,
            norm_first=True,
        )
        self.encoder = nn.TransformerEncoder(layer, num_layers=depth)
        self.norm = nn.LayerNorm(dim)
        self.pool = AttentionPool(dim)
        self.head = nn.Linear(dim, num_classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        b, t, _ = x.shape
        h = self.proj(x)
        pos = self.pos
        if t != pos.shape[1]:
            pos = F.interpolate(
                pos.transpose(1, 2), size=t, mode="linear", align_corners=False
            ).transpose(1, 2)
        h = h + pos[:, :t]
        h = self.encoder(h)
        h = self.norm(h)
        h = self.pool(h)
        return self.head(h)
