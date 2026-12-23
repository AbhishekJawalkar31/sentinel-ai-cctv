"""processors — Core anomaly-detection engine."""

from .motion_detector import MotionDetector
from .anomaly_scorer import AnomalyScorer
from .base_processor import BaseAnomalyProcessor

__all__ = ["MotionDetector", "AnomalyScorer", "BaseAnomalyProcessor"]
