from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator, List, Optional

from datetime import datetime, timezone
from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_active_guard_phone, get_settings, set_active_guard_phone
from backend.dashboard import DASHBOARD_HTML
from backend.database import get_db, init_db
from backend.models import CalibrationHistory, CameraCalibration, Incident, IncidentFeedback
from backend.schemas import (
    CalibrationHistoryResponse,
    CalibrationResetRequest,
    CameraCalibrationResponse,
    FeedbackCreate,
    FeedbackResponse,
    FeedbackStatsResponse,
    FeedbackUpdate,
    IncidentCreate,
    IncidentResponse,
    IncidentUpdateStatus,
    PhoneConfigRequest,
    PhoneConfigResponse,
)
from config import GLOBAL_DEFAULT_THRESHOLD
from services.calibration_service import (
    get_effective_threshold,
    normalize_anomaly_category,
    recalibrate_camera_category,
    reset_camera_calibration,
)
from services.training_export_service import (
    build_training_samples,
    export_samples_csv,
    export_samples_json,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
)
logger = logging.getLogger("surveillance.api")

settings = get_settings()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = PROJECT_ROOT / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
(STATIC_DIR / "clips").mkdir(parents=True, exist_ok=True)
(STATIC_DIR / "heatmaps").mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("Starting up surveillance API server...")
    await init_db()
    if not get_active_guard_phone() and sys.stdin and sys.stdin.isatty():
        try:
            phone_input = input("Enter Guard WhatsApp Phone Number with Country Code (e.g., +919876543210): ").strip()
            if phone_input:
                set_active_guard_phone(phone_input)
        except Exception:
            pass
    logger.info("Database initialized. Ready to receive camera telemetry.")
    yield
    logger.info("Surveillance API server shutting down gracefully.")


app = FastAPI(
    title=settings.APP_TITLE,
    description=settings.APP_DESCRIPTION,
    version=settings.APP_VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get(
    "/",
    tags=["System"],
    summary="Root Service Info",
)
async def root() -> dict[str, str]:
    return {
        "service": settings.APP_TITLE,
        "version": settings.APP_VERSION,
        "status": "operational",
        "docs": "/docs",
        "dashboard": "/dashboard",
    }


@app.get(
    "/dashboard",
    response_class=HTMLResponse,
    tags=["System"],
    include_in_schema=False,
)
async def dashboard() -> HTMLResponse:
    return HTMLResponse(content=DASHBOARD_HTML, status_code=200)


@app.get(
    "/api/health",
    tags=["System"],
    summary="System and Database Health Check",
)
async def health_check(db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    try:
        await db.execute(select(1))
        return {
            "status": "healthy",
            "database": "connected",
        }
    except Exception as exc:
        logger.error("Health check database error: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection failure",
        ) from exc


@app.post(
    "/api/config/phone",
    response_model=PhoneConfigResponse,
    status_code=status.HTTP_200_OK,
    tags=["Configuration"],
    summary="Set or Update Guard WhatsApp Number",
)
async def set_guard_phone(payload: PhoneConfigRequest) -> PhoneConfigResponse:
    set_active_guard_phone(payload.phone_number)
    logger.info("Active guard WhatsApp phone number updated to: %s", payload.phone_number)
    return PhoneConfigResponse(
        status="success",
        active_guard_phone=payload.phone_number,
    )


@app.get(
    "/api/config/phone",
    response_model=PhoneConfigResponse,
    status_code=status.HTTP_200_OK,
    tags=["Configuration"],
    summary="Get Active Guard WhatsApp Number",
)
async def get_guard_phone() -> PhoneConfigResponse:
    phone = get_active_guard_phone()
    return PhoneConfigResponse(
        status="configured" if phone else "unconfigured",
        active_guard_phone=phone,
    )


@app.post(
    "/api/incidents/log",
    response_model=IncidentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Incidents"],
    summary="Log a Detected Security Threat",
)
async def log_incident(
    incident_in: IncidentCreate,
    db: AsyncSession = Depends(get_db),
) -> Incident:
    incident_data = incident_in.model_dump(exclude_unset=True)
    if incident_data.get("timestamp") is None:
        incident_data.pop("timestamp", None)

    gradcam_path = incident_data.pop("gradcam_image_path", None)

    incident = Incident(**incident_data)
    db.add(incident)
    await db.commit()
    await db.refresh(incident)

    logger.warning(
        "THREAT LOGGED: ID=%d | Cam=%s | Threat=%s | Confidence=%.2f | Status=%s",
        incident.id,
        incident.camera_id,
        incident.threat_type,
        incident.confidence_score,
        incident.status,
    )

    # NOTE: Telegram alert is NOT fired here per-incident.
    # A single consolidated alert (peak threat only) is sent by the
    # Streamlit frontend via _fire_telegram_alerts() after full analysis.
    return incident


@app.get(
    "/api/incidents/recent",
    response_model=List[IncidentResponse],
    status_code=status.HTTP_200_OK,
    tags=["Incidents"],
    summary="Retrieve Recent Security Incidents",
)
async def get_recent_incidents(
    limit: int = Query(default=50, ge=1, le=100),
    threat_type: Optional[str] = Query(default=None),
    camera_id: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
) -> List[Incident]:
    stmt = select(Incident).order_by(desc(Incident.timestamp)).limit(limit)

    if threat_type:
        stmt = stmt.where(Incident.threat_type == threat_type)
    if camera_id:
        stmt = stmt.where(Incident.camera_id == camera_id)
    if status_filter:
        stmt = stmt.where(Incident.status == status_filter)

    result = await db.execute(stmt)
    incidents = result.scalars().all()
    return list(incidents)


@app.get(
    "/api/incidents/{incident_id}",
    response_model=IncidentResponse,
    status_code=status.HTTP_200_OK,
    tags=["Incidents"],
    summary="Get Incident Details by ID",
)
async def get_incident_by_id(
    incident_id: int,
    db: AsyncSession = Depends(get_db),
) -> Incident:
    incident = await db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident with ID {incident_id} not found.",
        )
    return incident


@app.patch(
    "/api/incidents/{incident_id}/status",
    response_model=IncidentResponse,
    status_code=status.HTTP_200_OK,
    tags=["Incidents"],
    summary="Update Incident Status",
)
async def update_incident_status(
    incident_id: int,
    status_update: IncidentUpdateStatus,
    db: AsyncSession = Depends(get_db),
) -> Incident:
    incident = await db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident with ID {incident_id} not found.",
        )

    incident.status = status_update.status
    await db.commit()
    await db.refresh(incident)

    logger.info("Incident ID=%d status updated to '%s'", incident.id, incident.status)
    return incident


# ═══════════════════════════════════════════════════════════════════════════════
# Human-in-the-Loop Feedback, Calibration & Export Endpoints
# ═══════════════════════════════════════════════════════════════════════════════

def _parse_iso_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid ISO date/datetime format: '{value}'",
        ) from exc


@app.post(
    "/api/incidents/{incident_id}/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Feedback"],
    summary="Submit Feedback for a Detected Incident",
)
async def submit_incident_feedback(
    incident_id: int,
    payload: FeedbackCreate,
    db: AsyncSession = Depends(get_db),
) -> IncidentFeedback:
    incident = await db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident with ID {incident_id} not found.",
        )

    existing_stmt = select(IncidentFeedback).where(
        IncidentFeedback.incident_id == incident_id,
        IncidentFeedback.reviewer_id == payload.reviewer_id,
    )
    existing = (await db.execute(existing_stmt)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Reviewer '{payload.reviewer_id}' has already submitted feedback for "
                f"incident {incident_id}. Use PUT to update the existing review."
            ),
        )

    norm_cat = normalize_anomaly_category(incident.threat_type)
    fb = IncidentFeedback(
        incident_id=incident.id,
        feedback_label=payload.feedback_label,
        detected_anomaly_type=norm_cat,
        original_threat_score=round(float(incident.confidence_score) * 100.0, 2),
        camera_id=incident.camera_id,
        reviewer_id=payload.reviewer_id,
        comments=payload.comments,
    )
    db.add(fb)

    if payload.feedback_label == "False Alarm":
        incident.status = "False Positive"
    elif payload.feedback_label == "True Anomaly" and incident.status == "Unresolved":
        incident.status = "Resolved"

    await db.flush()
    await recalibrate_camera_category(db, incident.camera_id, norm_cat)
    await db.commit()
    await db.refresh(fb)
    return fb


@app.put(
    "/api/incidents/{incident_id}/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_200_OK,
    tags=["Feedback"],
    summary="Update Existing Feedback for an Incident",
)
async def update_incident_feedback(
    incident_id: int,
    payload: FeedbackUpdate,
    db: AsyncSession = Depends(get_db),
) -> IncidentFeedback:
    incident = await db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident with ID {incident_id} not found.",
        )

    stmt = select(IncidentFeedback).where(
        IncidentFeedback.incident_id == incident_id,
        IncidentFeedback.reviewer_id == payload.reviewer_id,
    )
    fb = (await db.execute(stmt)).scalar_one_or_none()
    if fb is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"No existing feedback found for incident {incident_id} "
                f"by reviewer '{payload.reviewer_id}'."
            ),
        )

    fb.feedback_label = payload.feedback_label
    fb.comments = payload.comments
    fb.updated_at = datetime.now(timezone.utc)

    if payload.feedback_label == "False Alarm":
        incident.status = "False Positive"
    elif payload.feedback_label == "True Anomaly":
        incident.status = "Resolved"
    elif payload.feedback_label == "Uncertain":
        incident.status = "Under Review"

    await db.flush()
    await recalibrate_camera_category(db, incident.camera_id, fb.detected_anomaly_type)
    await db.commit()
    await db.refresh(fb)
    return fb


@app.get(
    "/api/incidents/{incident_id}/feedback",
    response_model=List[FeedbackResponse],
    status_code=status.HTTP_200_OK,
    tags=["Feedback"],
    summary="Get All Feedback for an Incident",
)
async def get_incident_feedback(
    incident_id: int,
    db: AsyncSession = Depends(get_db),
) -> List[IncidentFeedback]:
    incident = await db.get(Incident, incident_id)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident with ID {incident_id} not found.",
        )
    stmt = (
        select(IncidentFeedback)
        .where(IncidentFeedback.incident_id == incident_id)
        .order_by(desc(IncidentFeedback.updated_at))
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


@app.get(
    "/api/feedback",
    response_model=List[FeedbackResponse],
    status_code=status.HTTP_200_OK,
    tags=["Feedback"],
    summary="List Feedback Records with Optional Filters",
)
async def list_feedback(
    camera_id: Optional[str] = Query(default=None),
    anomaly_type: Optional[str] = Query(default=None),
    feedback_label: Optional[str] = Query(default=None),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
) -> List[IncidentFeedback]:
    stmt = select(IncidentFeedback).order_by(desc(IncidentFeedback.updated_at)).limit(limit)
    if camera_id:
        stmt = stmt.where(IncidentFeedback.camera_id == camera_id)
    if anomaly_type:
        stmt = stmt.where(IncidentFeedback.detected_anomaly_type == normalize_anomaly_category(anomaly_type))
    if feedback_label:
        stmt = stmt.where(IncidentFeedback.feedback_label == feedback_label)

    dt_start = _parse_iso_dt(start_date)
    dt_end = _parse_iso_dt(end_date)
    if dt_start:
        stmt = stmt.where(IncidentFeedback.created_at >= dt_start)
    if dt_end:
        stmt = stmt.where(IncidentFeedback.created_at <= dt_end)

    result = await db.execute(stmt)
    return list(result.scalars().all())


@app.get(
    "/api/feedback/stats",
    response_model=FeedbackStatsResponse,
    status_code=status.HTTP_200_OK,
    tags=["Feedback"],
    summary="Retrieve Aggregated Feedback Analytics",
)
async def get_feedback_stats(
    camera_id: Optional[str] = Query(default=None),
    anomaly_type: Optional[str] = Query(default=None),
    feedback_label: Optional[str] = Query(default=None),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> FeedbackStatsResponse:
    stmt = select(IncidentFeedback)
    if camera_id:
        stmt = stmt.where(IncidentFeedback.camera_id == camera_id)
    if anomaly_type:
        stmt = stmt.where(IncidentFeedback.detected_anomaly_type == normalize_anomaly_category(anomaly_type))
    if feedback_label:
        stmt = stmt.where(IncidentFeedback.feedback_label == feedback_label)

    dt_start = _parse_iso_dt(start_date)
    dt_end = _parse_iso_dt(end_date)
    if dt_start:
        stmt = stmt.where(IncidentFeedback.created_at >= dt_start)
    if dt_end:
        stmt = stmt.where(IncidentFeedback.created_at <= dt_end)

    rows = list((await db.execute(stmt)).scalars().all())

    total = len(rows)
    true_cnt = sum(1 for r in rows if r.feedback_label == "True Anomaly")
    false_cnt = sum(1 for r in rows if r.feedback_label == "False Alarm")
    uncertain_cnt = sum(1 for r in rows if r.feedback_label == "Uncertain")
    decisive = true_cnt + false_cnt
    fa_pct = round((false_cnt / decisive) * 100.0, 2) if decisive > 0 else 0.0

    cam_map: dict[str, dict] = {}
    cat_map: dict[str, dict] = {}
    for r in rows:
        cm = cam_map.setdefault(
            r.camera_id,
            {"camera_id": r.camera_id, "total": 0, "true_anomaly": 0, "false_alarm": 0, "uncertain": 0},
        )
        cm["total"] += 1
        ct = cat_map.setdefault(
            r.detected_anomaly_type,
            {"anomaly_type": r.detected_anomaly_type, "total": 0, "true_anomaly": 0, "false_alarm": 0, "uncertain": 0},
        )
        ct["total"] += 1

        if r.feedback_label == "True Anomaly":
            cm["true_anomaly"] += 1
            ct["true_anomaly"] += 1
        elif r.feedback_label == "False Alarm":
            cm["false_alarm"] += 1
            ct["false_alarm"] += 1
        else:
            cm["uncertain"] += 1
            ct["uncertain"] += 1

    for d in list(cam_map.values()) + list(cat_map.values()):
        dec = d["true_anomaly"] + d["false_alarm"]
        d["false_alarm_pct"] = round((d["false_alarm"] / dec) * 100.0, 1) if dec > 0 else 0.0

    # Incidents before vs after first calibration event
    first_cal_stmt = select(CalibrationHistory.created_at).order_by(CalibrationHistory.created_at).limit(1)
    first_cal_ts = (await db.execute(first_cal_stmt)).scalar_one_or_none()
    inc_stmt = select(Incident)
    if camera_id:
        inc_stmt = inc_stmt.where(Incident.camera_id == camera_id)
    incidents = list((await db.execute(inc_stmt)).scalars().all())
    if first_cal_ts is None:
        before_cnt = len(incidents)
        after_cnt = 0
    else:
        if first_cal_ts.tzinfo is None:
            first_cal_ts = first_cal_ts.replace(tzinfo=timezone.utc)
        before_cnt = 0
        after_cnt = 0
        for inc in incidents:
            ts = inc.timestamp
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            if ts < first_cal_ts:
                before_cnt += 1
            else:
                after_cnt += 1

    return FeedbackStatsResponse(
        total_reviewed=total,
        true_anomaly_count=true_cnt,
        false_alarm_count=false_cnt,
        uncertain_count=uncertain_cnt,
        false_alarm_percentage=fa_pct,
        camera_stats=list(cam_map.values()),
        category_stats=list(cat_map.values()),
        before_calibration_incidents=before_cnt,
        after_calibration_incidents=after_cnt,
    )


@app.get(
    "/api/calibration",
    response_model=List[CameraCalibrationResponse],
    status_code=status.HTTP_200_OK,
    tags=["Calibration"],
    summary="Get Camera Calibration Thresholds",
)
async def get_calibrations(
    camera_id: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> List[CameraCalibration]:
    stmt = select(CameraCalibration).order_by(CameraCalibration.camera_id, CameraCalibration.anomaly_category)
    if camera_id:
        stmt = stmt.where(CameraCalibration.camera_id == camera_id)
    result = await db.execute(stmt)
    return list(result.scalars().all())


@app.get(
    "/api/calibration/effective",
    status_code=status.HTTP_200_OK,
    tags=["Calibration"],
    summary="Get Effective Threshold for Camera and Anomaly Category",
)
async def get_effective_camera_threshold(
    camera_id: str = Query(...),
    anomaly_category: str = Query(...),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    norm_cat = normalize_anomaly_category(anomaly_category)
    thresh = await get_effective_threshold(db, camera_id, norm_cat)
    return {
        "camera_id": camera_id,
        "anomaly_category": norm_cat,
        "effective_threshold": thresh,
        "default_threshold": GLOBAL_DEFAULT_THRESHOLD,
    }


@app.get(
    "/api/calibration/history",
    response_model=List[CalibrationHistoryResponse],
    status_code=status.HTTP_200_OK,
    tags=["Calibration"],
    summary="Get Adaptive Threshold Adjustment History",
)
async def get_calibration_history(
    camera_id: Optional[str] = Query(default=None),
    anomaly_category: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
) -> List[CalibrationHistory]:
    stmt = select(CalibrationHistory).order_by(desc(CalibrationHistory.created_at)).limit(limit)
    if camera_id:
        stmt = stmt.where(CalibrationHistory.camera_id == camera_id)
    if anomaly_category:
        stmt = stmt.where(CalibrationHistory.anomaly_category == normalize_anomaly_category(anomaly_category))
    result = await db.execute(stmt)
    return list(result.scalars().all())


@app.post(
    "/api/calibration/reset",
    response_model=List[CameraCalibrationResponse],
    status_code=status.HTTP_200_OK,
    tags=["Calibration"],
    summary="Reset Camera Calibration to Global Default (Admin)",
)
async def reset_calibration_endpoint(
    payload: CalibrationResetRequest,
    db: AsyncSession = Depends(get_db),
) -> List[CameraCalibration]:
    cals = await reset_camera_calibration(
        db=db,
        camera_id=payload.camera_id,
        anomaly_category=payload.anomaly_category,
        admin_id=payload.admin_id,
    )
    await db.commit()
    for c in cals:
        await db.refresh(c)
    return cals


@app.get(
    "/api/training/export",
    status_code=status.HTTP_200_OK,
    tags=["Training Export"],
    summary="Export Reviewed Incident Samples for Offline Retraining",
)
async def export_training_samples(
    export_format: str = Query(default="json", pattern="^(json|csv)$"),
    include_uncertain: bool = Query(default=False),
    camera_id: Optional[str] = Query(default=None),
    anomaly_type: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> Response:
    stmt = (
        select(IncidentFeedback, Incident)
        .join(Incident, IncidentFeedback.incident_id == Incident.id)
        .order_by(desc(IncidentFeedback.updated_at))
    )
    if camera_id:
        stmt = stmt.where(IncidentFeedback.camera_id == camera_id)
    if anomaly_type:
        stmt = stmt.where(IncidentFeedback.detected_anomaly_type == normalize_anomaly_category(anomaly_type))

    pairs = (await db.execute(stmt)).all()
    samples = build_training_samples(pairs, include_uncertain=include_uncertain)

    if export_format == "csv":
        csv_data = export_samples_csv(samples)
        return Response(
            content=csv_data,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="sentinel_reviewed_samples.csv"'},
        )

    json_data = export_samples_json(samples)
    return Response(
        content=json_data,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="sentinel_reviewed_samples.json"'},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
    )
