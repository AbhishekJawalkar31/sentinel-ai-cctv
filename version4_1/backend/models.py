from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)

from backend.database import Base


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(
        Integer,
        primary_key=True,
        index=True,
        autoincrement=True,
    )

    timestamp = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )

    camera_id = Column(
        String(100),
        nullable=False,
        index=True,
    )

    threat_type = Column(
        String(100),
        nullable=False,
        index=True,
    )

    confidence_score = Column(
        Float,
        nullable=False,
    )

    video_clip_path = Column(
        String(512),
        nullable=False,
    )

    threat_explanation = Column(
        Text,
        nullable=False,
    )

    status = Column(
        String(50),
        nullable=False,
        default="Unresolved",
        server_default="Unresolved",
        index=True,
    )

    raw_confidence_score = Column(
        Float,
        nullable=True,
    )

    calibrated_threshold = Column(
        Float,
        nullable=True,
    )

    def __repr__(self) -> str:
        return (
            f"<Incident(id={self.id}, camera_id='{self.camera_id}', "
            f"threat_type='{self.threat_type}', confidence={self.confidence_score:.2f}, "
            f"status='{self.status}')>"
        )


class IncidentFeedback(Base):
    __tablename__ = "incident_feedback"
    __table_args__ = (
        UniqueConstraint("incident_id", "reviewer_id", name="uq_incident_reviewer"),
        CheckConstraint(
            "feedback_label IN ('True Anomaly', 'False Alarm', 'Uncertain')",
            name="ck_feedback_label",
        ),
        Index("ix_feedback_cam_cat", "camera_id", "detected_anomaly_type"),
    )

    feedback_id = Column(
        Integer,
        primary_key=True,
        index=True,
        autoincrement=True,
    )

    incident_id = Column(
        Integer,
        ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    feedback_label = Column(
        String(32),
        nullable=False,
        index=True,
    )

    detected_anomaly_type = Column(
        String(100),
        nullable=False,
        index=True,
    )

    original_threat_score = Column(
        Float,
        nullable=False,
    )

    camera_id = Column(
        String(100),
        nullable=False,
        index=True,
    )

    reviewer_id = Column(
        String(100),
        nullable=False,
        default="operator",
        server_default="operator",
        index=True,
    )

    comments = Column(
        Text,
        nullable=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class CameraCalibration(Base):
    __tablename__ = "camera_calibrations"
    __table_args__ = (
        UniqueConstraint("camera_id", "anomaly_category", name="uq_camera_anomaly_cal"),
    )

    id = Column(
        Integer,
        primary_key=True,
        index=True,
        autoincrement=True,
    )

    camera_id = Column(
        String(100),
        nullable=False,
        index=True,
    )

    anomaly_category = Column(
        String(100),
        nullable=False,
        index=True,
    )

    current_threshold = Column(
        Float,
        nullable=False,
    )

    default_threshold = Column(
        Float,
        nullable=False,
    )

    sample_size = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    true_anomaly_count = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    false_alarm_count = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class CalibrationHistory(Base):
    __tablename__ = "calibration_history"
    __table_args__ = (
        Index("ix_cal_hist_cam_cat", "camera_id", "anomaly_category"),
    )

    id = Column(
        Integer,
        primary_key=True,
        index=True,
        autoincrement=True,
    )

    camera_id = Column(
        String(100),
        nullable=False,
        index=True,
    )

    anomaly_category = Column(
        String(100),
        nullable=False,
        index=True,
    )

    previous_threshold = Column(
        Float,
        nullable=False,
    )

    new_threshold = Column(
        Float,
        nullable=False,
    )

    reason = Column(
        Text,
        nullable=False,
    )

    feedback_sample_size = Column(
        Integer,
        nullable=False,
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )
