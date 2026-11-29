from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
from torch.utils.data import Dataset

from .labels import load_manifest


class RGBFeatureDataset(Dataset):
    def __init__(
        self,
        manifest: str | Path,
        features_root: str | Path,
        num_frames: int = 16,
        train: bool = False,
        tta: int = -1,
    ) -> None:
        self.rows = load_manifest(Path(manifest))
        self.features_root = Path(features_root)
        self.num_frames = int(num_frames)
        self.train = bool(train)
        self.tta = int(tta)

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int):
        row = self.rows[index]
        path = self.features_root / Path(row["path"]).with_suffix(".npy")
        x = np.load(path).astype(np.float32)  # (T, 512)
        n = x.shape[0]

        if self.train:
            idx = np.sort(np.random.choice(n, size=min(self.num_frames, n), replace=False))
            if len(idx) < self.num_frames:
                idx = np.resize(idx, self.num_frames)
        else:
            if self.tta >= 0 and n > self.num_frames:
                span = n - self.num_frames
                start = int(round(span * self.tta / 2))
                idx = np.arange(start, start + self.num_frames)
            else:
                idx = np.linspace(0, n - 1, self.num_frames).round().astype(int)

        x = x[idx]
        if self.train:
            x = x * np.random.uniform(0.98, 1.02)
            x = x + np.random.normal(0.0, 0.01, size=x.shape).astype(np.float32)
            x = x * (np.random.random(x.shape) > 0.05).astype(np.float32)

        return torch.from_numpy(np.ascontiguousarray(x)), int(row["label"])
