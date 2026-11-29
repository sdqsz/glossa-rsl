"""Download only the `trimmed/` part of the Bukva ZIP (3.4 GB instead of 27 GB).

The Bukva archive stores `original/` first and `trimmed/` at the end, followed
by the ZIP central directory.  So we fetch only the tail of the archive over
HTTP Range requests, then extract the trimmed videos locally.

Usage:
    python tools/download_bukva_trimmed.py
    python tools/download_bukva_trimmed.py --workers 8 --keep-tail
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

URL = "https://rndml-team-cv.obs.ru-moscow-1.hc.sbercloud.ru/datasets/bukva/bukva.zip"
# Offset of the first `trimmed/` local header in the remote archive.
TAIL_START = 23_685_900_418
TOTAL_SIZE = 27_077_262_907


def download_part(url: str, start: int, end: int, out: Path) -> int:
    tmp = out.with_suffix(".tmp")
    cmd = [
        "curl.exe",
        "-L",
        "--fail",
        "--retry",
        "3",
        "--silent",
        "--show-error",
        "-r",
        f"{start}-{end}",
        "-o",
        str(tmp),
        url,
    ]
    subprocess.run(cmd, check=True, timeout=1800, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    expected = end - start + 1
    actual = tmp.stat().st_size
    if actual != expected:
        raise IOError(f"short part: {actual} != {expected}")
    tmp.replace(out)
    return actual


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--url", default=URL)
    p.add_argument("--out", default="bukva")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--chunk-mb", type=int, default=64)
    p.add_argument("--keep-tail", action="store_true")
    args = p.parse_args()

    root = Path(args.out)
    parts_dir = root / "_parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    tail = root / "_tail.zip"

    free_gb = shutil.disk_usage(root).free / 1e9
    need_gb = (TOTAL_SIZE - TAIL_START) * 2 / 1e9 + 1.0
    print(f"free {free_gb:.1f} GB, need ~{need_gb:.1f} GB")
    if free_gb < need_gb:
        raise SystemExit("Not enough disk space. Free some space or use another drive.")

    n = max(1, args.workers)
    chunk = max(1, args.chunk_mb) * 1024 * 1024
    tail_size = TOTAL_SIZE - TAIL_START
    jobs = []
    idx = 0
    for start in range(TAIL_START, TOTAL_SIZE, chunk):
        end = min(TOTAL_SIZE - 1, start + chunk - 1)
        jobs.append((start, end, parts_dir / f"part_{idx:04d}.bin"))
        idx += 1

    print(f"downloading tail: {tail_size / 1e9:.2f} GB in {len(jobs)} chunks of {args.chunk_mb} MB")
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=n) as pool:
        futures = [pool.submit(download_part, args.url, s, e, o) for s, e, o in jobs]
        done = 0
        for fut in as_completed(futures):
            done += fut.result()
            print(f"  {done / 1e9:.2f} GB  ({done / tail_size * 100:.1f}%)", flush=True)

    print("combining parts...")
    with open(tail, "wb") as out:
        for _, _, path in jobs:
            with open(path, "rb") as f:
                shutil.copyfileobj(f, out, length=8 * 1024 * 1024)

    print("extracting trimmed/ ...")
    with zipfile.ZipFile(tail) as z:
        members = [
            i for i in z.infolist()
            if i.filename.startswith("trimmed/") or i.filename == "annotations.tsv"
        ]
        if not members:
            raise SystemExit("trimmed/ entries not found in tail archive")
        z.extractall(root, members=members)

    mp4 = list((root / "trimmed").glob("*.mp4"))
    print(f"done: {len(mp4)} trimmed videos, {sum(f.stat().st_size for f in mp4) / 1e9:.2f} GB")
    print(f"annotations: {root / 'annotations.tsv'}")

    shutil.rmtree(parts_dir, ignore_errors=True)
    if not args.keep_tail:
        tail.unlink(missing_ok=True)
    print(f"elapsed {(time.perf_counter() - started) / 60:.1f} min")


if __name__ == "__main__":
    main()
