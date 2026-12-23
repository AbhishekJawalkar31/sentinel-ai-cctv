"""
training_export_service.py — Safe export of reviewed incident samples for offline retraining.

Exports structured metadata linking reviewed feedback (``True Anomaly`` and
``False Alarm`` by default, excluding ``Uncertain``) to incident evidence
clips and threat scores in CSV or JSON format.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, Iterable


def _safe_csv_cell(value: Any) -> str:
    """Prevent CSV formula injection while preserving plain text."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@"):
        return "'" + text
    return text


def build_training_samples(
    feedback_incident_pairs: Iterable[tuple[Any, Any]],
    include_uncertain: bool = False,
) -> list[dict[str, Any]]:
    """Build structured training sample records from ``(IncidentFeedback, Incident)`` pairs."""
    samples: list[dict[str, Any]] = []
    for fb, inc in feedback_incident_pairs:
        if not include_uncertain and fb.feedback_label == "Uncertain":
            continue

        clip_path = getattr(inc, "video_clip_path", "") or ""
        evidence_exists = bool(clip_path and Path(clip_path).exists())

        samples.append(
            {
                "feedback_id": fb.feedback_id,
                "incident_id": fb.incident_id,
                "camera_id": fb.camera_id,
                "anomaly_type": fb.detected_anomaly_type,
                "feedback_label": fb.feedback_label,
                "original_threat_score": fb.original_threat_score,
                "raw_confidence_score": getattr(inc, "raw_confidence_score", None),
                "calibrated_threshold": getattr(inc, "calibrated_threshold", None),
                "incident_timestamp": inc.timestamp.isoformat() if getattr(inc, "timestamp", None) else None,
                "feedback_timestamp": fb.updated_at.isoformat() if getattr(fb, "updated_at", None) else None,
                "video_clip_path": clip_path,
                "evidence_exists": evidence_exists,
                "reviewer_id": fb.reviewer_id,
                "comments": fb.comments or "",
            }
        )
    return samples


def export_samples_csv(samples: list[dict[str, Any]]) -> str:
    """Serialize training samples to a UTF-8 CSV string."""
    fieldnames = [
        "feedback_id",
        "incident_id",
        "camera_id",
        "anomaly_type",
        "feedback_label",
        "original_threat_score",
        "raw_confidence_score",
        "calibrated_threshold",
        "incident_timestamp",
        "feedback_timestamp",
        "video_clip_path",
        "evidence_exists",
        "reviewer_id",
        "comments",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for row in samples:
        writer.writerow({k: _safe_csv_cell(row.get(k)) for k in fieldnames})
    return buf.getvalue()


def export_samples_json(samples: list[dict[str, Any]]) -> str:
    """Serialize training samples to a formatted JSON string."""
    return json.dumps({"count": len(samples), "samples": samples}, indent=2)
