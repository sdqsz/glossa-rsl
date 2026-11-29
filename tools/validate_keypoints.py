"""Validate .npz keypoint files after an interrupted extraction / crash.

Missing files are normal (extraction not finished yet).  Corrupt files are
removed with --delete-bad so that the next extraction run regenerates them.

    python tools/validate_keypoints.py --delete-bad
    python tools/extract_keypoints.py --workers 4
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from slovo.labels import load_manifest  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=str, default=str(ROOT))
    p.add_argument("--data", type=str, default="data")
    p.add_argument("--kp", type=str, default="keypoints")
    p.add_argument("--splits", nargs="+", default=["train", "val", "test"])
    p.add_argument("--delete-bad", action="store_true")
    p.add_argument("--require-complete", action="store_true")
    args = p.parse_args()

    root = Path(args.root).resolve()
    totals = {"valid": 0, "missing": 0, "corrupt": 0}
    for split in args.splits:
        manifest = root / args.data / f"{split}.csv"
        if not manifest.exists():
            continue
        valid = missing = corrupt = 0
        for row in load_manifest(manifest):
            npz = root / args.kp / Path(row["path"]).with_suffix(".npz")
            if not npz.exists():
                missing += 1
                continue
            try:
                with np.load(npz) as data:
                    kp = data["kp"]
                if kp.ndim != 3 or kp.shape[1] != 75 or kp.shape[0] == 0:
                    raise ValueError(f"bad shape {kp.shape}")
                valid += 1
            except Exception as exc:  # noqa: BLE001
                corrupt += 1
                print(f"CORRUPT {npz}  {type(exc).__name__}: {exc}")
                if args.delete_bad:
                    try:
                        npz.unlink(missing_ok=True)
                    except OSError as unlink_exc:
                        print(f"  could not delete (locked?): {unlink_exc}")
        print(f"{split:5s}  valid={valid:5d}  missing={missing:5d}  corrupt={corrupt:3d}")
        totals["valid"] += valid
        totals["missing"] += missing
        totals["corrupt"] += corrupt

    print(f"total  valid={totals['valid']}  missing={totals['missing']}  corrupt={totals['corrupt']}")
    if args.require_complete and (totals["missing"] or totals["corrupt"]):
        raise SystemExit(2)
    if totals["corrupt"] and not args.delete_bad:
        print("re-run with --delete-bad to remove corrupt files, then resume extraction")


if __name__ == "__main__":
    main()
