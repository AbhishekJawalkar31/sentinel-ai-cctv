"""
calibration_service.py — Adaptive threshold calibration engine for SENTINEL AI.

Provides both:
1. Pure, independently testable threshold computation logic
   (``compute_calibrated_threshold``) with bounded step adjustments,
   minimum decisive sample requirements, and strict exclusion of
   ``Uncertain`` feedback.
2. Async SQLAlchemy persistence helpers for per-camera, per-category
   calibration state and audit history.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import (
    CALIBRATION_MAX_STEP_DOWN,
    CALIBRATION_MAX_STEP_UP,
    CALIBRATION_MAX_THRESHOLD,
    CALIBRATION_MIN_SAMPLES,
    CALIBRATION_MIN_THRESHOLD,
    GLOBAL_DEFAULT_THRESHOLD,
)
from backend.models import CalibrationHistory, CameraCalibration, IncidentFeedback


VALID_FEEDBACK_LABELS = {"True Anomaly", "False Alarm", "Uncertain"}
DECISIVE_FEEDBACK_LABELS = {"True Anomaly", "False Alarm"}


def normalize_anomaly_category(threat_type: str) -> str:
    """Normalize display threat types (e.g. 'Fighting / Physical Violence') to canonical category."""
    cleaned = (threat_type or "Suspicious Activity").split("/")[0].strip()
    return cleaned or "Suspicious Activity"


@dataclass(frozen=True)
class CalibrationDecision:
    previous_threshold: float
    new_threshold: float
    changed: bool
    reason: str
    decisive_sample_size: int
    true_anomaly_count: int
    false_alarm_count: int


def compute_calibrated_threshold(
    current_threshold: float,
    default_threshold: float,
    feedback_labels: Iterable[str],
    min_samples: int = CALIBRATION_MIN_SAMPLES,
    min_threshold: float = CALIBRATION_MIN_THRESHOLD,
    max_threshold: float = CALIBRATION_MAX_THRESHOLD,
    max_step_up: float = CALIBRATION_MAX_STEP_UP,
    max_step_down: float = CALIBRATION_MAX_STEP_DOWN,
) -> CalibrationDecision:
    """Compute a conservative, bounded threshold update from reviewed feedback.

    - ``Uncertain`` labels are ignored completely.
    - Requires at least ``min_samples`` decisive reviews (``True Anomaly`` or ``False Alarm``).
    - Prevents excessive jumps by capping each update to ``max_step_up`` / ``max_step_down``.
    """
    true_count = 0
    false_count = 0
    for label in feedback_labels:
        if label == "True Anomaly":
            true_count += 1
        elif label == "False Alarm":
            false_count += 1
        # 'Uncertain' is intentionally excluded from training/calibration

    decisive_count = true_count + false_count
    if decisive_count < min_samples:
        return CalibrationDecision(
            previous_threshold=current_threshold,
            new_threshold=default_threshold,
            changed=False,
            reason=(
                f"Insufficient decisive feedback ({decisive_count}/{min_samples}); "
                f"using global default ({default_threshold:.1f}%)."
            ),
            decisive_sample_size=decisive_count,
            true_anomaly_count=true_count,
            false_alarm_count=false_count,
        )

    false_alarm_rate = false_count / decisive_count

    if false_alarm_rate >= 0.40:
        # Frequent false alarms → conservatively raise threshold
        raw_step = (false_alarm_rate - 0.30) * 10.0
        step = min(max_step_up, max(1.0, round(raw_step, 2)))
        candidate = min(max_threshold, round(current_threshold + step, 2))
        if candidate > current_threshold:
            return CalibrationDecision(
                previous_threshold=current_threshold,
                new_threshold=candidate,
                changed=True,
                reason=(
                    f"High false alarm rate ({false_alarm_rate * 100:.1f}% over "
                    f"{decisive_count} decisive reviews); raised threshold by "
                    f"+{candidate - current_threshold:.1f}%."
                ),
                decisive_sample_size=decisive_count,
                true_anomaly_count=true_count,
                false_alarm_count=false_count,
            )
        return CalibrationDecision(
            previous_threshold=current_threshold,
            new_threshold=current_threshold,
            changed=False,
            reason=(
                f"False alarm rate ({false_alarm_rate * 100:.1f}%), threshold already at "
                f"upper bound ({max_threshold:.1f}%)."
            ),
            decisive_sample_size=decisive_count,
            true_anomaly_count=true_count,
            false_alarm_count=false_count,
        )

    if false_alarm_rate <= 0.15 and current_threshold > default_threshold:
        # Mostly true anomalies on a previously raised camera → gently relax toward default
        step = min(max_step_down, round(current_threshold - default_threshold, 2))
        candidate = max(min_threshold, default_threshold, round(current_threshold - step, 2))
        if candidate < current_threshold:
            return CalibrationDecision(
                previous_threshold=current_threshold,
                new_threshold=candidate,
                changed=True,
                reason=(
                    f"Low false alarm rate ({false_alarm_rate * 100:.1f}% over "
                    f"{decisive_count} decisive reviews); relaxed threshold by "
                    f"-{current_threshold - candidate:.1f}% toward default."
                ),
                decisive_sample_size=decisive_count,
                true_anomaly_count=true_count,
                false_alarm_count=false_count,
            )

    return CalibrationDecision(
        previous_threshold=current_threshold,
        new_threshold=current_threshold,
        changed=False,
        reason=(
            f"Threshold maintained at {current_threshold:.1f}% "
            f"(false alarm rate {false_alarm_rate * 100:.1f}% across {decisive_count} decisive reviews)."
        ),
        decisive_sample_size=decisive_count,
        true_anomaly_count=true_count,
        false_alarm_count=false_count,
    )


async def recalibrate_camera_category(
    db: AsyncSession,
    camera_id: str,
    anomaly_category: str,
    default_threshold: float = GLOBAL_DEFAULT_THRESHOLD,
) -> CameraCalibration:
    """Recompute and persist calibration for ``(camera_id, anomaly_category)``."""
    norm_cat = normalize_anomaly_category(anomaly_category)

    fb_stmt = select(IncidentFeedback.feedback_label).where(
        IncidentFeedback.camera_id == camera_id,
        IncidentFeedback.detected_anomaly_type == norm_cat,
    )
    fb_result = await db.execute(fb_stmt)
    labels = [row[0] for row in fb_result.fetchall()]

    cal_stmt = select(CameraCalibration).where(
        CameraCalibration.camera_id == camera_id,
        CameraCalibration.anomaly_category == norm_cat,
    )
    cal_result = await db.execute(cal_stmt)
    cal = cal_result.scalar_one_or_none()

    current_thresh = cal.current_threshold if cal else default_threshold
    decision = compute_calibrated_threshold(
        current_threshold=current_thresh,
        default_threshold=default_threshold,
        feedback_labels=labels,
    )

    if cal is None:
        cal = CameraCalibration(
            camera_id=camera_id,
            anomaly_category=norm_cat,
            current_threshold=decision.new_threshold,
            default_threshold=default_threshold,
            sample_size=decision.decisive_sample_size,
            true_anomaly_count=decision.true_anomaly_count,
            false_alarm_count=decision.false_alarm_count,
        )
        db.add(cal)
    else:
        cal.current_threshold = decision.new_threshold
        cal.sample_size = decision.decisive_sample_size
        cal.true_anomaly_count = decision.true_anomaly_count
        cal.false_alarm_count = decision.false_alarm_count

    if decision.changed:
        history = CalibrationHistory(
            camera_id=camera_id,
            anomaly_category=norm_cat,
            previous_threshold=decision.previous_threshold,
            new_threshold=decision.new_threshold,
            reason=decision.reason,
            feedback_sample_size=decision.decisive_sample_size,
        )
        db.add(history)

    await db.flush()
    return cal


async def get_effective_threshold(
    db: AsyncSession,
    camera_id: str,
    anomaly_category: str,
    default_threshold: float = GLOBAL_DEFAULT_THRESHOLD,
) -> float:
    """Return the calibrated threshold for ``(camera_id, anomaly_category)`` or global default."""
    norm_cat = normalize_anomaly_category(anomaly_category)
    stmt = select(CameraCalibration.current_threshold).where(
        CameraCalibration.camera_id == camera_id,
        CameraCalibration.anomaly_category == norm_cat,
    )
    result = await db.execute(stmt)
    val = result.scalar_one_or_none()
    return float(val) if val is not None else float(default_threshold)


async def reset_camera_calibration(
    db: AsyncSession,
    camera_id: str,
    anomaly_category: Optional[str] = None,
    admin_id: str = "admin",
) -> list[CameraCalibration]:
    """Reset calibration threshold(s) for a camera back to global default without deleting feedback."""
    stmt = select(CameraCalibration).where(CameraCalibration.camera_id == camera_id)
    if anomaly_category:
        stmt = stmt.where(
            CameraCalibration.anomaly_category == normalize_anomaly_category(anomaly_category)
        )

    result = await db.execute(stmt)
    calibrations = list(result.scalars().all())

    for cal in calibrations:
        prev = cal.current_threshold
        cal.current_threshold = cal.default_threshold
        if prev != cal.default_threshold:
            db.add(
                CalibrationHistory(
                    camera_id=cal.camera_id,
                    anomaly_category=cal.anomaly_category,
                    previous_threshold=prev,
                    new_threshold=cal.default_threshold,
                    reason=f"Administrator reset to global default (by {admin_id})",
                    feedback_sample_size=cal.sample_size,
                )
            )

    await db.flush()
    return calibrations
