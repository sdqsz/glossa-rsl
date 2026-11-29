"""Local recognition backend for the Glossa le.codes app.

Run:
    uvicorn server.app:app --host 127.0.0.1 --port 8000

The le.codes app sends 3-8 camera photos; this service runs either our
keypoint ensemble or the official Slovo MViTv2 ONNX model.
"""
from __future__ import annotations

import ast
import base64
import json
import os
from pathlib import Path
from typing import List

import cv2
import numpy as np
import onnxruntime as ort
import torch
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from slovo.dataset import normalize_skeleton, temporal_resample
from slovo.kp import KeypointExtractor
from slovo.model import build_model

ROOT = Path(__file__).resolve().parents[1]
DEVICE = torch.device(os.environ.get("GLOSSA_DEVICE", "cuda" if torch.cuda.is_available() else "cpu"))
if DEVICE.type == "cuda" and not torch.cuda.is_available():
    DEVICE = torch.device("cpu")

# 1-2 vCPU servers: keep every runtime single- or dual-threaded. Two workers would
# load the models twice and fight for the same cores, so run one uvicorn worker.
THREADS = max(1, int(os.environ.get("GLOSSA_THREADS", "2")))
torch.set_num_threads(THREADS)
try:
    torch.set_num_interop_threads(1)
except RuntimeError:
    pass
SLOVO_ENABLED = os.environ.get("GLOSSA_SLOVO", "1").lower() not in {"0", "false", "no", "off"}
SLOVO_THREADS = max(1, int(os.environ.get("GLOSSA_SLOVO_THREADS", str(THREADS))))

app = FastAPI(title="Glossa RSL backend")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _load_kp_ensemble():
    meta = json.loads((ROOT / "runs/ensemble6_tta/weights.json").read_text(encoding="utf-8"))
    names = meta["models"]
    weights = np.array(meta["weights"], dtype=np.float32)
    models = []
    classes = None
    for name in names:
        ckpt_path = ROOT / "runs" / name / "best.pt"
        ckpt = torch.load(ckpt_path, map_location=DEVICE, weights_only=False)
        a = ckpt.get("args", {})
        model = build_model(
            num_classes=len(ckpt["classes"]),
            num_frames=int(a.get("T", 32)),
            dim=int(a.get("dim", 256)),
            depth=int(a.get("depth", 4)),
            heads=int(a.get("heads", 8)),
            ff_dim=int(a.get("dim", 256)) * 2,
            dropout=float(a.get("dropout", 0.1)),
        ).to(DEVICE)
        model.load_state_dict(ckpt["model"])
        model.eval()
        models.append((model, int(a.get("T", 32))))
        classes = ckpt["classes"]
    return models, weights, classes


KP_MODELS, KP_WEIGHTS, KP_CLASSES = _load_kp_ensemble()


def _load_bukva():
    ckpt = torch.load(ROOT / "runs/bukva/best.pt", map_location=DEVICE, weights_only=False)
    a = ckpt.get("args", {})
    model = build_model(
        num_classes=len(ckpt["classes"]),
        num_frames=int(a.get("T", 16)),
        dim=int(a.get("dim", 256)),
        depth=int(a.get("depth", 4)),
        heads=int(a.get("heads", 8)),
        ff_dim=int(a.get("dim", 256)) * 2,
        dropout=float(a.get("dropout", 0.1)),
    ).to(DEVICE)
    model.load_state_dict(ckpt["model"])
    model.eval()
    return model, int(a.get("T", 16)), ckpt["classes"]


BUKVA_MODEL, BUKVA_T, BUKVA_CLASSES = _load_bukva()
EXTRACTOR = KeypointExtractor(
    ROOT / "models/pose_landmarker_full.task",
    ROOT / "models/hand_landmarker.task",
)

_slov_src = ast.parse((ROOT / "models/slovo_constants.py").read_text(encoding="utf-8"))
SLOVO_CLASSES = ast.literal_eval(_slov_src.body[0].value)
SLOVO_SESSION = None
SLOVO_PROVIDER = "CPUExecutionProvider"
if SLOVO_ENABLED:
    _so = ort.SessionOptions()
    _so.log_severity_level = 3
    _so.intra_op_num_threads = SLOVO_THREADS
    _so.inter_op_num_threads = 1
    _providers = ["CPUExecutionProvider"]
    if os.environ.get("GLOSSA_SLOVO_PROVIDER", "cpu").lower() == "cuda":
        if "CUDAExecutionProvider" in ort.get_available_providers():
            _providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
            SLOVO_PROVIDER = "CUDAExecutionProvider"
    SLOVO_SESSION = ort.InferenceSession(
        str(ROOT / "models/slovo_mvit32-2.onnx"),
        sess_options=_so,
        providers=_providers,
    )
SLOVO_MEAN = np.array([123.675, 116.28, 103.53], dtype=np.float32)
SLOVO_STD = np.array([58.395, 57.12, 57.375], dtype=np.float32)


def decode_images(images: List[UploadFile]) -> list[np.ndarray]:
    frames = []
    for up in images:
        data = np.frombuffer(up.file.read(), dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if img is not None:
            frames.append(img)
    if not frames:
        raise ValueError("no readable images")
    return frames


def predict_ours(frames: list[np.ndarray], topk: int = 5):
    kps = [EXTRACTOR.extract_frame(f, i * 100) for i, f in enumerate(frames)]
    kp = normalize_skeleton(np.stack(kps))
    total = np.zeros(len(KP_CLASSES), dtype=np.float32)
    with torch.no_grad():
        for (model, T), w in zip(KP_MODELS, KP_WEIGHTS):
            x = temporal_resample(kp, T, train=False)
            tensor = torch.from_numpy(x).unsqueeze(0).to(DEVICE)
            p = torch.softmax(model(tensor), dim=1)[0].cpu().numpy()
            total += float(w) * p
    order = np.argsort(total)[::-1][:topk]
    return [(KP_CLASSES[int(i)], float(total[i])) for i in order]


def predict_bukva(frames: list[np.ndarray], topk: int = 5):
    kps = [EXTRACTOR.extract_frame(f, i * 100) for i, f in enumerate(frames)]
    kp = normalize_skeleton(np.stack(kps))
    x = temporal_resample(kp, BUKVA_T, train=False)
    with torch.no_grad():
        p = torch.softmax(BUKVA_MODEL(torch.from_numpy(x).unsqueeze(0).to(DEVICE)), dim=1)[0].cpu().numpy()
    order = np.argsort(p)[::-1][:topk]
    return [(BUKVA_CLASSES[int(i)], float(p[i])) for i in order]


def letterbox(img: np.ndarray, size: int = 224) -> np.ndarray:
    h, w = img.shape[:2]
    r = min(size / h, size / w)
    nw, nh = int(round(w * r)), int(round(h * r))
    img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    dw, dh = (size - nw) / 2, (size - nh) / 2
    return cv2.copyMakeBorder(
        img,
        int(round(dh - 0.1)),
        int(round(dh + 0.1)),
        int(round(dw - 0.1)),
        int(round(dw + 0.1)),
        cv2.BORDER_CONSTANT,
        value=(114, 114, 114),
    )


def predict_slovo(frames: list[np.ndarray], topk: int = 5):
    if SLOVO_SESSION is None:
        raise RuntimeError("Slovo is disabled (GLOSSA_SLOVO=0)")
    idx = np.linspace(0, len(frames) - 1, 32).round().astype(int)
    batch = []
    for i in idx:
        rgb = cv2.cvtColor(frames[int(i)], cv2.COLOR_BGR2RGB)
        x = letterbox(rgb).astype(np.float32)
        x = (x - SLOVO_MEAN) / SLOVO_STD
        batch.append(np.transpose(x, [2, 0, 1]))
    x = np.stack(batch, axis=1)[None][None].astype(np.float32)
    out = SLOVO_SESSION.run(None, {"input": x})[0][0]
    order = np.argsort(out)[::-1][: topk + 3]
    result = []
    for i in order:
        word = SLOVO_CLASSES[int(i)]
        if word == "---":
            continue
        result.append((word, float(out[int(i)])))
        if len(result) >= topk:
            break
    return result


@app.get("/health")
def health():
    return {
        "ok": True,
        "device": str(DEVICE),
        "threads": THREADS,
        "models": {"ours": True, "bukva": True, "slovo": SLOVO_SESSION is not None},
        "slovo_provider": SLOVO_PROVIDER,
    }


class JsonRequest(BaseModel):
    model: str = "ours"
    images: list[str]
    topk: int = 5


@app.post("/recognize-json")
def recognize_json(req: JsonRequest):
    frames = []
    for item in req.images:
        if "," in item and item.startswith("data:"):
            item = item.split(",", 1)[1]
        data = np.frombuffer(base64.b64decode(item), dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if img is not None:
            frames.append(img)
    if not frames:
        return {"ok": False, "error": "no readable images"}
    if req.model == "slovo":
        if SLOVO_SESSION is None:
            return {"ok": False, "error": "slovo disabled on this server (CPU-only profile)"}
        preds = predict_slovo(frames, req.topk)
    elif req.model == "ours":
        preds = predict_ours(frames, req.topk)
    elif req.model == "bukva":
        preds = predict_bukva(frames, req.topk)
    else:
        return {"ok": False, "error": f"unknown model: {req.model}"}
    return {
        "ok": True,
        "model": req.model,
        "frames": len(frames),
        "top": [{"word": w, "score": s} for w, s in preds],
        "text": preds[0][0] if preds else "",
    }


@app.post("/recognize")
async def recognize(
    images: List[UploadFile] = File(...),
    model: str = Form("ours"),
    topk: int = Form(5),
):
    frames = decode_images(images)
    if model == "slovo":
        if SLOVO_SESSION is None:
            return {"ok": False, "error": "slovo disabled on this server (CPU-only profile)"}
        preds = predict_slovo(frames, topk)
    elif model == "ours":
        preds = predict_ours(frames, topk)
    elif model == "bukva":
        preds = predict_bukva(frames, topk)
    else:
        return {"ok": False, "error": f"unknown model: {model}"}
    return {
        "ok": True,
        "model": model,
        "frames": len(frames),
        "top": [{"word": w, "score": s} for w, s in preds],
        "text": preds[0][0] if preds else "",
    }
