from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from slovo.labels import (  # noqa: E402
    NO_EVENT,
    build_classes,
    read_annotations,
    save_classes,
    split_train_val,
    write_manifest,
)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Build manifests and class map from annotations.csv.")
    p.add_argument("--root", type=str, default=str(ROOT))
    p.add_argument("--out", type=str, default="data")
    p.add_argument("--val-per-class", type=int, default=1)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--include-no-event", action="store_true")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    root = Path(args.root).resolve()
    out_dir = root / args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    samples = read_annotations(root)
    print(f"annotations: {len(samples)}")
    no_event_videos = sum(1 for s in samples if s.gloss == NO_EVENT)

    missing = [s for s in samples if not s.path.exists()]
    if missing:
        print(f"WARNING: {len(missing)} videos are missing, they will be skipped")
        samples = [s for s in samples if s.path.exists()]

    classes = build_classes(samples, include_no_event=args.include_no_event)
    if not args.include_no_event:
        samples = [s for s in samples if s.gloss != NO_EVENT]
    label_map = {c: i for i, c in enumerate(classes)}
    save_classes(classes, out_dir / "classes.json")
    print(f"classes: {len(classes)}  (no_event included: {args.include_no_event})")

    train_samples = [s for s in samples if s.split == "train"]
    test_samples = [s for s in samples if s.split == "test"]
    train_samples, val_samples = split_train_val(
        samples, val_per_class=args.val_per_class, seed=args.seed
    )

    write_manifest(train_samples, out_dir / "train.csv", root, label_map)
    write_manifest(val_samples, out_dir / "val.csv", root, label_map)
    write_manifest(test_samples, out_dir / "test.csv", root, label_map)

    train_users = {s.user_id for s in train_samples}
    test_users = {s.user_id for s in test_samples}
    unseen_test = [s for s in test_samples if s.user_id not in train_users]

    per_class = Counter(s.gloss for s in train_samples)
    counts = sorted(per_class.values())
    resolutions = Counter((s.width, s.height) for s in samples)
    durations = [s.num_frames / 30.0 for s in samples]

    stats = {
        "videos": len(samples),
        "train": len(train_samples),
        "val": len(val_samples),
        "test": len(test_samples),
        "classes": len(classes),
        "train_per_class_min": counts[0],
        "train_per_class_median": counts[len(counts) // 2],
        "train_per_class_max": counts[-1],
        "train_signers": len(train_users),
        "test_signers": len(test_users),
        "signers_in_both": len(train_users & test_users),
        "test_videos_from_unseen_signers": len(unseen_test),
        "test_share_unseen_signers": round(len(unseen_test) / max(1, len(test_samples)), 4),
        "duration_sec_min": round(min(durations), 2),
        "duration_sec_median": round(sorted(durations)[len(durations) // 2], 2),
        "duration_sec_max": round(max(durations), 2),
        "resolutions_top": [
            {"width": w, "height": h, "n": n} for (w, h), n in resolutions.most_common(8)
        ],
        "no_event_videos": no_event_videos,
    }
    with open(out_dir / "dataset_stats.json", "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)

    print("\n=== split ===")
    print(f"train {len(train_samples)}  val {len(val_samples)}  test {len(test_samples)}")
    print(f"per-class in train: min={counts[0]} median={counts[len(counts) // 2]} max={counts[-1]}")
    print(
        f"signers: train={len(train_users)} test={len(test_users)} "
        f"overlap={len(train_users & test_users)}"
    )
    print(
        f"test videos from unseen signers: {len(unseen_test)} "
        f"({len(unseen_test) / max(1, len(test_samples)) * 100:.1f}%)"
    )
    print(f"duration: {min(durations):.2f}..{max(durations):.2f}s")
    print(f"\nwrote {out_dir/'classes.json'}, train.csv, val.csv, test.csv, dataset_stats.json")


if __name__ == "__main__":
    main()
