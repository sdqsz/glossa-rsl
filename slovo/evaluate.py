from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

from .dataset import KeypointDataset
from .labels import load_classes, load_manifest
from .model import build_model


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Evaluate a trained checkpoint.")
    p.add_argument("--root", type=str, default=".")
    p.add_argument("--data", type=str, default="data")
    p.add_argument("--kp", type=str, default="keypoints")
    p.add_argument("--checkpoint", type=str, required=True)
    p.add_argument("--split", type=str, default="test", choices=["train", "val", "test"])
    p.add_argument("--batch-size", type=int, default=128)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--device", type=str, default="cuda")
    p.add_argument("--out", type=str, default="")
    return p.parse_args()


@torch.no_grad()
def main() -> None:
    args = parse_args()
    root = Path(args.root).resolve()
    device = torch.device(args.device if torch.cuda.is_available() or args.device == "cpu" else "cpu")

    ckpt = torch.load(root / args.checkpoint, map_location=device, weights_only=False)
    classes: list[str] = ckpt["classes"]
    train_args = ckpt.get("args", {})
    num_frames = int(train_args.get("T", 32))

    model = build_model(
        num_classes=len(classes),
        num_frames=num_frames,
        dim=int(train_args.get("dim", 256)),
        depth=int(train_args.get("depth", 4)),
        heads=int(train_args.get("heads", 8)),
        ff_dim=int(train_args.get("dim", 256)) * 2,
        dropout=float(train_args.get("dropout", 0.1)),
    ).to(device)
    model.load_state_dict(ckpt["model"])
    model.eval()

    data_dir = root / args.data
    ds = KeypointDataset(data_dir / f"{args.split}.csv", root / args.kp, num_frames=num_frames, train=False)
    loader = DataLoader(ds, batch_size=args.batch_size, shuffle=False, num_workers=args.workers, pin_memory=True)

    conf = np.zeros((len(classes), len(classes)), dtype=np.int64)
    seen_correct = seen_total = 0
    unseen_correct = unseen_total = 0

    train_users = {r["user_id"] for r in load_manifest(data_dir / "train.csv")}
    rows = load_manifest(data_dir / f"{args.split}.csv")
    user_by_video = {r["video_id"]: r["user_id"] for r in rows}

    correct1 = correct5 = total = 0
    offset = 0
    for x, y in loader:
        x = x.to(device, non_blocking=True)
        logits = model(x)
        top = logits.topk(min(5, logits.shape[1]), dim=1).indices.cpu()
        y_cpu = y.cpu()
        k = top.shape[1]
        correct1 += int((top[:, 0] == y_cpu).sum())
        correct5 += int((top == y_cpu[:, None]).any(dim=1).sum())
        total += y_cpu.numel()

        pred = top[:, 0].numpy()
        y_np = y_cpu.numpy()
        for p, t in zip(pred, y_np):
            conf[t, p] += 1
        for i, t in enumerate(y_np):
            user = user_by_video[rows[offset + i]["video_id"]]
            ok = int(pred[i] == t)
            if user in train_users:
                seen_total += 1
                seen_correct += ok
            else:
                unseen_total += 1
                unseen_correct += ok

        offset += len(y_cpu)

    top1 = correct1 / max(1, total)
    top5 = correct5 / max(1, total)

    per_class = []
    recalls = []
    for c, name in enumerate(classes):
        n = int(conf[c].sum())
        acc = float(conf[c, c] / n) if n else 0.0
        recalls.append(acc)
        per_class.append({"class": name, "n": n, "accuracy": acc})
    macro = float(np.mean(recalls)) if recalls else 0.0

    result = {
        "checkpoint": args.checkpoint,
        "split": args.split,
        "n": total,
        "top1": top1,
        "top5": top5,
        "macro_top1": macro,
        "seen_signers_top1": seen_correct / max(1, seen_total),
        "seen_signers_n": seen_total,
        "unseen_signers_top1": unseen_correct / max(1, unseen_total),
        "unseen_signers_n": unseen_total,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))

    out_dir = Path(args.out) if args.out else (root / args.checkpoint).parent / f"eval_{args.split}"
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "metrics.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    with open(out_dir / "per_class.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["class", "n", "accuracy"])
        for r in per_class:
            w.writerow([r["class"], r["n"], f"{r['accuracy']:.4f}"])

    confusions = []
    for c in range(len(classes)):
        row = conf[c].copy()
        row[c] = 0
        for p in np.argsort(row)[-3:][::-1]:
            if row[p] > 0:
                confusions.append((int(row[p]), classes[c], classes[p]))
    confusions.sort(reverse=True)
    with open(out_dir / "confusions.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["count", "true", "predicted"])
        for count, true, pred in confusions[:100]:
            w.writerow([count, true, pred])

    print(f"saved metrics to {out_dir}")


if __name__ == "__main__":
    main()
