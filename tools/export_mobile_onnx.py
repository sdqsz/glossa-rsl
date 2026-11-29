"""Export the mobile keypoint models to ONNX (fixed T)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from slovo.model import build_model

MODELS = [
    ("runs/kp_t20_s2024/best.pt", "kp_t20.onnx"),
    ("runs/kp_t24_s7/best.pt", "kp_t24.onnx"),
    ("runs/bukva/best.pt", "bukva.onnx"),
]


def export_one(ckpt_path: Path, out_path: Path) -> None:
    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    a = ckpt.get("args", {})
    T = int(a.get("T", 16))
    model = build_model(
        num_classes=len(ckpt["classes"]),
        num_frames=T,
        dim=int(a.get("dim", 256)),
        depth=int(a.get("depth", 4)),
        heads=int(a.get("heads", 8)),
        ff_dim=int(a.get("dim", 256)) * 2,
        dropout=float(a.get("dropout", 0.1)),
    )
    model.load_state_dict(ckpt["model"])
    model.eval()
    dummy = torch.randn(1, T, 75, 3)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(
        model,
        dummy,
        str(out_path),
        input_names=["kp"],
        output_names=["logits"],
        opset_version=17,
        do_constant_folding=True,
        dynamo=False,
    )
    with torch.no_grad():
        torch_out = model(dummy).numpy()
    sess = ort.InferenceSession(str(out_path), providers=["CPUExecutionProvider"])
    onnx_out = sess.run(None, {"kp": dummy.numpy()})[0]
    diff = float(np.abs(torch_out - onnx_out).max())
    print(f"{out_path.name}: T={T} classes={len(ckpt['classes'])} size={out_path.stat().st_size/1e6:.1f} MB max_diff={diff:.2e}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="models/mobile")
    args = p.parse_args()
    out = Path(args.out)
    for ckpt, name in MODELS:
        export_one(Path(ckpt), out / name)


if __name__ == "__main__":
    main()
