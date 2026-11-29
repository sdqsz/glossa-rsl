from __future__ import annotations

import torch
import torch.nn.functional as F
from torch import nn


class AttentionPool(nn.Module):
    def __init__(self, dim: int) -> None:
        super().__init__()
        self.score = nn.Sequential(
            nn.Linear(dim, dim),
            nn.Tanh(),
            nn.Linear(dim, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # x: (B, T, D)
        w = torch.softmax(self.score(x), dim=1)
        return (x * w).sum(dim=1)


class PoseTransformer(nn.Module):
    """Per-frame MLP + temporal Transformer + attention pooling.

    Input:  (B, T, 75, 3) normalized keypoints.
    Output: (B, num_classes) logits.
    """

    def __init__(
        self,
        num_classes: int,
        num_joints: int = 75,
        in_ch: int = 3,
        num_frames: int = 32,
        dim: int = 256,
        depth: int = 4,
        heads: int = 8,
        ff_dim: int = 512,
        dropout: float = 0.1,
        max_frames: int = 64,
    ) -> None:
        super().__init__()
        self.num_classes = num_classes
        self.num_frames = num_frames

        self.frame_encoder = nn.Sequential(
            nn.Linear(num_joints * in_ch, dim),
            nn.LayerNorm(dim),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(dim, dim),
            nn.GELU(),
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
        b, t, v, c = x.shape
        h = self.frame_encoder(x.reshape(b, t, v * c))

        if t == self.pos.shape[1]:
            pos = self.pos
        else:
            pos = F.interpolate(
                self.pos.transpose(1, 2),
                size=t,
                mode="linear",
                align_corners=False,
            ).transpose(1, 2)
        h = h + pos

        h = self.encoder(h)
        h = self.norm(h)
        h = self.pool(h)
        return self.head(h)


def count_parameters(model: nn.Module) -> int:
    return sum(p.numel() for p in model.parameters() if p.requires_grad)


def build_model(num_classes: int, num_frames: int = 32, **kwargs) -> PoseTransformer:
    return PoseTransformer(
        num_classes=num_classes,
        num_frames=num_frames,
        **kwargs,
    )
