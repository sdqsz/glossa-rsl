"""Sanity check for extracted keypoints: how often pose/hands were detected."""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from slovo.labels import load_manifest  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=str, default=str(ROOT))
    p.add_argument("--data", type=str, default="data")
    p.add_argument("--kp", type=str, default="keypoints")
    p.add_argument("--splits", nargs="+", default=["train", "val", "test"])
    p.add_argument("--worst", type=int, default=20)
    p.add_argument("--out", type=str, default="keypoints/_quality.csv")
    args = p.parse_args()

    root = Path(args.root).resolve()
    rows = []
    for split in args.splits:
        manifest = root / args.data / f"{split}.csv"
        if not manifest.exists():
            continue
        for row in load_manifest(manifest):
            npz = root / args.kp / Path(row["path"]).with_suffix(".npz")
            if not npz.exists():
                continue
            with np.load(npz) as data:
                kp = np.asarray(data["kp"], dtype=np.float32)
            if len(kp) == 0:
                continue
            pose = (kp[:, :33, 2] > 0.1).any(axis=1).mean()
            left_mask = (kp[:, 33:54, 2] > 0.1).any(axis=1)
            right_mask = (kp[:, 54:75, 2] > 0.1).any(axis=1)
            left = left_mask.mean()
            right = right_mask.mean()
            rows.append(
                {
                    "video_id": row["video_id"],
                    "gloss": row["gloss"],
                    "frames": len(kp),
                    "pose_rate": float(pose),
                    "left_rate": float(left),
                    "right_rate": float(right),
                    "both_rate": float((left_mask & right_mask).mean()),
                }
            )

    if not rows:
        raise SystemExit("no keypoints found")

    def agg(key: str) -> float:
        return float(np.mean([r[key] for r in rows]))

    print(f"videos: {len(rows)}")
    print(f"pose detected:  {agg('pose_rate') * 100:5.1f}% of frames")
    print(f"left hand:      {agg('left_rate') * 100:5.1f}%")
    print(f"right hand:     {agg('right_rate') * 100:5.1f}%")
    print(f"frames per clip: {np.mean([r['frames'] for r in rows]):.1f}")

    worst = sorted(rows, key=lambda r: r["pose_rate"] + r["left_rate"] + r["right_rate"])[
        : args.worst
    ]
    print("\nworst clips:")
    for r in worst:
        print(
            f"  {r['video_id']}  {r['gloss'][:20]:<20s}  pose={r['pose_rate']:.2f} "
            f"left={r['left_rate']:.2f} right={r['right_rate']:.2f}"
        )

    out = root / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
