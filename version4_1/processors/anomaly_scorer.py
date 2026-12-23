"""
anomaly_scorer.py — Heuristic anomaly scoring engine.

Five independent scorers, each consuming MotionData and returning a
normalised score in [0.0, 1.0].  A sensitivity multiplier scales the
internal thresholds so that higher sensitivity → lower thresholds →
more alerts.

Scorer                     Primary Signals Used
──────────────────────────────────────────────────────────────────
FightingScorer             Multiple high-motion regions in proximity
LoiteringScorer            Persistent foreground blobs over time
IntrusionScorer            Large frame-diff spike + fast optical flow
AbandonedObjectScorer      Static foreground blob with no motion
FallScorer                 Aspect-ratio change + motion→stillness
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from config import (
    AnomalyType,
    MIN_CONTOUR_AREA,
    LOITERING_WINDOW_FRAMES,
    ABANDONED_PERSIST_FRAMES,
    FALL_ASPECT_THRESHOLD,
    MOTION_SPIKE_RATIO,
    INTRUSION_MIN_MAG,
    INTRUSION_MIN_FLOW,
    INTRUSION_MIN_DURATION_SEC,
    FIGHTING_PROXIMITY_PX,
    FIGHTING_MIN_ACTIVITY,
    FIGHTING_MERGED_MIN_AREA,
    FIGHTING_MERGED_MIN_ACTIVITY,
    FIGHTING_MIN_DURATION_SEC,
    FALL_MIN_DURATION_SEC,
)
from processors.motion_detector import MotionData
from processors.base_processor import BaseAnomalyProcessor, FrameResult


# ═══════════════════════════════════════════════════════════════════════════════
# Helper utilities
# ═══════════════════════════════════════════════════════════════════════════════

def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    """Clamp *value* to [lo, hi]."""
    return max(lo, min(hi, value))


def _sensitivity_scale(sensitivity: int) -> float:
    """Convert 0-100 sensitivity to a threshold scale factor.

    Higher sensitivity → *lower* thresholds → easier to trigger.
    Returns a multiplier in [0.3, 2.0] (inverted: high sens → low mult).
    """
    # sens=0  → scale=2.0  (very hard to trigger)
    # sens=50 → scale=1.0  (neutral)
    # sens=100→ scale=0.3  (very easy to trigger)
    return 2.0 - 1.7 * (sensitivity / 100.0)


def _euclidean(p1: tuple[int, int], p2: tuple[int, int]) -> float:
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1])


class _DurationGate:
    """Suppress an anomaly score until it persists for ``min_duration_sec``."""

    def __init__(
        self,
        min_duration_sec: float,
        threshold: float = 0.50,
        grace_sec: float = 0.0,
    ) -> None:
        self._min_duration_sec = min_duration_sec
        self._threshold = threshold
        self._grace_sec = grace_sec
        self._active_start_ts: float | None = None
        self._last_above_ts: float | None = None
        self._frame_counter: int = 0

    def next_timestamp(self, timestamp: float | None) -> float:
        ts = self._frame_counter / 30.0 if timestamp is None else timestamp
        self._frame_counter += 1
        return ts

    def reset(self) -> None:
        self._active_start_ts = None
        self._last_above_ts = None

    def apply(self, raw_score: float, timestamp: float | None) -> float:
        ts = self.next_timestamp(timestamp)
        if raw_score >= self._threshold:
            if self._active_start_ts is None:
                self._active_start_ts = ts
            self._last_above_ts = ts
            if (ts - self._active_start_ts) < self._min_duration_sec:
                return 0.0
            return raw_score

        if (
            self._grace_sec > 0.0
            and self._last_above_ts is not None
            and (ts - self._last_above_ts) <= self._grace_sec
        ):
            return raw_score

        self.reset()
        return raw_score


# ═══════════════════════════════════════════════════════════════════════════════
# Individual Scorers
# ═══════════════════════════════════════════════════════════════════════════════

class _FightingScorer:
    """Detect fighting / physical violence.

    Heuristic: Detects high-energy altercations either between >=2 nearby
    foreground regions OR inside a large merged foreground region (when two
    people grapple/overlap and MOG2 merges their contours), using both
    frame-difference energy and optical-flow intensity.
    """

    def __init__(self, sensitivity: int) -> None:
        self._scale = _sensitivity_scale(sensitivity)
        self._gate = _DurationGate(FIGHTING_MIN_DURATION_SEC, grace_sec=0.25)

    def _roi_activity(self, md: MotionData, bbox: tuple[int, int, int, int]) -> float:
        """Compute combined diff-energy + optical-flow speed inside *bbox*."""
        x, y, w, h = bbox
        diff_val = 0.0
        flow_val = 0.0
        if md.diff_map is not None:
            roi = md.diff_map[y:y+h, x:x+w]
            if roi.size > 0:
                diff_val = float(np.mean(roi))
        if md.flow_magnitude is not None:
            f_roi = md.flow_magnitude[y:y+h, x:x+w]
            if f_roi.size > 0:
                flow_val = float(np.mean(f_roi))
        # Combine diff intensity and optical flow velocity
        return diff_val + 4.0 * flow_val

    def score(self, md: MotionData, timestamp: float | None = None) -> float:
        if not md.bboxes:
            return self._gate.apply(0.0, timestamp)

        region_activities = [self._roi_activity(md, b) for b in md.bboxes]
        threshold_px = max(40.0, FIGHTING_PROXIMITY_PX / self._scale)

        proximity_score = 0.0
        activity_score = 0.0

        min_pair_act = FIGHTING_MIN_ACTIVITY * self._scale
        if len(md.bboxes) >= 2:
            for i in range(len(md.centroids)):
                for j in range(i + 1, len(md.centroids)):
                    dist = _euclidean(md.centroids[i], md.centroids[j])
                    if dist < threshold_px:
                        combined_act = (region_activities[i] + region_activities[j]) * 0.5
                        if combined_act >= min_pair_act:
                            prox = 1.0 - (dist / threshold_px) * 0.5
                            proximity_score = max(proximity_score, prox)
                            activity_score = max(activity_score, combined_act)

        # Fallback for merged contours: two fighting people often merge into 1 large,
        # wide/turbulent bounding box with intense internal motion.
        if proximity_score == 0.0:
            for idx, (x, y, w, h) in enumerate(md.bboxes):
                area = w * h
                if area >= FIGHTING_MERGED_MIN_AREA:
                    act = region_activities[idx]
                    if act >= FIGHTING_MERGED_MIN_ACTIVITY * self._scale:
                        proximity_score = max(proximity_score, 0.60)
                        activity_score = max(activity_score, act)

        if proximity_score == 0.0:
            return self._gate.apply(0.0, timestamp)

        # Calibrated activity scale (independent of rolling fight average so long
        # fights stay high instead of self-canceling).
        activity_norm = _clamp((activity_score - 18.0 * self._scale) / (30.0 * self._scale))
        raw = _clamp(0.45 * proximity_score + 0.55 * activity_norm)
        return self._gate.apply(raw, timestamp)


class _LoiteringScorer:
    """Detect loitering / unauthorised presence.

    Heuristic: Track centroids over a rolling window. If any centroid
    remains within a small radius for an extended period, flag loitering.
    """

    def __init__(self, sensitivity: int) -> None:
        self._scale = _sensitivity_scale(sensitivity)
        self._window = LOITERING_WINDOW_FRAMES
        self._centroid_history: deque[list[tuple[int, int]]] = deque(maxlen=self._window)
        # Divide by _scale so lower sensitivity narrows the loitering radius (stricter)
        self._radius = max(15.0, 55.0 / self._scale)  # pixels

    def score(self, md: MotionData) -> float:
        self._centroid_history.append(list(md.centroids))

        min_history = max(45, self._window // 2)
        if len(self._centroid_history) < min_history or not md.centroids:
            return 0.0

        # For each current centroid, count how many past frames had a
        # centroid within `_radius`
        best_persistence = 0.0
        for cx, cy in md.centroids:
            nearby_count = 0
            for past_centroids in self._centroid_history:
                for px, py in past_centroids:
                    if _euclidean((cx, cy), (px, py)) < self._radius:
                        nearby_count += 1
                        break  # one match per frame is enough
            persistence = nearby_count / len(self._centroid_history)
            best_persistence = max(best_persistence, persistence)

        # Scale: persistence ≥ threshold → score approaching 1.0
        threshold = min(0.92, 0.7 * self._scale)
        if best_persistence >= threshold:
            raw = (best_persistence - threshold) / (1.0 - threshold + 1e-6)
            return _clamp(raw)
        return 0.0


class _IntrusionScorer:
    """Detect sudden intrusion / fast movement.

    Heuristic: A sudden spike in frame-difference magnitude combined
    with high optical-flow speed indicates rapid entry into the scene.
    """

    def __init__(self, sensitivity: int) -> None:
        self._scale = _sensitivity_scale(sensitivity)
        self._mag_history: deque[float] = deque(maxlen=60)
        self._flow_history: deque[float] = deque(maxlen=60)
        self._gate = _DurationGate(INTRUSION_MIN_DURATION_SEC, grace_sec=0.15)

    def score(self, md: MotionData, timestamp: float | None = None) -> float:
        self._mag_history.append(md.magnitude)
        self._flow_history.append(md.mean_flow_speed)

        if len(self._mag_history) < 15:
            return self._gate.apply(0.0, timestamp)

        # Require meaningful absolute motion so normal slow walking or camera
        # noise after a quiet period does not look like an infinite spike.
        min_mag = INTRUSION_MIN_MAG * self._scale
        min_flow = INTRUSION_MIN_FLOW * self._scale
        if md.magnitude < min_mag and md.mean_flow_speed < min_flow:
            return self._gate.apply(0.0, timestamp)

        # Compute baseline from prior frames with safe floors
        prior_mag = float(np.mean(list(self._mag_history)[:-1]))
        prior_flow = float(np.mean(list(self._flow_history)[:-1]))
        base_mag = max(prior_mag, 0.8)
        base_flow = max(prior_flow, 0.15)
        spike_thresh = max(1.5, MOTION_SPIKE_RATIO * self._scale)

        # Check for spike
        mag_spike = md.magnitude / base_mag
        flow_spike = md.mean_flow_speed / base_flow

        mag_score = _clamp((mag_spike - 1.0) / (spike_thresh - 1.0)) if mag_spike > 1.0 else 0.0
        flow_score = _clamp((flow_spike - 1.0) / (spike_thresh - 1.0)) if flow_spike > 1.0 else 0.0

        # Also factor in absolute flow speed (very fast movement)
        abs_flow_score = _clamp(md.mean_flow_speed / (5.0 * self._scale))

        raw = _clamp(0.35 * mag_score + 0.35 * flow_score + 0.30 * abs_flow_score)
        return self._gate.apply(raw, timestamp)


class _AbandonedObjectScorer:
    """Detect abandoned objects / bags.

    Heuristic: Find foreground blobs that persist across many frames
    but have very low associated motion (static objects).
    """

    def __init__(self, sensitivity: int) -> None:
        self._scale = _sensitivity_scale(sensitivity)
        self._persist_thresh = int(ABANDONED_PERSIST_FRAMES * self._scale)
        # Track static blob positions: grid-cell → frame count
        self._grid_size = 40  # pixels
        self._static_grid: dict[tuple[int, int], int] = {}
        self._motion_grid: dict[tuple[int, int], float] = {}

    def score(self, md: MotionData) -> float:
        # Determine which grid cells have foreground presence
        current_cells: set[tuple[int, int]] = set()
        for (x, y, w, h) in md.bboxes:
            cx, cy = x + w // 2, y + h // 2
            cell = (cx // self._grid_size, cy // self._grid_size)
            current_cells.add(cell)

            # Measure motion in the bbox region
            if md.diff_map is not None:
                roi = md.diff_map[y:y+h, x:x+w]
                motion = float(np.mean(roi)) if roi.size > 0 else 0.0
            else:
                motion = 0.0
            self._motion_grid[cell] = motion

        # Update persistence counters
        to_remove = []
        for cell in self._static_grid:
            if cell not in current_cells:
                # Blob disappeared — decay counter
                self._static_grid[cell] = max(0, self._static_grid[cell] - 2)
                if self._static_grid[cell] == 0:
                    to_remove.append(cell)
        for cell in to_remove:
            del self._static_grid[cell]
            self._motion_grid.pop(cell, None)

        for cell in current_cells:
            motion = self._motion_grid.get(cell, 0.0)
            if motion < 5.0:  # Very low motion → static object
                self._static_grid[cell] = self._static_grid.get(cell, 0) + 1
            else:
                # Moving object — reset or decay
                self._static_grid[cell] = max(0, self._static_grid.get(cell, 0) - 3)

        # Score: highest persistence ratio
        if not self._static_grid:
            return 0.0

        max_persist = max(self._static_grid.values())
        warmup = 0.6 * self._persist_thresh
        if max_persist <= warmup:
            return 0.0
        raw = _clamp((max_persist - warmup) / (self._persist_thresh - warmup + 1e-6))
        return raw


class _FallTrack:
    """Per-subject state for fall / medical emergency & two-wheeler slip detection."""

    def __init__(self, centroid: tuple[int, int]) -> None:
        self.centroid: tuple[int, int] = centroid
        self.missed: int = 0
        self.ar_history: deque[float] = deque(maxlen=60)
        self.h_history: deque[int] = deque(maxlen=60)
        self.w_history: deque[int] = deque(maxlen=60)
        self.cy_history: deque[int] = deque(maxlen=60)
        self.motion_history: deque[float] = deque(maxlen=45)
        self.flow_history: deque[float] = deque(maxlen=45)
        self.fallen_latch_frames: int = 0
        self.latched_score: float = 0.0

    def update(
        self,
        bbox: tuple[int, int, int, int],
        roi_motion: float,
        roi_flow: float,
        scale: float,
    ) -> float:
        x, y, w, h = bbox
        cx, cy = x + w // 2, y + h // 2
        self.centroid = (cx, cy)
        self.missed = 0
        ar = h / (w + 1e-6)  # > 1 = upright, < 1 = fallen/horizontal

        self.ar_history.append(ar)
        self.h_history.append(h)
        self.w_history.append(w)
        self.cy_history.append(cy)
        self.motion_history.append(roi_motion)
        self.flow_history.append(roi_flow)

        if len(self.ar_history) < 8:
            return 0.0

        # Subject must start upright (AR >= 1.00 — catches standing humans & upright
        # two-wheelers, while ignoring already-flat cars/buses).
        earlier_ar = list(self.ar_history)[:-3]
        baseline_ar = float(np.percentile(earlier_ar, 85)) if earlier_ar else ar
        if baseline_ar < 1.00 or (w * h) < 1000:
            self.fallen_latch_frames = 0
            self.latched_score = 0.0
            return 0.0

        current_ar = float(np.mean(list(self.ar_history)[-3:]))
        ar_drop = (baseline_ar - current_ar) / (baseline_ar + 1e-6)

        earlier_h = list(self.h_history)[:-3]
        baseline_h = float(np.percentile(earlier_h, 85)) if earlier_h else float(h)
        h_drop = (baseline_h - h) / (baseline_h + 1e-6)

        # In a real fall, horizontal width expands or holds (never shrinks like an occlusion)
        earlier_w = list(self.w_history)[:-3]
        baseline_w = float(np.median(earlier_w)) if earlier_w else float(w)
        width_preserved = w >= (0.95 * baseline_w)

        # Center of mass drops downward (larger y) when falling onto the ground
        earlier_cy = list(self.cy_history)[:-3]
        baseline_cy = float(np.median(earlier_cy)) if earlier_cy else float(cy)
        cy_drop = cy - baseline_cy  # positive = moved downward

        if not width_preserved or cy_drop < -5.0:
            self.fallen_latch_frames = 0
            self.latched_score = 0.0
            return 0.0

        # Require real fall motion prior to stillness/impact
        peak_flow = float(np.max(self.flow_history)) if self.flow_history else 0.0
        recent_motion = list(self.motion_history)
        peak_motion = float(np.max(recent_motion[:-3])) if len(recent_motion) > 3 else roi_motion
        if peak_flow < 1.0 and peak_motion < 5.0:
            self.fallen_latch_frames = 0
            self.latched_score = 0.0
            return 0.0

        cur_motion = float(np.mean(recent_motion[-3:]))
        motion_drop = 0.0
        if peak_motion > 2.5:
            motion_drop = _clamp(1.0 - cur_motion / (peak_motion + 1e-6))

        skid_burst = _clamp((peak_flow - 1.0) / (5.5 * scale))

        # Genuine >=35% posture collapse into a horizontal pose (AR <= 0.78)
        effective_ar_thresh = (FALL_ASPECT_THRESHOLD * 0.75) * scale
        collapse_signal = max(ar_drop, h_drop * 0.85)
        ar_score = _clamp(collapse_signal / effective_ar_thresh) if collapse_signal >= 0.35 else 0.0

        if ar_score < 0.45 or current_ar > 0.78:
            raw = 0.0
        else:
            # Require either deceleration-to-stillness or a skid/drop burst
            dynamics = max(motion_drop, skid_burst)
            if motion_drop < 0.30 and cy_drop < max(6.0, 0.08 * baseline_h):
                raw = 0.0
            else:
                raw = _clamp(0.65 * ar_score + 0.35 * dynamics)
                if raw < 0.55:
                    raw = 0.0

        # Short latch while subject remains clearly horizontal on the ground
        if raw >= 0.55:
            self.fallen_latch_frames = 25
            self.latched_score = max(self.latched_score, raw)
        elif self.fallen_latch_frames > 0 and current_ar <= 0.78:
            self.fallen_latch_frames -= 1
            raw = self.latched_score
        else:
            self.fallen_latch_frames = 0
            self.latched_score = 0.0

        return raw


class _FallScorer:
    """Detect falls / medical emergencies and two-wheeler road slips.

    Tracks each foreground subject independently so passing cars/buses do not
    mask a falling pedestrian or slipping two-wheeler.
    """

    def __init__(self, sensitivity: int) -> None:
        self._scale = _sensitivity_scale(sensitivity)
        self._tracks: list[_FallTrack] = []
        self._gate = _DurationGate(FALL_MIN_DURATION_SEC, grace_sec=0.25)

    def _roi_stats(
        self, md: MotionData, bbox: tuple[int, int, int, int]
    ) -> tuple[float, float]:
        x, y, w, h = bbox
        roi_motion = md.magnitude
        roi_flow = md.mean_flow_speed
        if md.diff_map is not None:
            roi = md.diff_map[y:y+h, x:x+w]
            if roi.size > 0:
                roi_motion = float(np.mean(roi))
        if md.flow_magnitude is not None:
            f_roi = md.flow_magnitude[y:y+h, x:x+w]
            if f_roi.size > 0:
                roi_flow = float(np.mean(f_roi))
        return roi_motion, roi_flow

    def score(self, md: MotionData, timestamp: float | None = None) -> float:
        if not md.bboxes:
            for tr in self._tracks:
                tr.missed += 1
            self._tracks = [tr for tr in self._tracks if tr.missed <= 10]
            return self._gate.apply(0.0, timestamp)

        # Match each bbox to its nearest existing track (<= 160 px)
        matched_tracks: set[int] = set()
        best_raw = 0.0

        for bbox in md.bboxes:
            if bbox[2] * bbox[3] < 800:
                continue
            cx, cy = bbox[0] + bbox[2] // 2, bbox[1] + bbox[3] // 2
            best_idx = -1
            best_dist = 160.0
            for idx, tr in enumerate(self._tracks):
                if idx in matched_tracks:
                    continue
                d = math.hypot(cx - tr.centroid[0], cy - tr.centroid[1])
                if d < best_dist:
                    best_dist = d
                    best_idx = idx

            if best_idx >= 0:
                matched_tracks.add(best_idx)
                tr = self._tracks[best_idx]
            else:
                tr = _FallTrack((cx, cy))
                self._tracks.append(tr)
                matched_tracks.add(len(self._tracks) - 1)

            roi_motion, roi_flow = self._roi_stats(md, bbox)
            best_raw = max(best_raw, tr.update(bbox, roi_motion, roi_flow, self._scale))

        for idx, tr in enumerate(self._tracks):
            if idx not in matched_tracks:
                tr.missed += 1
        self._tracks = [tr for tr in self._tracks if tr.missed <= 10]

        return self._gate.apply(best_raw, timestamp)


# ═══════════════════════════════════════════════════════════════════════════════
# Orchestrator
# ═══════════════════════════════════════════════════════════════════════════════

class AnomalyScorer(BaseAnomalyProcessor):
    """Orchestrates all heuristic scorers and produces aggregated results.

    This is the default processor used when no deep-learning model is loaded.
    """

    def __init__(
        self,
        selected_anomalies: set[AnomalyType],
        sensitivity: int = 25,
    ) -> None:
        super().__init__(selected_anomalies, sensitivity)
        self._ema_threat: float = 0.0
        self._ema_alpha: float = 0.45  # smooth single-frame noise spikes

        self._scorers: dict[AnomalyType, object] = {}
        if AnomalyType.FIGHTING in selected_anomalies:
            self._scorers[AnomalyType.FIGHTING] = _FightingScorer(sensitivity)
        if AnomalyType.LOITERING in selected_anomalies:
            self._scorers[AnomalyType.LOITERING] = _LoiteringScorer(sensitivity)
        if AnomalyType.INTRUSION in selected_anomalies:
            self._scorers[AnomalyType.INTRUSION] = _IntrusionScorer(sensitivity)
        if AnomalyType.ABANDONED_OBJ in selected_anomalies:
            self._scorers[AnomalyType.ABANDONED_OBJ] = _AbandonedObjectScorer(sensitivity)
        if AnomalyType.FALL in selected_anomalies:
            self._scorers[AnomalyType.FALL] = _FallScorer(sensitivity)

        self._motion_detector_ref = None  # set externally if needed

    # ──────────────────────────────────────────────────────────────────────
    def score_frame(
        self, md: MotionData, timestamp: float | None = None
    ) -> dict[AnomalyType, float]:
        """Run all selected scorers on the given MotionData.

        Returns a dict of anomaly_type → score (0.0–1.0).
        """
        scores: dict[AnomalyType, float] = {}
        for atype, scorer in self._scorers.items():
            if atype in (AnomalyType.FIGHTING, AnomalyType.INTRUSION, AnomalyType.FALL):
                scores[atype] = scorer.score(md, timestamp=timestamp)
            else:
                scores[atype] = scorer.score(md)
        return scores

    # ──────────────────────────────────────────────────────────────────────
    def aggregate(self, scores: dict[AnomalyType, float]) -> float:
        """Combine per-anomaly scores into a single smoothed threat score.

        Strategy: take the **maximum** of selected scores (worst-case), then
        apply exponential moving average smoothing to suppress single-frame spikes.
        """
        if not scores:
            return 0.0
        peak = max(scores.values())
        self._ema_threat = self._ema_alpha * peak + (1.0 - self._ema_alpha) * self._ema_threat
        return _clamp(self._ema_threat)

    # ──────────────────────────────────────────────────────────────────────
    def process_frame(
        self, frame: np.ndarray, frame_idx: int, fps: float
    ) -> FrameResult:
        """Convenience method conforming to BaseAnomalyProcessor interface.

        Note: this expects MotionData to be computed externally and passed
        via ``score_frame`` + ``aggregate``.  The ``app.py`` orchestrator
        calls ``MotionDetector.analyse`` first, then feeds data here.
        This method exists for interface compliance but is not the primary
        entry point in the heuristic pipeline.
        """
        return FrameResult(
            scores={},
            threat=0.0,
            frame_idx=frame_idx,
            timestamp=frame_idx / max(fps, 1.0),
        )

    # ──────────────────────────────────────────────────────────────────────
    def reset(self) -> None:
        """Re-initialise all scorers."""
        sens = self.sensitivity
        self._ema_threat = 0.0
        new_scorers: dict[AnomalyType, object] = {}
        for atype in self._scorers:
            if atype == AnomalyType.FIGHTING:
                new_scorers[atype] = _FightingScorer(sens)
            elif atype == AnomalyType.LOITERING:
                new_scorers[atype] = _LoiteringScorer(sens)
            elif atype == AnomalyType.INTRUSION:
                new_scorers[atype] = _IntrusionScorer(sens)
            elif atype == AnomalyType.ABANDONED_OBJ:
                new_scorers[atype] = _AbandonedObjectScorer(sens)
            elif atype == AnomalyType.FALL:
                new_scorers[atype] = _FallScorer(sens)
        self._scorers = new_scorers
