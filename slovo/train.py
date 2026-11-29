from __future__ import annotations

import argparse
import csv
import json
import math
import random
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, Subset

from .dataset import KeypointDataset
from .labels import load_classes
from .model import build_model, count_parameters


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Train a keypoint Transformer on Slovo.")
    p.add_argument("--root", type=str, default=".")
    p.add_argument("--data", type=str, default="data")
    p.add_argument("--kp", type=str, default="keypoints")
    p.add_argument("--out", type=str, default="runs/exp")
    p.add_argument("--epochs", type=int, default=40)
    p.add_argument("--batch-size", type=int, default=64)
    p.add_argument("--lr", type=float, default=3e-4)
    p.add_argument("--weight-decay", type=float, default=0.05)
    p.add_argument("--warmup-epochs", type=float, default=3.0)
    p.add_argument("--label-smoothing", type=float, default=0.1)
    p.add_argument("--grad-clip", type=float, default=1.0)
    p.add_argument("--T", type=int, default=32, help="number of frames per clip")
    p.add_argument("--dim", type=int, default=256)
    p.add_argument("--depth", type=int, default=4)
    p.add_argument("--heads", type=int, default=8)
    p.add_argument("--dropout", type=float, default=0.1)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--device", type=str, default="cuda")
    p.add_argument("--no-amp", action="store_true")
    p.add_argument("--limit", type=int, default=0, help="use only N train/val samples")
    p.add_argument("--patience", type=int, default=12)
    p.add_argument("--resume", type=str, default="")
    return p.parse_args()


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def worker_init_fn(worker_id: int) -> None:
    seed = torch.initial_seed() % 2**32
    np.random.seed(seed)
    random.seed(seed)


@torch.no_grad()
def evaluate(model: torch.nn.Module, loader: DataLoader, device: torch.device) -> tuple[float, float, float]:
    model.eval()
    loss_sum = 0.0
    correct1 = 0
    correct5 = 0
    total = 0
    for x, y in loader:
        x = x.to(device, non_blocking=True)
        y = y.to(device, non_blocking=True)
        logits = model(x)
        loss_sum += float(F.cross_entropy(logits, y, reduction="sum"))
        k = min(5, logits.shape[1])
        top = logits.topk(k, dim=1).indices
        correct1 += int((top[:, 0] == y).sum())
        correct5 += int((top == y[:, None]).any(dim=1).sum())
        total += y.numel()
    return loss_sum / max(1, total), correct1 / max(1, total), correct5 / max(1, total)


def main() -> None:
    args = parse_args()
    root = Path(args.root).resolve()
    data_dir = root / args.data
    kp_dir = root / args.kp
    out_dir = root / args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    seed_everything(args.seed)
    torch.backends.cudnn.benchmark = True

    classes = load_classes(data_dir / "classes.json")
    num_classes = len(classes)

    train_ds = KeypointDataset(data_dir / "train.csv", kp_dir, num_frames=args.T, train=True)
    val_ds = KeypointDataset(data_dir / "val.csv", kp_dir, num_frames=args.T, train=False)
    if args.limit > 0:
        train_ds = Subset(train_ds, list(range(min(args.limit, len(train_ds)))))
        val_ds = Subset(val_ds, list(range(min(max(1, args.limit // 5), len(val_ds)))))

    generator = torch.Generator()
    generator.manual_seed(args.seed)
    train_loader = DataLoader(
        train_ds,
        batch_size=args.batch_size,
        shuffle=True,
        num_workers=args.workers,
        pin_memory=True,
        drop_last=True,
        persistent_workers=args.workers > 0,
        worker_init_fn=worker_init_fn,
        generator=generator,
    )
    val_loader = DataLoader(
        val_ds,
        batch_size=args.batch_size,
        shuffle=False,
        num_workers=args.workers,
        pin_memory=True,
        persistent_workers=args.workers > 0,
        worker_init_fn=worker_init_fn,
    )

    device = torch.device(args.device if torch.cuda.is_available() or args.device == "cpu" else "cpu")
    model = build_model(
        num_classes=num_classes,
        num_frames=args.T,
        dim=args.dim,
        depth=args.depth,
        heads=args.heads,
        ff_dim=args.dim * 2,
        dropout=args.dropout,
    ).to(device)

    decay, no_decay = [], []
    for name, param in model.named_parameters():
        if not param.requires_grad:
            continue
        if param.ndim == 1 or name.endswith(".bias"):
            no_decay.append(param)
        else:
            decay.append(param)
    optimizer = torch.optim.AdamW(
        [
            {"params": decay, "weight_decay": args.weight_decay},
            {"params": no_decay, "weight_decay": 0.0},
        ],
        lr=args.lr,
    )

    steps_per_epoch = max(1, len(train_loader))
    total_steps = args.epochs * steps_per_epoch
    warmup_steps = max(1, int(args.warmup_epochs * steps_per_epoch))

    def lr_lambda(step: int) -> float:
        if step < warmup_steps:
            return (step + 1) / warmup_steps
        progress = (step - warmup_steps) / max(1, total_steps - warmup_steps)
        return 0.5 * (1.0 + math.cos(math.pi * progress))

    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda)
    amp = (not args.no_amp) and device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda", enabled=amp)

    start_epoch = 0
    best_top1 = 0.0
    bad_epochs = 0
    if args.resume:
        ckpt = torch.load(args.resume, map_location=device, weights_only=False)
        model.load_state_dict(ckpt["model"])
        if "optimizer" in ckpt:
            optimizer.load_state_dict(ckpt["optimizer"])
        if "scheduler" in ckpt:
            scheduler.load_state_dict(ckpt["scheduler"])
        start_epoch = int(ckpt.get("epoch", -1)) + 1
        best_top1 = float(ckpt.get("val_top1", 0.0))
        print(f"resumed from {args.resume} at epoch {start_epoch}, best={best_top1:.4f}")

    config = {
        "args": vars(args),
        "num_classes": num_classes,
        "classes": classes,
        "parameters": count_parameters(model),
    }
    with open(out_dir / "config.json", "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)

    print(
        f"device={device}  classes={num_classes}  params={count_parameters(model):,}  "
        f"train={len(train_ds)}  val={len(val_ds)}"
    )

    history_path = out_dir / "history.csv"
    write_header = not history_path.exists() or start_epoch == 0
    history_file = open(history_path, "a", encoding="utf-8", newline="")
    history = csv.writer(history_file)
    if write_header:
        history.writerow(
            ["epoch", "train_loss", "train_top1", "val_loss", "val_top1", "val_top5", "lr", "seconds"]
        )

    for epoch in range(start_epoch, args.epochs):
        started = time.perf_counter()
        model.train()
        loss_sum = 0.0
        correct = 0
        total = 0

        for step, (x, y) in enumerate(train_loader):
            x = x.to(device, non_blocking=True)
            y = y.to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)

            with torch.amp.autocast("cuda", enabled=amp):
                logits = model(x)
                loss = F.cross_entropy(logits, y, label_smoothing=args.label_smoothing)

            scaler.scale(loss).backward()
            if args.grad_clip > 0:
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), args.grad_clip)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()

            loss_sum += float(loss.detach()) * y.numel()
            correct += int((logits.argmax(dim=1) == y).sum())
            total += y.numel()

            if step % 50 == 0:
                lr = optimizer.param_groups[0]["lr"]
                print(
                    f"  epoch {epoch + 1:02d} step {step:4d}/{steps_per_epoch}  "
                    f"loss {loss_sum / max(1, total):.4f}  top1 {correct / max(1, total):.4f}  "
                    f"lr {lr:.2e}",
                    flush=True,
                )

        train_loss = loss_sum / max(1, total)
        train_top1 = correct / max(1, total)
        val_loss, val_top1, val_top5 = evaluate(model, val_loader, device)
        seconds = time.perf_counter() - started
        lr = optimizer.param_groups[0]["lr"]

        print(
            f"epoch {epoch + 1:02d}/{args.epochs}  train_loss {train_loss:.4f}  "
            f"train_top1 {train_top1:.4f}  val_loss {val_loss:.4f}  "
            f"val_top1 {val_top1:.4f}  val_top5 {val_top5:.4f}  {seconds:.1f}s",
            flush=True,
        )
        history.writerow(
            [epoch + 1, train_loss, train_top1, val_loss, val_top1, val_top5, lr, f"{seconds:.1f}"]
        )
        history_file.flush()

        state = {
            "model": model.state_dict(),
            "classes": classes,
            "args": vars(args),
            "epoch": epoch,
            "val_top1": val_top1,
        }
        torch.save(state, out_dir / "last.pt")
        if val_top1 > best_top1:
            best_top1 = val_top1
            bad_epochs = 0
            torch.save(state, out_dir / "best.pt")
            print(f"  saved best.pt (val_top1={best_top1:.4f})", flush=True)
        else:
            bad_epochs += 1
            if bad_epochs >= args.patience:
                print(f"early stopping after {bad_epochs} epochs without improvement")
                break

        torch.save(
            {
                **state,
                "optimizer": optimizer.state_dict(),
                "scheduler": scheduler.state_dict(),
            },
            out_dir / "last.pt",
        )

    history_file.close()
    print(f"done. best val_top1={best_top1:.4f}. checkpoints: {out_dir}")


if __name__ == "__main__":
    main()
