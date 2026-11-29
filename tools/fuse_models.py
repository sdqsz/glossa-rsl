"""Late fusion of the keypoint and RGB models.

Example:
    python tools/fuse_models.py --kp-checkpoint runs/baseline/best.pt ^
        --rgb-checkpoint runs/rgb/best.pt --out runs/fusion
"""
from __future__ import annotations

import argparse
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
from slovo.rgb_dataset import RGBFeatureDataset  # noqa: E402
from slovo.rgb_model import FeatureTransformer  # noqa: E402


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=str, default=str(ROOT))
    p.add_argument("--data", type=str, default="data")
    p.add_argument("--kp", type=str, default="keypoints")
    p.add_argument("--features", type=str, default="features")
    p.add_argument("--kp-checkpoint", type=str, default="runs/baseline/best.pt")
    p.add_argument("--rgb-checkpoint", type=str, default="runs/rgb/best.pt")
    p.add_argument("--split", type=str, default="val", choices=["val", "test"])
    p.add_argument("--batch-size", type=int, default=128)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--out", type=str, default="runs/fusion")
    return p.parse_args()


def load_kp_model(path: Path, device):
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


def load_rgb_model(path: Path, device):
    ckpt = torch.load(path, map_location=device, weights_only=False)
    a = ckpt.get("args", {})
    model = FeatureTransformer(
        num_classes=len(ckpt["classes"]),
        num_frames=int(a.get("T", 16)),
        dim=int(a.get("dim", 256)),
        depth=int(a.get("depth", 3)),
        heads=int(a.get("heads", 8)),
        ff_dim=int(a.get("dim", 256)) * 2,
        dropout=float(a.get("dropout", 0.2)),
    ).to(device)
    model.load_state_dict(ckpt["model"])
    model.eval()
    return model, ckpt["classes"], int(a.get("T", 16))


@torch.no_grad()
def probs_kp(model, loader, device):
    out = []
    for x, _ in loader:
        x = x.to(device, non_blocking=True)
        out.append(torch.softmax(model(x), dim=1).float().cpu().numpy())
    return np.concatenate(out, axis=0)


@torch.no_grad()
def probs_rgb(model, loader, device):
    out = []
    for x, _ in loader:
        x = x.to(device, non_blocking=True)
        out.append(torch.softmax(model(x), dim=1).float().cpu().numpy())
    return np.concatenate(out, axis=0)


def topk(probs: np.ndarray, labels: np.ndarray, k: int = 1) -> float:
    idx = np.argsort(probs, axis=1)[:, -k:]
    return float((idx == labels[:, None]).any(axis=1).mean())


def main() -> None:
    args = parse_args()
    root = Path(args.root).resolve()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    data_dir = root / args.data

    kp_model, classes, kpT = load_kp_model(root / args.kp_checkpoint, device)
    rgb_model, rgb_classes, rgbT = load_rgb_model(root / args.rgb_checkpoint, device)
    if classes != rgb_classes:
        raise SystemExit("class lists do not match")

    split = args.split
    rows = load_manifest(data_dir / f"{split}.csv")
    labels = np.array([r["label"] for r in rows])

    print("computing keypoint probs (3-window TTA)...")
    pk = np.zeros((len(rows), len(classes)), dtype=np.float32)
    for tta in range(3):
        kp_ds = KeypointDataset(
            data_dir / f"{split}.csv", root / args.kp, num_frames=kpT, train=False, tta=tta
        )
        kp_loader = DataLoader(
            kp_ds, batch_size=args.batch_size, shuffle=False, num_workers=args.workers
        )
        pk += probs_kp(kp_model, kp_loader, device)
    pk /= 3.0

    print("computing rgb probs (3-crop TTA)...")
    pr = np.zeros_like(pk)
    for tta in range(3):
        rgb_ds = RGBFeatureDataset(
            data_dir / f"{split}.csv", root / args.features, num_frames=rgbT, train=False, tta=tta
        )
        rgb_loader = DataLoader(
            rgb_ds, batch_size=args.batch_size, shuffle=False, num_workers=args.workers
        )
        pr += probs_rgb(rgb_model, rgb_loader, device)
    pr /= 3.0

    out_dir = root / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    np.save(out_dir / f"probs_kp_{split}.npy", pk.astype(np.float32))
    np.save(out_dir / f"probs_rgb_{split}.npy", pr.astype(np.float32))
    np.save(out_dir / f"labels_{split}.npy", labels)

    result = {
        "split": split,
        "n": len(labels),
        "kp_top1": topk(pk, labels, 1),
        "kp_top5": topk(pk, labels, 5),
        "rgb_top1": topk(pr, labels, 1),
        "rgb_top5": topk(pr, labels, 5),
    }
    print(json.dumps(result, indent=2))

    # choose alpha on val if available, otherwise use the saved one
    alpha = 0.5
    if split == "val":
        best = (-1.0, 0.5)
        for a in np.linspace(0.0, 1.0, 21):
            p = a * pk + (1.0 - a) * pr
            acc = topk(p, labels, 1)
            if acc > best[0]:
                best = (acc, float(a))
        alpha = best[1]
        result["best_alpha"] = alpha
        result["fusion_top1"] = best[0]
        result["fusion_top5"] = topk(alpha * pk + (1.0 - alpha) * pr, labels, 5)
        with open(out_dir / "fusion_alpha.json", "w", encoding="utf-8") as f:
            json.dump({"alpha": alpha, "val_top1": best[0]}, f, indent=2)
    else:
        alpha_path = out_dir / "fusion_alpha.json"
        if alpha_path.exists():
            with open(alpha_path, encoding="utf-8") as f:
                alpha = float(json.load(f)["alpha"])
        fused = alpha * pk + (1.0 - alpha) * pr
        result["alpha"] = alpha
        result["fusion_top1"] = topk(fused, labels, 1)
        result["fusion_top5"] = topk(fused, labels, 5)

        pred = fused.argmax(axis=1)
        train_users = {r["user_id"] for r in load_manifest(data_dir / "train.csv")}
        seen_correct = seen_total = unseen_correct = unseen_total = 0
        for i, row in enumerate(rows):
            ok = int(pred[i] == labels[i])
            if row["user_id"] in train_users:
                seen_total += 1
                seen_correct += ok
            else:
                unseen_total += 1
                unseen_correct += ok
        result["seen_signers_top1"] = seen_correct / max(1, seen_total)
        result["seen_signers_n"] = seen_total
        result["unseen_signers_top1"] = unseen_correct / max(1, unseen_total)
        result["unseen_signers_n"] = unseen_total

    with open(out_dir / f"metrics_{split}.json", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
