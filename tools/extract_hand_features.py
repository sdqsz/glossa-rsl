"""Crop hand regions from cached frames and precompute ResNet18 features.

Output: hand_features/<split>/<video_id>.npy, float16 (T, 2, 512).
Background is removed, so the features are much less signer/room specific
than full-frame features.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset
from torchvision.models import ResNet18_Weights, resnet18

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from slovo.labels import load_manifest  # noqa: E402

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
CACHE_FRAMES = 24
SIZE = 80


def _bbox_from_keypoints(kp: np.ndarray) -> tuple[float, float, float, float] | None:
    pts = np.concatenate([kp[:, :24, :], kp[:, 33:, :]], axis=1).reshape(-1, 3)
    pts = pts[pts[:, 2] > 0.2]
    if len(pts) < 5:
        return None
    lo = pts[:, :2].min(axis=0)
    hi = pts[:, :2].max(axis=0)
    w, h = hi - lo
    if w < 0.05 or h < 0.05:
        return None
    cx, cy = (lo + hi) / 2
    side = max(w, h) * 1.25
    x0, y0 = max(0.0, cx - side / 2), max(0.0, cy - side / 2)
    x1, y1 = min(1.0, cx + side / 2), min(1.0, cy + side / 2)
    if x1 - x0 < 0.1 or y1 - y0 < 0.1:
        return None
    return x0, y0, x1, y1


def _to_frame(pts: np.ndarray, bbox: tuple[float, float, float, float]) -> np.ndarray:
    x0, y0, x1, y1 = bbox
    out = pts.copy()
    out[:, 0] = (pts[:, 0] - x0) / (x1 - x0) * 160.0
    out[:, 1] = (pts[:, 1] - y0) / (y1 - y0) * 160.0
    return out


def _crop_hand(frame: np.ndarray, pts: np.ndarray) -> np.ndarray:
    pts = pts[pts[:, 2] > 0.1]
    if len(pts) < 3:
        return np.zeros((SIZE, SIZE, 3), dtype=np.uint8)
    lo = pts[:, :2].min(axis=0)
    hi = pts[:, :2].max(axis=0)
    w, h = hi - lo
    side = max(w, h) * 1.6 + 6.0
    cx, cy = (lo + hi) / 2
    x0, y0 = int(cx - side / 2), int(cy - side / 2)
    x1, y1 = int(cx + side / 2), int(cy + side / 2)
    hgt, wid = frame.shape[:2]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(wid, x1), min(hgt, y1)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return np.zeros((SIZE, SIZE, 3), dtype=np.uint8)
    crop = frame[y0:y1, x0:x1]
    crop = cv2.resize(crop, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
    return crop


class HandCropDataset(Dataset):
    def __init__(self, manifest: Path, frames_root: Path, kp_root: Path, out_root: Path, num_frames: int = 12):
        self.rows = load_manifest(manifest)
        self.frames_root = frames_root
        self.kp_root = kp_root
        self.out_root = out_root
        self.num_frames = num_frames

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int):
        row = self.rows[index]
        rel = Path(row["path"])
        frames = np.load(self.frames_root / rel.with_suffix(".npy"))
        with np.load(self.kp_root / rel.with_suffix(".npz")) as data:
            kp = np.asarray(data["kp"], dtype=np.float32)
        bbox = _bbox_from_keypoints(kp)
        if bbox is None:
            crops = np.zeros((self.num_frames, 2, SIZE, SIZE, 3), dtype=np.uint8)
        else:
            n = len(frames)
            idx = np.linspace(0, n - 1, self.num_frames).round().astype(int)
            kp_idx = np.linspace(0, len(kp) - 1, n).round().astype(int)
            crops = np.zeros((self.num_frames, 2, SIZE, SIZE, 3), dtype=np.uint8)
            for j, fi in enumerate(idx):
                ki = int(kp_idx[fi])
                for hand, offset in enumerate((33, 54)):
                    pts = _to_frame(kp[ki, offset : offset + 21], bbox)
                    crops[j, hand] = _crop_hand(frames[fi], pts)
        out = self.out_root / rel.with_suffix(".npy")
        return torch.from_numpy(crops), str(out)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=str, default=str(ROOT))
    p.add_argument("--data", type=str, default="data")
    p.add_argument("--frames", type=str, default="frames")
    p.add_argument("--kp", type=str, default="keypoints")
    p.add_argument("--out", type=str, default="hand_features")
    p.add_argument("--splits", nargs="+", default=["train", "val", "test"])
    p.add_argument("--frames-per-clip", type=int, default=12)
    p.add_argument("--batch-size", type=int, default=8)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--overwrite", action="store_true")
    return p.parse_args()


@torch.no_grad()
def main() -> None:
    args = parse_args()
    root = Path(args.root).resolve()
    frames_root = root / args.frames
    kp_root = root / args.kp
    out_root = root / args.out
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    model = resnet18(weights=ResNet18_Weights.IMAGENET1K_V1)
    model.fc = torch.nn.Identity()
    model.eval().to(device)
    for p in model.parameters():
        p.requires_grad = False

    total = 0
    for split in args.splits:
        ds = HandCropDataset(
            root / args.data / f"{split}.csv", frames_root, kp_root, out_root, args.frames_per_clip
        )
        rows = ds.rows
        if not args.overwrite:
            keep = [
                i
                for i, row in enumerate(rows)
                if not (out_root / Path(row["path"]).with_suffix(".npy")).exists()
            ]
            ds = torch.utils.data.Subset(ds, keep)
            print(f"{split}: {len(keep)} to process, {len(rows) - len(keep)} cached")
        if len(ds) == 0:
            continue
        if args.limit > 0:
            ds = torch.utils.data.Subset(ds, list(range(min(args.limit, len(ds)))))

        loader = DataLoader(
            ds, batch_size=args.batch_size, shuffle=False, num_workers=args.workers, pin_memory=True
        )
        started = time.perf_counter()
        for step, (x, outs) in enumerate(loader):
            b, t, hands, h, w, c = x.shape
            x = x.view(b * t * hands, c, h, w).float() / 255.0
            x = (x - torch.tensor(MEAN).view(1, 3, 1, 1)) / torch.tensor(STD).view(1, 3, 1, 1)
            x = x.to(device, non_blocking=True)
            feats = model(x).view(b, t, hands, -1).cpu().numpy().astype(np.float16)
            for i in range(b):
                out = Path(outs[i])
                out.parent.mkdir(parents=True, exist_ok=True)
                np.save(out, feats[i])
            total += b
            if (step + 1) % 50 == 0:
                print(f"  {split} {total} videos  {total / (time.perf_counter() - started):.1f}/s", flush=True)
        print(f"{split} done in {(time.perf_counter() - started) / 60:.1f} min", flush=True)

    print(f"all done: {total}")


if __name__ == "__main__":
    main()
