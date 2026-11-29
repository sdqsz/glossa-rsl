"""Create a tiny synthetic keypoint dataset to smoke-test training without
MediaPipe models.  Not for real experiments.

Usage:
    python tools/make_synthetic.py --classes 30 --per-class 15
    python -m slovo.train --data data_smoke --kp data_smoke/keypoints --out runs/smoke --epochs 5
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from slovo.labels import load_manifest  # noqa: E402


def make_clip(label: int, rng: np.random.Generator, frames: int = 40) -> np.ndarray:
    t = np.linspace(0.0, 1.0, frames, dtype=np.float32)
    phase = float(label) * 0.7
    kp = np.zeros((frames, 75, 3), dtype=np.float32)

    # pose: fixed shoulders, all points "visible"
    kp[:, :33, 0] = 0.5 + 0.02 * np.sin(2 * np.pi * t)[:, None]
    kp[:, :33, 1] = 0.5 + 0.02 * np.cos(2 * np.pi * t)[:, None]
    kp[:, 11, :2] = (0.35, 0.42)
    kp[:, 12, :2] = (0.65, 0.42)
    kp[:, :33, 2] = 1.0

    # hands: class-specific smooth trajectories
    for offset in (33, 54):
        sign = 1.0 if offset == 33 else -1.0
        kp[:, offset : offset + 21, 0] = (
            0.5 + sign * 0.18 + 0.12 * np.sin(2 * np.pi * t + phase)[:, None]
        )
        kp[:, offset : offset + 21, 1] = (
            0.45 + 0.10 * np.cos(2 * np.pi * t + phase * 1.3)[:, None]
        )
        kp[:, offset : offset + 21, 2] = 1.0

    kp[:, :, :2] += rng.normal(0, 0.01, size=(frames, 75, 2)).astype(np.float32)
    return kp


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=str, default=str(ROOT))
    p.add_argument("--data", type=str, default="data")
    p.add_argument("--out", type=str, default="data_smoke")
    p.add_argument("--classes", type=int, default=30)
    p.add_argument("--per-class", type=int, default=15)
    p.add_argument("--frames", type=int, default=40)
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args()

    root = Path(args.root).resolve()
    src = root / args.data
    out = root / args.out
    with open(src / "classes.json", encoding="utf-8") as f:
        classes = json.load(f)["classes"]

    rows = load_manifest(src / "train.csv")
    chosen = classes[: args.classes]
    keep = {c: i for i, c in enumerate(chosen)}

    out_train = out / "train.csv"
    out_val = out / "val.csv"
    out.mkdir(parents=True, exist_ok=True)
    (out / "classes.json").write_text(
        json.dumps({"classes": chosen}, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    rng = np.random.default_rng(args.seed)
    per_class: dict[str, int] = {c: 0 for c in chosen}
    splits: dict[str, list[list[str]]] = {"train": [], "val": []}
    n_train = n_val = 0

    for row in rows:
        gloss = row["gloss"]
        if gloss not in keep or per_class[gloss] >= args.per_class + 1:
            continue
        per_class[gloss] += 1
        split = "val" if per_class[gloss] == 1 else "train"
        if split == "train" and per_class[gloss] > args.per_class:
            continue

        kp = make_clip(keep[gloss], rng, frames=args.frames)
        npz = out / "keypoints" / Path(row["path"]).with_suffix(".npz")
        npz.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(npz, kp=kp.astype(np.float16))

        splits[split].append(
            [row["video_id"], gloss, str(keep[gloss]), row["user_id"], str(args.frames), row["path"]]
        )
        if split == "train":
            n_train += 1
        else:
            n_val += 1

    for split, items in splits.items():
        with open(out / f"{split}.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["video_id", "gloss", "label", "user_id", "num_frames", "path"])
            w.writerows(items)

    print(f"synthetic dataset: {n_train} train, {n_val} val, {len(chosen)} classes -> {out}")
    print(
        f"train: python -m slovo.train --data {args.out} --kp {args.out}/keypoints "
        f"--out runs/smoke --epochs 5"
    )


if __name__ == "__main__":
    main()
