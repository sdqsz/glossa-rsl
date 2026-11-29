from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

POSE_N = 33
HAND_N = 21
TOTAL_N = POSE_N + 2 * HAND_N  # 75

# MediaPipe pose landmark indices.
L_SHOULDER, R_SHOULDER = 11, 12
L_WRIST, R_WRIST = 15, 16


@dataclass
class VideoKeypoints:
    kp: np.ndarray  # (T, 75, 3) float32: x, y, confidence
    src_fps: float
    target_fps: float
    num_frames: int


class KeypointExtractor:
    """MediaPipe Tasks: pose + two hands -> (T, 75, 3) keypoints.

    Layout of the 75 points:
        0..32   pose landmarks (x, y, visibility)
        33..53  left hand (x, y, 1 if detected else 0)
        54..74  right hand

    Coordinates are normalized to [0, 1] by MediaPipe.
    """

    def __init__(
        self,
        pose_model: str | Path = "models/pose_landmarker_full.task",
        hand_model: str | Path = "models/hand_landmarker.task",
        swap_hands: bool = False,
    ) -> None:
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision

        pose_model = Path(pose_model)
        hand_model = Path(hand_model)
        for p in (pose_model, hand_model):
            if not p.exists():
                raise FileNotFoundError(
                    f"MediaPipe model not found: {p}\n"
                    "Run:  powershell -ExecutionPolicy Bypass -File scripts/download_models.ps1"
                )

        self._mp = mp
        self._vision = vision
        self._swap_hands = swap_hands

        pose_opts = vision.PoseLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(pose_model)),
            running_mode=vision.RunningMode.VIDEO,
            num_poses=1,
            min_pose_detection_confidence=0.4,
            min_pose_presence_confidence=0.4,
            min_tracking_confidence=0.4,
            output_segmentation_masks=False,
        )
        hand_opts = vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(hand_model)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.4,
            min_hand_presence_confidence=0.4,
            min_tracking_confidence=0.4,
        )
        self._pose = vision.PoseLandmarker.create_from_options(pose_opts)
        self._hand = vision.HandLandmarker.create_from_options(hand_opts)
        # MediaPipe VIDEO mode requires timestamps to grow for the whole
        # lifetime of a landmarker.  A worker reuses one extractor for many
        # videos, so timestamps are made globally monotonic here.
        self._last_ts = -1

    def close(self) -> None:
        for obj in (getattr(self, "_pose", None), getattr(self, "_hand", None)):
            if obj is not None:
                obj.close()

    # ------------------------------------------------------------------
    def extract_frame(self, frame_bgr: np.ndarray, timestamp_ms: int) -> np.ndarray:
        """One BGR frame -> (75, 3) keypoints."""
        timestamp_ms = int(timestamp_ms)
        if timestamp_ms <= self._last_ts:
            timestamp_ms = self._last_ts + 1000
        self._last_ts = timestamp_ms

        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        rgb = np.ascontiguousarray(rgb)
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)

        out = np.zeros((TOTAL_N, 3), dtype=np.float32)

        pose_res = self._pose.detect_for_video(image, int(timestamp_ms))
        if pose_res.pose_landmarks:
            lm = pose_res.pose_landmarks[0]
            for i, p in enumerate(lm[:POSE_N]):
                out[i] = (p.x, p.y, getattr(p, "visibility", 0.0) or 0.0)

        hand_res = self._hand.detect_for_video(image, int(timestamp_ms))
        if hand_res.hand_landmarks:
            for lms, handed in zip(hand_res.hand_landmarks, hand_res.handedness):
                name = handed[0].category_name if handed else "Right"
                if self._swap_hands:
                    name = "Left" if name == "Right" else "Right"
                # MediaPipe may return two hands of the same label; keep the
                # one with the larger bounding box (usually the closer hand).
                offset = 33 if name == "Left" else 54
                pts = np.array(
                    [[p.x, p.y, 1.0] for p in lms[:HAND_N]], dtype=np.float32
                )
                cur = out[offset : offset + HAND_N]
                if cur[:, 2].sum() == 0:
                    out[offset : offset + HAND_N] = pts
                else:
                    def _area(x: np.ndarray) -> float:
                        return float(
                            (x[:, 0].max() - x[:, 0].min())
                            * (x[:, 1].max() - x[:, 1].min())
                        )

                    if _area(pts) > _area(cur):
                        out[offset : offset + HAND_N] = pts
        return out

    # ------------------------------------------------------------------
    def extract_video(
        self,
        video_path: str | Path,
        target_fps: float = 15.0,
        max_side: int = 640,
        max_frames: int = 600,
    ) -> VideoKeypoints:
        video_path = Path(video_path)
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            raise RuntimeError(f"cannot open video: {video_path}")

        src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        if not math.isfinite(src_fps) or src_fps <= 0 or src_fps > 240:
            src_fps = 30.0
        stride = max(1, int(round(src_fps / float(target_fps))))

        frames: list[np.ndarray] = []
        timestamps: list[int] = []
        idx = 0
        try:
            while len(frames) < max_frames:
                ok = cap.grab()
                if not ok:
                    break
                if idx % stride == 0:
                    ok, frame = cap.retrieve()
                    if not ok:
                        break
                    h, w = frame.shape[:2]
                    scale = min(1.0, max_side / float(max(h, w)))
                    if scale < 1.0:
                        frame = cv2.resize(
                            frame,
                            (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                            interpolation=cv2.INTER_AREA,
                        )
                    frames.append(frame)
                    timestamps.append(int(round(idx * 1000.0 / src_fps)))
                idx += 1
        finally:
            cap.release()

        if not frames:
            raise RuntimeError(f"no frames decoded: {video_path}")

        kp = np.stack(
            [self.extract_frame(f, ts) for f, ts in zip(frames, timestamps)], axis=0
        )
        return VideoKeypoints(
            kp=kp.astype(np.float32),
            src_fps=src_fps,
            target_fps=src_fps / stride,
            num_frames=len(frames),
        )


def extract_to_npz(
    extractor: KeypointExtractor,
    video_path: str | Path,
    out_path: str | Path,
    target_fps: float = 15.0,
    max_side: int = 640,
) -> None:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result = extractor.extract_video(video_path, target_fps=target_fps, max_side=max_side)
    np.savez_compressed(
        out_path,
        kp=result.kp.astype(np.float16),
        src_fps=np.float32(result.src_fps),
        target_fps=np.float32(result.target_fps),
        num_frames=np.int32(result.num_frames),
    )
