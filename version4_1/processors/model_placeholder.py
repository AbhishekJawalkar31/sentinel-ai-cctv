"""
model_placeholder.py — Stub for a deep-learning anomaly processor.

This module exists as a clean plug-in point.  Replace the body of
``process_frame`` with actual inference (e.g. YOLOv8 + CNN-LSTM)
when model weights become available.

Expected model I/O contract
----------------------------
Input :  BGR frame (H×W×3 uint8), resized to PROCESSING_WIDTH.
Output:  FrameResult with per-anomaly scores and bounding boxes.

Recommended architectures
--------------------------
* **Spatial**:  YOLOv8 or RT-DETR for object detection + pose estimation.
* **Temporal**: CNN-LSTM or Video Transformer (TimeSformer / VideoMAE)
               operating on sliding windows of 16–64 frames.
* **Training data**: UCF-Crime, CHAD, ShanghaiTech Campus, UBI-Fights.
"""

from __future__ import annotations

import numpy as np

from config import AnomalyType
from processors.base_processor import BaseAnomalyProcessor, FrameResult


class DeepLearningProcessor(BaseAnomalyProcessor):
    """Placeholder deep-learning anomaly processor.

    .. warning::
       This class currently returns zeroed-out results.  To activate it:
       1. Load your model weights in ``__init__``.
       2. Implement frame-level inference in ``process_frame``.
       3. Update ``app.py`` to instantiate this class instead of the
          heuristic ``AnomalyScorer`` pipeline.
    """

    def __init__(
        self,
        selected_anomalies: set[AnomalyType],
        sensitivity: int = 50,
        weights_path: str | None = None,
    ) -> None:
        super().__init__(selected_anomalies, sensitivity)
        self.weights_path = weights_path
        # TODO: Load model weights here
        # Example:
        # from ultralytics import YOLO
        # self.yolo = YOLO(weights_path)
        # self.lstm = load_lstm_model(...)

    def process_frame(
        self, frame: np.ndarray, frame_idx: int, fps: float
    ) -> FrameResult:
        """Run DL inference on a single frame.

        TODO — Replace this stub with actual model inference:
        1. Run YOLOv8 on *frame* → detections with bounding boxes.
        2. Feed a temporal buffer of features into CNN-LSTM → anomaly scores.
        3. Map model outputs to AnomalyType scores.
        """
        return FrameResult(
            scores={at: 0.0 for at in self.selected_anomalies},
            threat=0.0,
            frame_idx=frame_idx,
            timestamp=frame_idx / max(fps, 1.0),
        )

    def reset(self) -> None:
        """Reset temporal buffers between videos.

        TODO — Clear any rolling feature buffers, hidden states, etc.
        """
        pass
