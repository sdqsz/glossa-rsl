"""Cache uniformly sampled RGB frames for the RGB branch.

Output: frames/<split>/<video_id>.npy, uint8 (T, size, size, 3), RGB, letterboxed.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from slovo.labels import load_manifest  # noqa: E402

try:
    from tqdm import tqdm
except ImportError:  # pragma: no cover
    tqdm = None


def _bbox_from_keypoints(kp_path: str) -> tuple[float, float, float, float] | None:
    try:
        with np.load(kp_path) as data:
            kp = np.asarray(data["kp"], dtype=np.float32)
        # upper body (head/shoulders/arms/hips) + both hands, no legs
        pts = np.concatenate([kp[:, :24, :], kp[:, 33:, :]], axis=1).reshape(-1, 3)
        pts = pts[pts[:, 2] > 0.2]
        if len(pts) < 5:
            return None
        lo = pts[:, :2].min(axis=0)
        hi = pts[:, :2].max(axis=0)
        w, h = hi - lo
        if w < 0.05 or h < 0.05:
            return None
        cx, cy = (lo + hi) / 2
        side = max(w, h) * 1.25
        x0 = max(0.0, cx - side / 2)
        y0 = max(0.0, cy - side / 2)
        x1 = min(1.0, cx + side / 2)
        y1 = min(1.0, cy + side / 2)
        if (x1 - x0) < 0.1 or (y1 - y0) < 0.1:
            return None
        return x0, y0, x1, y1
    except Exception:  # noqa: BLE001
        return None


def _crop(frame_bgr: np.ndarray, bbox: tuple[float, float, float, float], size: int) -> np.ndarray:
    h, w = frame_bgr.shape[:2]
    x0, y0, x1, y1 = bbox
    left, right = int(x0 * w), int(x1 * w)
    top, bottom = int(y0 * h), int(y1 * h)
    left, right = max(0, left), min(w, right)
    top, bottom = max(0, top), min(h, bottom)
    if right - left < 8 or bottom - top < 8:
        return _letterbox(frame_bgr, size)
    crop = frame_bgr[top:bottom, left:right]
    crop = cv2.resize(crop, (size, size), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)


def _extract(
    video: str,
    out: str,
    kp_path: str,
    num_frames: int,
    size: int,
    crop_mode: str,
) -> tuple[str, bool, str]:
    try:
        bbox = _bbox_from_keypoints(kp_path) if crop_mode == "person" else None
        cap = cv2.VideoCapture(video)
        if not cap.isOpened():
            raise RuntimeError("cannot open video")
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if total <= 0:
            total = 100000

        targets = set(np.linspace(0, max(0, total - 1), num_frames).round().astype(int).tolist())
        frames: list[np.ndarray] = []
        idx = 0
        while True:
            ok = cap.grab()
            if not ok:
                break
            if idx in targets:
                ok, frame = cap.retrieve()
                if not ok:
                    break
                if bbox is not None:
                    frames.append(_crop(frame, bbox, size))
                else:
                    frames.append(_letterbox(frame, size))
            idx += 1
        cap.release()

        if not frames:
            raise RuntimeError("no frames decoded")
        while len(frames) < num_frames:
            frames.append(frames[-1])
        arr = np.stack(frames[:num_frames]).astype(np.uint8)
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        np.save(out, arr)
        return out, True, ""
    except Exception as exc:  # noqa: BLE001
        return out, False, f"{type(exc).__name__}: {exc}"


def _letterbox(frame_bgr: np.ndarray, size: int) -> np.ndarray:
    h, w = frame_bgr.shape[:2]
    scale = size / float(max(h, w))
    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    resized = cv2.resize(frame_bgr, (nw, nh), interpolation=cv2.INTER_AREA)
    canvas = np.zeros((size, size, 3), dtype=np.uint8)
    top = (size - nh) // 2
    left = (size - nw) // 2
    canvas[top : top + nh, left : left + nw] = resized
    return cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)


def _init_worker() -> None:
    cv2.setNumThreads(1)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=str, default=str(ROOT))
    p.add_argument("--data", type=str, default="data")
    p.add_argument("--out", type=str, default="frames")
    p.add_argument("--splits", nargs="+", default=["train", "val", "test"])
    p.add_argument("--frames", type=int, default=24)
    p.add_argument("--size", type=int, default=160)
    p.add_argument("--crop", type=str, default="person", choices=["person", "letterbox"])
    p.add_argument("--workers", type=int, default=min(14, max(1, (os.cpu_count() or 4) - 2)))
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--overwrite", action="store_true")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    root = Path(args.root).resolve()
    out_dir = root / args.out

    jobs = []
    for split in args.splits:
        manifest = root / args.data / f"{split}.csv"
        if not manifest.exists():
            raise SystemExit(f"manifest not found: {manifest}")
        for row in load_manifest(manifest):
            out = out_dir / Path(row["path"]).with_suffix(".npy")
            if out.exists() and not args.overwrite:
                continue
            kp = root / "keypoints" / Path(row["path"]).with_suffix(".npz")
            jobs.append((str(root / row["path"]), str(out), str(kp)))
            if args.limit and len(jobs) >= args.limit:
                break
        if args.limit and len(jobs) >= args.limit:
            break

    if not jobs:
        print("nothing to do")
        return

    print(f"frames to extract: {len(jobs)}  workers: {args.workers}  size: {args.size}")
    errors = []
    started = time.perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers, initializer=_init_worker) as pool:
        futures = {
            pool.submit(_extract, v, o, k, args.frames, args.size, args.crop): (v, o)
            for v, o, k in jobs
        }
        iterator = as_completed(futures)
        if tqdm is not None:
            iterator = tqdm(iterator, total=len(futures), unit="video")
        for done, future in enumerate(iterator, 1):
            try:
                _, ok, err = future.result()
            except Exception as exc:  # noqa: BLE001
                errors.append((futures[future][0], f"{type(exc).__name__}: {exc}"))
                continue
            if not ok:
                errors.append((futures[future][0], err))
            if tqdm is None and done % 100 == 0:
                print(f"{done}/{len(jobs)}  {done / (time.perf_counter() - started):.1f}/s")

    print(f"done in {(time.perf_counter() - started) / 60:.1f} min, errors: {len(errors)}")
    if errors:
        with open(out_dir / "_errors.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["video", "error"])
            w.writerows(errors)


if __name__ == "__main__":
    main()
