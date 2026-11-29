from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path

import cv2
import numpy as np
import torch

from .dataset import normalize_skeleton, temporal_resample
from .kp import KeypointExtractor
from .model import build_model


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Recognize a sign in a video / webcam.")
    p.add_argument("--root", type=str, default=".")
    p.add_argument("--checkpoint", type=str, required=True)
    p.add_argument("--video", type=str, default="")
    p.add_argument("--npz", type=str, default="")
    p.add_argument("--camera", type=int, default=-1, help="webcam index, e.g. 0")
    p.add_argument("--topk", type=int, default=5)
    p.add_argument("--device", type=str, default="cuda")
    p.add_argument("--pose-model", type=str, default="models/pose_landmarker_full.task")
    p.add_argument("--hand-model", type=str, default="models/hand_landmarker.task")
    p.add_argument("--swap-hands", action="store_true")
    return p.parse_args()


def load_model(checkpoint: str | Path, device: torch.device):
    ckpt = torch.load(checkpoint, map_location=device, weights_only=False)
    classes: list[str] = ckpt["classes"]
    args = ckpt.get("args", {})
    model = build_model(
        num_classes=len(classes),
        num_frames=int(args.get("T", 32)),
        dim=int(args.get("dim", 256)),
        depth=int(args.get("depth", 4)),
        heads=int(args.get("heads", 8)),
        ff_dim=int(args.get("dim", 256)) * 2,
        dropout=float(args.get("dropout", 0.1)),
    ).to(device)
    model.load_state_dict(ckpt["model"])
    model.eval()
    return model, classes, int(args.get("T", 32))


@torch.no_grad()
def predict(model, kp: np.ndarray, num_frames: int, device: torch.device, topk: int = 5):
    kp = normalize_skeleton(np.asarray(kp, dtype=np.float32))
    kp = temporal_resample(kp, num_frames, train=False)
    x = torch.from_numpy(kp).unsqueeze(0).to(device)
    probs = torch.softmax(model(x), dim=1)[0].cpu().numpy()
    order = np.argsort(probs)[::-1][:topk]
    return [(int(i), float(probs[i])) for i in order]


def print_topk(classes: list[str], preds, topk: int) -> None:
    for rank, (idx, prob) in enumerate(preds[:topk], 1):
        print(f"  {rank}. {classes[idx]:<30s} {prob * 100:6.2f}%")


def run_video(args, model, classes, num_frames, device) -> None:
    extractor = KeypointExtractor(args.pose_model, args.hand_model, swap_hands=args.swap_hands)
    try:
        result = extractor.extract_video(args.video)
    finally:
        extractor.close()
    print(f"frames={result.num_frames}  fps={result.target_fps:.1f}")
    preds = predict(model, result.kp, num_frames, device, args.topk)
    print_topk(classes, preds, args.topk)


def run_camera(args, model, classes, num_frames, device) -> None:
    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        raise RuntimeError(f"cannot open camera {args.camera}")
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    if fps <= 1 or fps > 240:
        fps = 30.0

    extractor = KeypointExtractor(args.pose_model, args.hand_model, swap_hands=args.swap_hands)
    buffer: deque[np.ndarray] = deque(maxlen=num_frames)
    frame_idx = 0
    last = ""
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            ts = int(frame_idx * 1000.0 / fps)
            buffer.append(extractor.extract_frame(frame, ts))
            frame_idx += 1

            if len(buffer) == num_frames and frame_idx % 5 == 0:
                preds = predict(model, np.stack(buffer), num_frames, device, args.topk)
                idx, prob = preds[0]
                if prob >= 0.25:
                    last = f"{classes[idx]}  {prob * 100:.0f}%"
                    print(f"{classes[idx]}  {prob * 100:.1f}%")
                else:
                    last = "..."
                for rank, (i, p) in enumerate(preds[:3], 1):
                    cv2.putText(
                        frame,
                        f"{rank}: {i:03d} {p * 100:.0f}%",
                        (10, 30 + 28 * rank),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (0, 255, 0),
                        2,
                        cv2.LINE_AA,
                    )
            cv2.putText(
                frame,
                last,
                (10, frame.shape[0] - 15),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (0, 255, 255),
                2,
                cv2.LINE_AA,
            )
            cv2.imshow("Slovo demo (q to quit)", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        extractor.close()
        cap.release()
        cv2.destroyAllWindows()


def main() -> None:
    args = parse_args()
    root = Path(args.root).resolve()
    device = torch.device(args.device if torch.cuda.is_available() or args.device == "cpu" else "cpu")
    model, classes, num_frames = load_model(root / args.checkpoint, device)

    if args.npz:
        with np.load(args.npz) as data:
            kp = np.asarray(data["kp"], dtype=np.float32)
        print(f"frames={len(kp)}")
        print_topk(classes, predict(model, kp, num_frames, device, args.topk), args.topk)
    elif args.video:
        run_video(args, model, classes, num_frames, device)
    elif args.camera >= 0:
        run_camera(args, model, classes, num_frames, device)
    else:
        raise SystemExit("specify --video, --npz or --camera")


if __name__ == "__main__":
    main()
