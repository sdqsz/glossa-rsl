from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from slovo.kp import KeypointExtractor, extract_to_npz  # noqa: E402
from slovo.labels import load_manifest  # noqa: E402

try:
    from tqdm import tqdm
except ImportError:  # pragma: no cover
    tqdm = None


_EXTRACTOR: KeypointExtractor | None = None
_TARGET_FPS = 15.0
_MAX_SIDE = 640


def _init_worker(pose_model: str, hand_model: str, swap_hands: bool, target_fps: float, max_side: float) -> None:
    global _EXTRACTOR, _TARGET_FPS, _MAX_SIDE
    import cv2

    cv2.setNumThreads(1)
    _EXTRACTOR = KeypointExtractor(pose_model, hand_model, swap_hands=swap_hands)
    _TARGET_FPS = target_fps
    _MAX_SIDE = int(max_side)


def _work(job: tuple[str, str]) -> tuple[str, bool, str]:
    video, out = job
    try:
        if _EXTRACTOR is None:
            raise RuntimeError("extractor is not initialized")
        extract_to_npz(_EXTRACTOR, video, out, target_fps=_TARGET_FPS, max_side=_MAX_SIDE)
        return out, True, ""
    except Exception as exc:  # noqa: BLE001
        return out, False, f"{type(exc).__name__}: {exc}"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Extract MediaPipe keypoints for all videos.")
    p.add_argument("--root", type=str, default=str(ROOT))
    p.add_argument("--data", type=str, default="data")
    p.add_argument("--out", type=str, default="keypoints")
    p.add_argument("--splits", nargs="+", default=["train", "val", "test"], choices=["train", "val", "test"])
    p.add_argument("--workers", type=int, default=min(8, max(1, (os.cpu_count() or 4) - 2)))
    p.add_argument("--target-fps", type=float, default=15.0)
    p.add_argument("--max-side", type=int, default=640)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--pose-model", type=str, default="models/pose_landmarker_full.task")
    p.add_argument("--hand-model", type=str, default="models/hand_landmarker.task")
    p.add_argument("--swap-hands", action="store_true")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    root = Path(args.root).resolve()
    out_dir = root / args.out

    pose_model = root / args.pose_model
    hand_model = root / args.hand_model
    for p in (pose_model, hand_model):
        if not p.exists():
            raise SystemExit(
                f"model not found: {p}\n"
                "Run: powershell -ExecutionPolicy Bypass -File scripts/download_models.ps1"
            )

    jobs: list[tuple[str, str]] = []
    for split in args.splits:
        manifest = root / args.data / f"{split}.csv"
        if not manifest.exists():
            raise SystemExit(f"manifest not found: {manifest} (run tools/prepare_data.py)")
        for row in load_manifest(manifest):
            video = root / row["path"]
            out = out_dir / Path(row["path"]).with_suffix(".npz")
            if out.exists() and not args.overwrite:
                continue
            jobs.append((str(video), str(out)))
            if args.limit and len(jobs) >= args.limit:
                break
        if args.limit and len(jobs) >= args.limit:
            break

    if not jobs:
        print("nothing to do: all keypoints already exist (use --overwrite to redo)")
        return

    print(f"videos to process: {len(jobs)}  workers: {args.workers}")
    out_dir.mkdir(parents=True, exist_ok=True)
    errors: list[tuple[str, str]] = []
    started = time.perf_counter()

    with ProcessPoolExecutor(
        max_workers=args.workers,
        initializer=_init_worker,
        initargs=(
            str(pose_model),
            str(hand_model),
            args.swap_hands,
            args.target_fps,
            args.max_side,
        ),
    ) as pool:
        futures = {pool.submit(_work, j): j for j in jobs}
        iterator = as_completed(futures)
        if tqdm is not None:
            iterator = tqdm(iterator, total=len(futures), unit="video")
        for done, future in enumerate(iterator, 1):
            try:
                out, ok, err = future.result()
            except Exception as exc:  # noqa: BLE001
                errors.append((futures[future][0], f"{type(exc).__name__}: {exc}"))
                continue
            if not ok:
                errors.append((futures[future][0], err))
            if tqdm is None and done % 100 == 0:
                elapsed = time.perf_counter() - started
                print(f"{done}/{len(jobs)}  {done / elapsed:.1f} video/s")

    elapsed = time.perf_counter() - started
    print(f"done in {elapsed / 60:.1f} min, errors: {len(errors)}")
    if errors:
        with open(out_dir / "_errors.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["video", "error"])
            w.writerows(errors)
        print(f"error log: {out_dir / '_errors.csv'}")


if __name__ == "__main__":
    main()
