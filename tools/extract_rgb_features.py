"""Precompute ResNet18 frame features from cached RGB frames.

Output: features/<split>/<video_id>.npy, float16 (T, 512).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset
from torchvision.models import ResNet18_Weights, resnet18

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from slovo.labels import load_manifest  # noqa: E402

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


class FrameDataset(Dataset):
    def __init__(self, manifest: Path, frames_root: Path, features_root: Path):
        self.rows = load_manifest(manifest)
        self.frames_root = frames_root
        self.features_root = features_root

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int):
        row = self.rows[index]
        rel = Path(row["path"])
        frames = np.load(self.frames_root / rel.with_suffix(".npy"))  # (T,H,W,3) uint8
        x = frames.astype(np.float32) / 255.0
        x = (x - MEAN) / STD
        x = torch.from_numpy(x).permute(0, 3, 1, 2)  # (T,3,H,W)
        out = self.features_root / rel.with_suffix(".npy")
        return x, str(out)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=str, default=str(ROOT))
    p.add_argument("--data", type=str, default="data")
    p.add_argument("--frames", type=str, default="frames")
    p.add_argument("--out", type=str, default="features")
    p.add_argument("--splits", nargs="+", default=["train", "val", "test"])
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
    features_root = root / args.out
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    model = resnet18(weights=ResNet18_Weights.IMAGENET1K_V1)
    model.fc = torch.nn.Identity()
    model.eval().to(device)
    for p in model.parameters():
        p.requires_grad = False

    total_done = 0
    for split in args.splits:
        manifest = root / args.data / f"{split}.csv"
        ds = FrameDataset(manifest, frames_root, features_root)
        rows = ds.rows
        if not args.overwrite:
            keep = []
            for i, row in enumerate(rows):
                out = features_root / Path(row["path"]).with_suffix(".npy")
                if not out.exists():
                    keep.append(i)
            ds = torch.utils.data.Subset(ds, keep)
            print(f"{split}: {len(keep)} to process, {len(rows) - len(keep)} cached")
        else:
            print(f"{split}: {len(rows)} to process")
        if len(ds) == 0:
            continue
        if args.limit > 0:
            ds = torch.utils.data.Subset(ds, list(range(min(args.limit, len(ds)))))

        loader = DataLoader(
            ds,
            batch_size=args.batch_size,
            shuffle=False,
            num_workers=args.workers,
            pin_memory=True,
            drop_last=False,
        )
        started = time.perf_counter()
        for step, (x, outs) in enumerate(loader):
            b, t, c, h, w = x.shape
            x = x.view(b * t, c, h, w).to(device, non_blocking=True)
            # fp32 is both correct and faster here: AMP+cuDNN produces NaN
            # for batches larger than ~24 images on this GTX 1660 SUPER.
            feats = model(x)
            feats = feats.float().view(b, t, -1).cpu().numpy().astype(np.float16)
            for i in range(b):
                out = Path(outs[i])
                out.parent.mkdir(parents=True, exist_ok=True)
                np.save(out, feats[i])
            total_done += b
            if (step + 1) % 50 == 0:
                elapsed = time.perf_counter() - started
                print(
                    f"  {split} {total_done} videos  {total_done / elapsed:.1f} video/s",
                    flush=True,
                )
        print(f"{split} done in {(time.perf_counter() - started) / 60:.1f} min", flush=True)

    print(f"all done: {total_done} videos")


if __name__ == "__main__":
    main()
