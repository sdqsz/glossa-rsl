from __future__ import annotations

import csv
import json
import random
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

NO_EVENT = "no_event"


def normalize_gloss(text: str) -> str:
    """Normalize a label.

    The dataset contains two one-letter classes in both cases ('с'/'С',
    'я'/'Я').  They are the same dactyl sign, so we merge them.  Multi-word
    labels are left untouched.
    """
    text = text.strip()
    if len(text) == 1:
        return text.upper()
    return text


@dataclass(frozen=True)
class Sample:
    video_id: str
    gloss: str
    user_id: str
    num_frames: int
    width: int
    height: int
    split: str
    path: Path


def read_annotations(root: Path) -> list[Sample]:
    root = Path(root)
    csv_path = root / "annotations.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"annotations.csv not found: {csv_path}")

    samples: list[Sample] = []
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        required = {"attachment_id", "text", "user_id", "height", "width", "length", "train"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"annotations.csv has no columns: {sorted(missing)}")

        for row in reader:
            split = "train" if row["train"].strip().lower() == "true" else "test"
            video_id = row["attachment_id"].strip()
            samples.append(
                Sample(
                    video_id=video_id,
                    gloss=normalize_gloss(row["text"]),
                    user_id=row["user_id"].strip(),
                    num_frames=int(float(row["length"])),
                    width=int(row["width"]),
                    height=int(row["height"]),
                    split=split,
                    path=root / split / f"{video_id}.mp4",
                )
            )
    return samples


def build_classes(samples: list[Sample], include_no_event: bool = False) -> list[str]:
    classes = sorted({s.gloss for s in samples if s.gloss != NO_EVENT})
    if include_no_event:
        classes.append(NO_EVENT)
    return classes


def split_train_val(
    samples: list[Sample],
    val_per_class: int = 1,
    seed: int = 42,
) -> tuple[list[Sample], list[Sample]]:
    """Stratified train/val split of the *train* part.

    `val_per_class` videos of every gloss go to validation.  At least two
    videos always stay in train (otherwise a class cannot be learned at all).
    """
    by_gloss: dict[str, list[Sample]] = defaultdict(list)
    for s in samples:
        if s.split == "train":
            by_gloss[s.gloss].append(s)

    rng = random.Random(seed)
    train: list[Sample] = []
    val: list[Sample] = []
    for gloss in sorted(by_gloss):
        items = by_gloss[gloss][:]
        rng.shuffle(items)
        n_val = min(val_per_class, max(0, len(items) - 2))
        val.extend(items[:n_val])
        train.extend(items[n_val:])
    return train, val


def write_manifest(
    samples: list[Sample],
    path: Path,
    root: Path,
    label_map: dict[str, int],
) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    root = Path(root)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["video_id", "gloss", "label", "user_id", "num_frames", "path"])
        for s in samples:
            try:
                rel = s.path.relative_to(root)
            except ValueError:
                rel = s.path
            writer.writerow(
                [s.video_id, s.gloss, label_map[s.gloss], s.user_id, s.num_frames, rel.as_posix()]
            )


def load_manifest(path: Path) -> list[dict]:
    path = Path(path)
    rows: list[dict] = []
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            row["label"] = int(row["label"])
            row["num_frames"] = int(row["num_frames"])
            rows.append(row)
    return rows


def load_classes(path: Path) -> list[str]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        return list(data["classes"])
    return list(data)


def save_classes(classes: list[str], path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"classes": classes}, f, ensure_ascii=False, indent=2)
