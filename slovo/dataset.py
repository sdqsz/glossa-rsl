from __future__ import annotations

import math
import random
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import Dataset

from .labels import load_manifest

NUM_JOINTS = 75


def _normalize_frame(points: np.ndarray) -> np.ndarray | None:
    """Normalize one frame around the shoulders.

    points: (75, 3) with x, y, confidence.  Returns a new array or None if
    there is nothing to normalize.
    """
    conf = points[:, 2]
    visible = conf > 0.1
    if visible.sum() < 2:
        return None

    ls, rs = points[11], points[12]
    shoulders_ok = conf[11] > 0.1 and conf[12] > 0.1
    angle = 0.0

    if shoulders_ok:
        mid = (ls[:2] + rs[:2]) * 0.5
        d = rs[:2] - ls[:2]
        scale = float(np.linalg.norm(d))
        if scale > 1e-3:
            angle = math.atan2(float(d[1]), float(d[0]))
        else:
            shoulders_ok = False

    if not shoulders_ok:
        pts = points[visible][:, :2]
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        mid = (lo + hi) * 0.5
        scale = float(max(hi - lo))

    if not math.isfinite(scale) or scale < 1e-3:
        return None

    c, s = math.cos(angle), math.sin(angle)
    # Rotate by -angle so that the shoulder line becomes horizontal.
    rot = np.array([[c, s], [-s, c]], dtype=np.float32)

    out = points.copy()
    xy = (out[:, :2] - mid) @ rot.T / scale
    out[:, :2] = xy
    out[~visible, :2] = 0.0
    np.clip(out[:, :2], -6.0, 6.0, out=out[:, :2])
    return out


def normalize_skeleton(kp: np.ndarray) -> np.ndarray:
    """(T, 75, 3) -> scale/translation/rotation normalized (T, 75, 3)."""
    kp = np.asarray(kp, dtype=np.float32)
    out = np.zeros_like(kp)
    for t in range(kp.shape[0]):
        norm = _normalize_frame(kp[t])
        if norm is not None:
            out[t] = norm
    return out


def temporal_resample(kp: np.ndarray, num_frames: int, train: bool, tta: int = -1) -> np.ndarray:
    """Take exactly `num_frames` frames from a clip.

    At train time a random 75-100% window is used (speed/phase augmentation);
    at validation time the whole clip is covered uniformly.  `tta=0/1/2`
    selects start/middle/end 80% windows for test-time augmentation.
    """
    n = kp.shape[0]
    if n == 0:
        return np.zeros((num_frames, NUM_JOINTS, 3), dtype=np.float32)

    if train and n > 4:
        frac = random.uniform(0.75, 1.0)
        window = max(2, int(round(n * frac)))
        start = random.randint(0, max(0, n - window))
        idx = np.linspace(start, start + window - 1, num_frames)
    elif tta >= 0 and n > num_frames:
        window = max(num_frames, int(round(n * 0.8)))
        start = int(round((n - window) * tta / 2))
        idx = np.linspace(start, start + window - 1, num_frames)
    else:
        idx = np.linspace(0, n - 1, num_frames)

    idx = np.clip(np.rint(idx).astype(np.int64), 0, n - 1)
    return kp[idx]


def augment_skeleton(kp: np.ndarray) -> np.ndarray:
    """Geometric + occlusion augmentation.  No horizontal flip: mirroring a
    sign changes its meaning and left/right hand roles."""
    kp = kp.copy()
    t = kp.shape[0]

    # small rotation / scale / shift
    angle = math.radians(random.uniform(-8.0, 8.0))
    scale = random.uniform(0.9, 1.1)
    shift = np.array(
        [random.uniform(-0.04, 0.04), random.uniform(-0.04, 0.04)], dtype=np.float32
    )
    c, s = math.cos(angle), math.sin(angle)
    rot = np.array([[c, -s], [s, c]], dtype=np.float32)

    visible = kp[:, :, 2] > 0
    kp[:, :, :2] = kp[:, :, :2] @ rot.T * scale + shift
    kp[:, :, :2] += (
        np.random.normal(0.0, 0.004, size=(t, NUM_JOINTS, 2)).astype(np.float32)
        * visible[..., None]
    )

    # drop a few frames (simulates missed detections)
    n_drop = max(1, int(round(0.08 * t)))
    for i in random.sample(range(t), n_drop):
        kp[i] = 0.0

    # occasionally drop one hand entirely
    if random.random() < 0.15:
        offset = 33 if random.random() < 0.5 else 54
        kp[:, offset : offset + 21] = 0.0

    return kp


class KeypointDataset(Dataset):
    def __init__(
        self,
        manifest: str | Path,
        kp_root: str | Path,
        num_frames: int = 32,
        train: bool = False,
        augment: bool = True,
        tta: int = -1,
    ) -> None:
        self.rows = load_manifest(Path(manifest))
        self.kp_root = Path(kp_root)
        self.num_frames = int(num_frames)
        self.train = bool(train)
        self.augment = bool(augment and train)
        self.tta = int(tta)

    def __len__(self) -> int:
        return len(self.rows)

    def _load(self, rel_path: str) -> np.ndarray:
        npz_path = self.kp_root / Path(rel_path).with_suffix(".npz")
        if not npz_path.exists():
            raise FileNotFoundError(
                f"keypoints not found: {npz_path}\n"
                "Run tools/extract_keypoints.py first (or use a smoke-test dataset)."
            )
        with np.load(npz_path) as data:
            return np.asarray(data["kp"], dtype=np.float32)

    def __getitem__(self, index: int):
        row = self.rows[index]
        kp = self._load(row["path"])
        kp = normalize_skeleton(kp)
        kp = temporal_resample(kp, self.num_frames, train=self.train, tta=self.tta)
        if self.augment:
            kp = augment_skeleton(kp)
        return torch.from_numpy(np.ascontiguousarray(kp)), int(row["label"])
