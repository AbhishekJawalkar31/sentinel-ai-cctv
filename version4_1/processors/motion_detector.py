"""
motion_detector.py — Low-level motion analysis using OpenCV.

Provides three complementary signals that the anomaly scorers consume:
  1. Frame differencing  → raw motion magnitude per pixel.
  2. Dense optical flow   → velocity vectors (Farnebäck method).
  3. Background subtraction (MOG2) → foreground mask + contours.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from config import (
    OPTICAL_FLOW_PARAMS,
    MOG2_HISTORY,
    MOG2_VAR_THRESHOLD,
    MOG2_DETECT_SHADOWS,
    MIN_CONTOUR_AREA,
)


@dataclass
class MotionData:
    """Container for one frame's motion analysis results.

    Attributes:
        magnitude:         Scalar mean motion magnitude for the whole frame.
        diff_map:          Per-pixel absolute frame difference (grayscale).
        flow:              Dense optical flow array (H×W×2: dx, dy).
        flow_magnitude:    Per-pixel flow speed.
        mean_flow_speed:   Scalar mean flow speed.
        fg_mask:           Binary foreground mask from MOG2.
        contours:          List of significant contours from the fg mask.
        bboxes:            Bounding rects ``(x, y, w, h)`` for each contour.
        centroids:         Centroid ``(cx, cy)`` for each contour.
    """
    magnitude: float = 0.0
    diff_map: np.ndarray | None = None
    flow: np.ndarray | None = None
    flow_magnitude: np.ndarray | None = None
    mean_flow_speed: float = 0.0
    fg_mask: np.ndarray | None = None
    contours: list = field(default_factory=list)
    bboxes: list[tuple[int, int, int, int]] = field(default_factory=list)
    centroids: list[tuple[int, int]] = field(default_factory=list)


class MotionDetector:
    """Extracts motion features from sequential video frames.

    Usage::

        detector = MotionDetector()
        for frame in frames:
            data = detector.analyse(frame)
            # … feed data into AnomalyScorer
    """

    def __init__(self) -> None:
        self._prev_gray: np.ndarray | None = None
        self._bg_sub = cv2.createBackgroundSubtractorMOG2(
            history=MOG2_HISTORY,
            varThreshold=MOG2_VAR_THRESHOLD,
            detectShadows=MOG2_DETECT_SHADOWS,
        )
        # Morphology kernel for cleaning fg mask
        self._kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))

    # ──────────────────────────────────────────────────────────────────────
    def analyse(self, frame: np.ndarray) -> MotionData:
        """Run the full motion analysis pipeline on *frame* (BGR)."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (21, 21), 0)

        data = MotionData()

        # 1. Frame differencing
        if self._prev_gray is not None:
            diff = cv2.absdiff(self._prev_gray, gray)
            data.diff_map = diff
            data.magnitude = float(np.mean(diff))
        else:
            data.diff_map = np.zeros_like(gray)
            data.magnitude = 0.0

        # 2. Dense optical flow (Farnebäck)
        if self._prev_gray is not None:
            flow = cv2.calcOpticalFlowFarneback(
                self._prev_gray, gray, None, **OPTICAL_FLOW_PARAMS
            )
            mag, _ = cv2.cartToPolar(flow[..., 0], flow[..., 1])
            data.flow = flow
            data.flow_magnitude = mag
            data.mean_flow_speed = float(np.mean(mag))
        else:
            h, w = gray.shape
            data.flow = np.zeros((h, w, 2), dtype=np.float32)
            data.flow_magnitude = np.zeros((h, w), dtype=np.float32)
            data.mean_flow_speed = 0.0

        # 3. Background subtraction (MOG2)
        fg_raw = self._bg_sub.apply(frame)
        # Remove shadows (value 127) — keep only definite foreground (255)
        _, fg_mask = cv2.threshold(fg_raw, 200, 255, cv2.THRESH_BINARY)
        # Morphological close to fill holes, then open to remove noise
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, self._kernel, iterations=2)
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, self._kernel, iterations=1)
        data.fg_mask = fg_mask

        # 4. Contour extraction
        contours, _ = cv2.findContours(
            fg_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        significant = [c for c in contours if cv2.contourArea(c) >= MIN_CONTOUR_AREA]
        data.contours = significant

        bboxes: list[tuple[int, int, int, int]] = []
        centroids: list[tuple[int, int]] = []
        for c in significant:
            x, y, w, h = cv2.boundingRect(c)
            bboxes.append((x, y, w, h))
            centroids.append((x + w // 2, y + h // 2))
        data.bboxes = bboxes
        data.centroids = centroids

        # Update previous frame
        self._prev_gray = gray
        return data

    # ──────────────────────────────────────────────────────────────────────
    def reset(self) -> None:
        """Clear internal state for a new video."""
        self._prev_gray = None
        self._bg_sub = cv2.createBackgroundSubtractorMOG2(
            history=MOG2_HISTORY,
            varThreshold=MOG2_VAR_THRESHOLD,
            detectShadows=MOG2_DETECT_SHADOWS,
        )
