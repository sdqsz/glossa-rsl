"""Build train/val/test manifests for the Bukva letter model."""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", default=".")
    p.add_argument("--data", default="data_bukva")
    args = p.parse_args()
    root = Path(args.root).resolve()
    src = root / args.data / "bukva.csv"
    rows = list(csv.DictReader(open(src, encoding="utf-8")))
    classes = sorted({r["text"] for r in rows})
    label_map = {c: i for i, c in enumerate(classes)}
    with open(root / args.data / "classes.json", "w", encoding="utf-8") as f:
        json.dump({"classes": classes}, f, ensure_ascii=False, indent=2)

    train_by = defaultdict(list)
    for r in rows:
        if r["split"] == "train":
            train_by[r["text"]].append(r)

    val, train = [], []
    for c in classes:
        items = train_by[c][:]
        val.append(items[0])
        train.extend(items[1:])
    test = [r for r in rows if r["split"] == "test"]

    fields = ["video_id", "gloss", "label", "user_id", "num_frames", "path"]
    for name, items in (("train", train), ("val", val), ("test", test)):
        with open(root / args.data / f"{name}.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(fields)
            for r in items:
                w.writerow(
                    [
                        r["video_id"],
                        r["text"],
                        label_map[r["text"]],
                        r["user_id"],
                        0,
                        r["path"],
                    ]
                )
    print(f"classes {len(classes)}  train {len(train)}  val {len(val)}  test {len(test)}")


if __name__ == "__main__":
    main()
