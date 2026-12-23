"""
base_processor.py — Abstract base class for anomaly processors.

Defines the interface that both the heuristic engine and any future
deep-learning model (CNN-LSTM, YOLOv8, etc.) must implement.
Swap implementations by changing which subclass is instantiated.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import numpy as np

from config import AnomalyType


@dataclass
class FrameResult:
    """Container for per-frame analysis output.

    Attributes:
        scores:     Mapping of each selected anomaly to its score (0.0–1.0).
        threat:     Aggregated threat score (0.0–1.0).
        contours:   List of detected contours (OpenCV format).
        bboxes:     List of bounding boxes ``(x, y, w, h)`` for overlay drawing.
        labels:     Human-readable label per bbox (e.g. "Motion Region").
        frame_idx:  Index of the frame in the video.
        timestamp:  Time in seconds.
    """
    scores: dict[AnomalyType, float] = field(default_factory=dict)
    threat: float = 0.0
    contours: list = field(default_factory=list)
    bboxes: list[tuple[int, int, int, int]] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    frame_idx: int = 0
    timestamp: float = 0.0


class BaseAnomalyProcessor(ABC):
    """Interface for anomaly detection processors.

    Parameters:
        selected_anomalies: Set of :class:`AnomalyType` to detect.
        sensitivity:        Detection sensitivity (0–100).
    """

    def __init__(
        self,
        selected_anomalies: set[AnomalyType],
        sensitivity: int = 50,
    ) -> None:
        self.selected_anomalies = selected_anomalies
        self.sensitivity = sensitivity

    @abstractmethod
    def process_frame(self, frame: np.ndarray, frame_idx: int, fps: float) -> FrameResult:
        """Analyse a single frame and return detection results.

        Args:
            frame:     BGR image (numpy array, dtype uint8).
            frame_idx: Zero-based frame index.
            fps:       Frames per second of the source video.

        Returns:
            A :class:`FrameResult` with scores, bounding boxes, etc.
        """
        ...

    @abstractmethod
    def reset(self) -> None:
        """Reset all internal state (call between videos)."""
        ...
