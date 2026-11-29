"""Build a small, class-balanced subset of the manifests for quick experiments.

Example:
    python tools/make_subset.py --classes 50 --train-per-class 10 --out data_mini
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from slovo.labels import load_manifest  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=str, default=str(ROOT))
    p.add_argument("--data", type=str, default="data")
    p.add_argument("--out", type=str, default="data_mini")
    p.add_argument("--classes", type=int, default=50)
    p.add_argument("--train-per-class", type=int, default=10)
    p.add_argument("--val-per-class", type=int, default=1)
    p.add_argument("--test-per-class", type=int, default=2)
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args()

    root = Path(args.root).resolve()
    src = root / args.data
    out = root / args.out
    out.mkdir(parents=True, exist_ok=True)

    classes = json.load(open(src / "classes.json", encoding="utf-8"))["classes"]
    rng = random.Random(args.seed)
    rng.shuffle(classes)
    chosen = classes[: args.classes]
    label_map = {c: i for i, c in enumerate(chosen)}

    limits = {
        "train": args.train_per_class,
        "val": args.val_per_class,
        "test": args.test_per_class,
    }
    for split, limit in limits.items():
        rows = load_manifest(src / f"{split}.csv")
        by_class: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            if row["gloss"] in label_map:
                by_class[row["gloss"]].append(row)

        selected = []
        for gloss in chosen:
            selected.extend(by_class[gloss][:limit])

        with open(out / f"{split}.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["video_id", "gloss", "label", "user_id", "num_frames", "path"])
            for row in selected:
                w.writerow(
                    [
                        row["video_id"],
                        row["gloss"],
                        label_map[row["gloss"]],
                        row["user_id"],
                        row["num_frames"],
                        row["path"],
                    ]
                )
        print(f"{split}: {len(selected)}")

    with open(out / "classes.json", "w", encoding="utf-8") as f:
        json.dump({"classes": chosen}, f, ensure_ascii=False, indent=2)
    print(f"wrote {out} ({len(chosen)} classes)")


if __name__ == "__main__":
    main()
