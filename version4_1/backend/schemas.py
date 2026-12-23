from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


FeedbackLabel = Literal["True Anomaly", "False Alarm", "Uncertain"]


class PhoneConfigRequest(BaseModel):
    phone_number: str = Field(..., min_length=1, max_length=30)


class PhoneConfigResponse(BaseModel):
    status: str
    active_guard_phone: Optional[str] = None


class IncidentBase(BaseModel):
    camera_id: str = Field(..., min_length=1, max_length=100)
    threat_type: str = Field(..., min_length=1, max_length=100)
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    video_clip_path: str = Field(..., min_length=1, max_length=512)
    threat_explanation: str = Field(..., min_length=1)
    status: Optional[str] = Field(default="Unresolved", max_length=50)
    gradcam_image_path: Optional[str] = Field(default=None, max_length=512)
    raw_confidence_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    calibrated_threshold: Optional[float] = Field(default=None, ge=0.0, le=100.0)


class IncidentCreate(IncidentBase):
    timestamp: Optional[datetime] = Field(default=None)


class IncidentUpdateStatus(BaseModel):
    status: str = Field(..., min_length=1, max_length=50)


class IncidentResponse(IncidentBase):
    id: int = Field(...)
    timestamp: datetime = Field(...)

    model_config = ConfigDict(from_attributes=True)


class FeedbackCreate(BaseModel):
    feedback_label: FeedbackLabel
    reviewer_id: str = Field(default="operator", min_length=1, max_length=100)
    comments: Optional[str] = Field(default=None, max_length=2000)


class FeedbackUpdate(BaseModel):
    feedback_label: FeedbackLabel
    reviewer_id: str = Field(default="operator", min_length=1, max_length=100)
    comments: Optional[str] = Field(default=None, max_length=2000)


class FeedbackResponse(BaseModel):
    feedback_id: int
    incident_id: int
    feedback_label: FeedbackLabel
    detected_anomaly_type: str
    original_threat_score: float
    camera_id: str
    reviewer_id: str
    comments: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CameraCalibrationResponse(BaseModel):
    id: int
    camera_id: str
    anomaly_category: str
    current_threshold: float
    default_threshold: float
    sample_size: int
    true_anomaly_count: int
    false_alarm_count: int
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CalibrationHistoryResponse(BaseModel):
    id: int
    camera_id: str
    anomaly_category: str
    previous_threshold: float
    new_threshold: float
    reason: str
    feedback_sample_size: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CalibrationResetRequest(BaseModel):
    camera_id: str = Field(..., min_length=1, max_length=100)
    anomaly_category: Optional[str] = Field(default=None, max_length=100)
    admin_id: str = Field(default="admin", min_length=1, max_length=100)


class FeedbackStatsResponse(BaseModel):
    total_reviewed: int
    true_anomaly_count: int
    false_alarm_count: int
    uncertain_count: int
    false_alarm_percentage: float
    camera_stats: List[Dict[str, Any]]
    category_stats: List[Dict[str, Any]]
    before_calibration_incidents: int
    after_calibration_incidents: int
