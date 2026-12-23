from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional
import requests

logger = logging.getLogger("surveillance.client")

DEFAULT_BACKEND_URL = "http://127.0.0.1:8000"


def log_incident_sync(
    camera_id: str,
    threat_type: str,
    confidence_score: float,
    video_clip_path: str,
    threat_explanation: str,
    status: str = "Unresolved",
    gradcam_image_path: Optional[str] = None,
    raw_confidence_score: Optional[float] = None,
    calibrated_threshold: Optional[float] = None,
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 3.0,
) -> Optional[Dict[str, Any]]:
    url = f"{backend_url.rstrip('/')}/api/incidents/log"
    payload = {
        "camera_id": camera_id,
        "threat_type": threat_type,
        "confidence_score": float(confidence_score),
        "video_clip_path": video_clip_path,
        "threat_explanation": threat_explanation,
        "status": status,
        "gradcam_image_path": gradcam_image_path,
        "raw_confidence_score": raw_confidence_score,
        "calibrated_threshold": calibrated_threshold,
    }

    try:
        response = requests.post(url, json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        logger.error("Failed to log incident to backend at %s: %s", url, exc)
        return None


def fetch_recent_incidents_sync(
    limit: int = 50,
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 3.0,
) -> List[Dict[str, Any]]:
    url = f"{backend_url.rstrip('/')}/api/incidents/recent"
    try:
        response = requests.get(url, params={"limit": limit}, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        logger.error("Failed to fetch recent incidents from backend at %s: %s", url, exc)
        return []


def update_guard_phone_sync(
    phone_number: str,
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 3.0,
) -> Optional[Dict[str, Any]]:
    url = f"{backend_url.rstrip('/')}/api/config/phone"
    try:
        response = requests.post(url, json={"phone_number": phone_number}, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        logger.error("Failed to update guard phone at %s: %s", url, exc)
        return None


def fetch_guard_phone_sync(
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 3.0,
) -> Optional[Dict[str, Any]]:
    url = f"{backend_url.rstrip('/')}/api/config/phone"
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        logger.error("Failed to fetch guard phone from %s: %s", url, exc)
        return None


def submit_feedback_sync(
    incident_id: int,
    feedback_label: str,
    reviewer_id: str = "operator",
    comments: Optional[str] = None,
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 3.0,
) -> tuple[bool, Optional[Dict[str, Any]], Optional[str]]:
    """Submit feedback (POST); returns (ok, data, error_detail)."""
    url = f"{backend_url.rstrip('/')}/api/incidents/{incident_id}/feedback"
    payload = {
        "feedback_label": feedback_label,
        "reviewer_id": reviewer_id,
        "comments": comments,
    }
    try:
        response = requests.post(url, json=payload, timeout=timeout)
        if response.status_code == 409:
            return False, None, response.json().get("detail", "Duplicate feedback")
        response.raise_for_status()
        return True, response.json(), None
    except Exception as exc:
        logger.error("Failed to submit feedback at %s: %s", url, exc)
        return False, None, str(exc)


def update_feedback_sync(
    incident_id: int,
    feedback_label: str,
    reviewer_id: str = "operator",
    comments: Optional[str] = None,
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 3.0,
) -> tuple[bool, Optional[Dict[str, Any]], Optional[str]]:
    """Update existing feedback (PUT); returns (ok, data, error_detail)."""
    url = f"{backend_url.rstrip('/')}/api/incidents/{incident_id}/feedback"
    payload = {
        "feedback_label": feedback_label,
        "reviewer_id": reviewer_id,
        "comments": comments,
    }
    try:
        response = requests.put(url, json=payload, timeout=timeout)
        response.raise_for_status()
        return True, response.json(), None
    except Exception as exc:
        logger.error("Failed to update feedback at %s: %s", url, exc)
        return False, None, str(exc)


def fetch_incident_feedback_sync(
    incident_id: int,
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 3.0,
) -> List[Dict[str, Any]]:
    url = f"{backend_url.rstrip('/')}/api/incidents/{incident_id}/feedback"
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        logger.error("Failed to fetch incident feedback from %s: %s", url, exc)
        return []


def fetch_all_feedback_sync(
    camera_id: Optional[str] = None,
    anomaly_type: Optional[str] = None,
    feedback_label: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 200,
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 3.0,
) -> List[Dict[str, Any]]:
    url = f"{backend_url.rstrip('/')}/api/feedback"
    params: Dict[str, Any] = {"limit": limit}
    if camera_id:
        params["camera_id"] = camera_id
    if anomaly_type:
        params["anomaly_type"] = anomaly_type
    if feedback_label:
        params["feedback_label"] = feedback_label
    if start_date:
        params["start_date"] = start_date
    if end_date:
        params["end_date"] = end_date
    try:
        response = requests.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        logger.error("Failed to fetch feedback list from %s: %s", url, exc)
        return []


def fetch_feedback_stats_sync(
    camera_id: Optional[str] = None,
    anomaly_type: Optional[str] = None,
    feedback_label: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 3.0,
) -> Optional[Dict[str, Any]]:
    url = f"{backend_url.rstrip('/')}/api/feedback/stats"
    params: Dict[str, Any] = {}
    if camera_id:
        params["camera_id"] = camera_id
    if anomaly_type:
        params["anomaly_type"] = anomaly_type
    if feedback_label:
        params["feedback_label"] = feedback_label
    if start_date:
        params["start_date"] = start_date
    if end_date:
        params["end_date"] = end_date
    try:
        response = requests.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        logger.error("Failed to fetch feedback stats from %s: %s", url, exc)
        return None


def fetch_calibrations_sync(
    camera_id: Optional[str] = None,
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 3.0,
) -> List[Dict[str, Any]]:
    url = f"{backend_url.rstrip('/')}/api/calibration"
    params = {"camera_id": camera_id} if camera_id else {}
    try:
        response = requests.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        logger.error("Failed to fetch calibrations from %s: %s", url, exc)
        return []


def fetch_effective_threshold_sync(
    camera_id: str,
    anomaly_category: str,
    default_threshold: float = 50.0,
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 2.0,
) -> float:
    url = f"{backend_url.rstrip('/')}/api/calibration/effective"
    try:
        response = requests.get(
            url,
            params={"camera_id": camera_id, "anomaly_category": anomaly_category},
            timeout=timeout,
        )
        response.raise_for_status()
        return float(response.json().get("effective_threshold", default_threshold))
    except Exception:
        return default_threshold


def fetch_calibration_history_sync(
    camera_id: Optional[str] = None,
    anomaly_category: Optional[str] = None,
    limit: int = 100,
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 3.0,
) -> List[Dict[str, Any]]:
    url = f"{backend_url.rstrip('/')}/api/calibration/history"
    params: Dict[str, Any] = {"limit": limit}
    if camera_id:
        params["camera_id"] = camera_id
    if anomaly_category:
        params["anomaly_category"] = anomaly_category
    try:
        response = requests.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        logger.error("Failed to fetch calibration history from %s: %s", url, exc)
        return []


def reset_calibration_sync(
    camera_id: str,
    anomaly_category: Optional[str] = None,
    admin_id: str = "admin",
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 3.0,
) -> Optional[List[Dict[str, Any]]]:
    url = f"{backend_url.rstrip('/')}/api/calibration/reset"
    payload = {
        "camera_id": camera_id,
        "anomaly_category": anomaly_category,
        "admin_id": admin_id,
    }
    try:
        response = requests.post(url, json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        logger.error("Failed to reset calibration at %s: %s", url, exc)
        return None


def export_training_samples_sync(
    export_format: str = "csv",
    include_uncertain: bool = False,
    camera_id: Optional[str] = None,
    anomaly_type: Optional[str] = None,
    backend_url: str = DEFAULT_BACKEND_URL,
    timeout: float = 5.0,
) -> Optional[bytes]:
    url = f"{backend_url.rstrip('/')}/api/training/export"
    params: Dict[str, Any] = {
        "export_format": export_format,
        "include_uncertain": str(include_uncertain).lower(),
    }
    if camera_id:
        params["camera_id"] = camera_id
    if anomaly_type:
        params["anomaly_type"] = anomaly_type
    try:
        response = requests.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        return response.content
    except Exception as exc:
        logger.error("Failed to export training samples from %s: %s", url, exc)
        return None
