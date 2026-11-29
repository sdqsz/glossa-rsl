"""Convert Bukva annotations to our manifest format and mark Slovo overlaps."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", default=".")
    p.add_argument("--bukva", default="bukva")
    p.add_argument("--out", default="data_bukva")
    args = p.parse_args()

    root = Path(args.root).resolve()
    src = root / args.bukva / "annotations.tsv"
    out_dir = root / args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    slovo = {}
    with open(root / "annotations.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            slovo[row["attachment_id"]] = row["train"].strip().lower() == "true"

    rows = []
    with open(src, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            text = row["text"].strip()
            text = text.upper() if len(text) == 1 else text
            vid = row["attachment_id"].strip()
            rows.append(
                {
                    "video_id": vid,
                    "text": text,
                    "user_id": row["user_id"].strip(),
                    "split": "train" if row["train"].strip().lower() == "true" else "test",
                    "in_slovo": int(vid in slovo),
                    "slovo_split": ("train" if slovo[vid] else "test") if vid in slovo else "",
                    "path": f"bukva/trimmed/{vid}.mp4",
                }
            )

    classes = sorted({r["text"] for r in rows})
    label_map = {c: i for i, c in enumerate(classes)}
    for r in rows:
        r["label"] = label_map[r["text"]]

    out = out_dir / "bukva.csv"
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "video_id",
                "text",
                "label",
                "user_id",
                "split",
                "in_slovo",
                "slovo_split",
                "path",
            ],
        )
        w.writeheader()
        w.writerows(rows)

    clean = [r for r in rows if r["slovo_split"] != "test" and r["text"] != "no_event"]
    with open(out_dir / "train_clean.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "video_id",
                "text",
                "label",
                "user_id",
                "split",
                "in_slovo",
                "slovo_split",
                "path",
            ],
        )
        w.writeheader()
        w.writerows(clean)

    print(f"rows: {len(rows)}  classes: {len(classes)}")
    print(f"train: {sum(r['split'] == 'train' for r in rows)}  test: {sum(r['split'] == 'test' for r in rows)}")
    print(f"overlap with Slovo: {sum(r['in_slovo'] for r in rows)}")
    print(f"clean train (no Slovo-test leak, no no_event): {len(clean)}")
    print(f"wrote {out} and {out_dir / 'train_clean.csv'}")


if __name__ == "__main__":
    main()
