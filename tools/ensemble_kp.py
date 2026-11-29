"""Ensemble several keypoint checkpoints with weights tuned on val."""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from slovo.dataset import KeypointDataset  # noqa: E402
from slovo.labels import load_manifest  # noqa: E402
from slovo.model import build_model  # noqa: E402


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=str, default=str(ROOT))
    p.add_argument("--data", type=str, default="data")
    p.add_argument("--kp", type=str, default="keypoints")
    p.add_argument("--checkpoints", nargs="+", required=True)
    p.add_argument("--split", type=str, default="val", choices=["val", "test"])
    p.add_argument("--batch-size", type=int, default=128)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--tta", action="store_true")
    p.add_argument("--out", type=str, default="runs/ensemble")
    return p.parse_args()


def load_model(path: Path, device):
    ckpt = torch.load(path, map_location=device, weights_only=False)
    a = ckpt.get("args", {})
    model = build_model(
        num_classes=len(ckpt["classes"]),
        num_frames=int(a.get("T", 32)),
        dim=int(a.get("dim", 256)),
        depth=int(a.get("depth", 4)),
        heads=int(a.get("heads", 8)),
        ff_dim=int(a.get("dim", 256)) * 2,
        dropout=float(a.get("dropout", 0.1)),
    ).to(device)
    model.load_state_dict(ckpt["model"])
    model.eval()
    return model, ckpt["classes"], int(a.get("T", 32))


@torch.no_grad()
def probs(model, loader, device):
    out = []
    for x, _ in loader:
        x = x.to(device, non_blocking=True)
        out.append(torch.softmax(model(x), dim=1).float().cpu().numpy())
    return np.concatenate(out, axis=0)


def topk(p: np.ndarray, y: np.ndarray, k: int = 1) -> float:
    idx = np.argsort(p, axis=1)[:, -k:]
    return float((idx == y[:, None]).any(axis=1).mean())


def main() -> None:
    args = parse_args()
    root = Path(args.root).resolve()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    data_dir = root / args.data
    split = args.split
    rows = load_manifest(data_dir / f"{split}.csv")
    labels = np.array([r["label"] for r in rows])

    all_probs = []
    names = []
    classes = None
    for ckpt_path in args.checkpoints:
        model, model_classes, T = load_model(root / ckpt_path, device)
        if classes is None:
            classes = model_classes
        if classes != model_classes:
            raise SystemExit("class lists do not match")
        ds_kwargs = dict(num_frames=T, train=False)
        if args.tta and T <= 20:
            p = np.zeros((len(rows), len(classes)), dtype=np.float32)
            for tta in range(3):
                ds = KeypointDataset(
                    data_dir / f"{split}.csv", root / args.kp, tta=tta, **ds_kwargs
                )
                loader = DataLoader(
                    ds, batch_size=args.batch_size, shuffle=False, num_workers=args.workers
                )
                p += probs(model, loader, device)
            p /= 3.0
        else:
            ds = KeypointDataset(data_dir / f"{split}.csv", root / args.kp, **ds_kwargs)
            loader = DataLoader(
                ds, batch_size=args.batch_size, shuffle=False, num_workers=args.workers
            )
            p = probs(model, loader, device)
        all_probs.append(p)
        names.append(Path(ckpt_path).parent.name)
        print(f"{names[-1]}: top1={topk(p, labels, 1):.4f} top5={topk(p, labels, 5):.4f}")

    out_dir = root / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    stack = np.stack(all_probs)  # (M,N,C)

    result = {
        "split": split,
        "n": len(labels),
        "models": names,
        "individual_top1": [topk(p, labels, 1) for p in all_probs],
    }

    if split == "val":
        best = (-1.0, None)
        if len(all_probs) == 1:
            best = (topk(all_probs[0], labels, 1), [1.0])
        elif len(all_probs) <= 3:
            steps = np.arange(0.0, 1.01, 0.1)
            for w in itertools.product(steps, repeat=len(all_probs)):
                if abs(sum(w) - 1.0) > 1e-6:
                    continue
                p = np.tensordot(np.array(w, dtype=np.float32), stack, axes=1)
                acc = topk(p, labels, 1)
                if acc > best[0]:
                    best = (acc, list(map(float, w)))
        else:
            # greedy ensemble selection (Caruana), 20 rounds
            counts = np.zeros(len(all_probs), dtype=np.float32)
            current = np.zeros_like(stack[0])
            for step in range(20):
                round_best = (-1.0, -1)
                for i in range(len(all_probs)):
                    cand = (current * step + stack[i]) / (step + 1)
                    acc = topk(cand, labels, 1)
                    if acc > round_best[0]:
                        round_best = (acc, i)
                i = round_best[1]
                counts[i] += 1
                current = (current * step + stack[i]) / (step + 1)
            best = (round_best[0], (counts / counts.sum()).tolist())
        result["weights"] = best[1]
        result["ensemble_top1"] = best[0]
        p = np.tensordot(np.array(best[1], dtype=np.float32), stack, axes=1)
        result["ensemble_top5"] = topk(p, labels, 5)
        with open(out_dir / "weights.json", "w", encoding="utf-8") as f:
            json.dump({"models": names, "weights": best[1], "val_top1": best[0]}, f, indent=2)
    else:
        wpath = out_dir / "weights.json"
        if wpath.exists():
            with open(wpath, encoding="utf-8") as f:
                w = np.array(json.load(f)["weights"], dtype=np.float32)
        else:
            w = np.ones(len(all_probs), dtype=np.float32) / len(all_probs)
        p = np.tensordot(w, stack, axes=1)
        result["weights"] = w.tolist()
        result["ensemble_top1"] = topk(p, labels, 1)
        result["ensemble_top5"] = topk(p, labels, 5)

        pred = p.argmax(axis=1)
        train_users = {r["user_id"] for r in load_manifest(data_dir / "train.csv")}
        sc = st = uc = ut = 0
        for i, row in enumerate(rows):
            ok = int(pred[i] == labels[i])
            if row["user_id"] in train_users:
                st += 1
                sc += ok
            else:
                ut += 1
                uc += ok
        result["seen_top1"] = sc / max(1, st)
        result["seen_n"] = st
        result["unseen_top1"] = uc / max(1, ut)
        result["unseen_n"] = ut

    print(json.dumps(result, indent=2))
    with open(out_dir / f"metrics_{split}.json", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
