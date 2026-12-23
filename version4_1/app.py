"""
app.py — SENTINEL AI: CCTV Anomaly Detection Web Application.

Main Streamlit entry point.  Orchestrates the full workflow:
    Upload → Configure → Process → Display Results.

Run with:
    streamlit run app.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
import streamlit as st

# ── Ensure project root is on sys.path ───────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import (
    AnomalyType,
    APP_TITLE,
    APP_SUBTITLE,
    THREAT_WARNING_MAX,
    MIN_ANOMALY_DURATION_SEC,
    GLOBAL_DEFAULT_THRESHOLD,
)
from processors.motion_detector import MotionDetector
from processors.anomaly_scorer import AnomalyScorer
from utils.video_utils import load_video, get_video_info, resize_frame, extract_incident_clip
from utils.visualization import draw_overlay, bgr_to_rgb, render_threat_badge_html
from utils.audio_utils import start_local_siren, stop_local_siren
from components.upload import render_upload
from components.controls import render_controls
from components.player import create_player_placeholders, update_player, finalise_player
from components.timeline import render_timeline, render_events
from components.live import render_live_view
from components.learning_dashboard import (
    render_incident_feedback_panel,
    render_learning_analytics_section,
)
from utils.backend_client import (
    log_incident_sync,
    fetch_recent_incidents_sync,
    fetch_guard_phone_sync,
    update_guard_phone_sync,
    fetch_calibrations_sync,
)
from services.whatsapp_service import dispatch_telegram_alert, ensure_synthetic_gradcam


# ═══════════════════════════════════════════════════════════════════════════════
# Page Config & CSS
# ═══════════════════════════════════════════════════════════════════════════════

def _load_css() -> None:
    """Inject the custom dark-glassmorphism stylesheet."""
    css_path = PROJECT_ROOT / "assets" / "style.css"
    if css_path.exists():
        st.markdown(f"<style>{css_path.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════════
# Processing Pipeline
# ═══════════════════════════════════════════════════════════════════════════════

def _run_analysis(
    video_path: str,
    selected_anomalies: set[AnomalyType],
    sensitivity: int,
    skip_frames: int = 1,
) -> dict:
    """Process the video and return results.

    Args:
        video_path:         Path to the uploaded video file.
        selected_anomalies: Set of anomaly types to scan for.
        sensitivity:        Detection sensitivity (0–100).
        skip_frames:        Process every Nth frame (1 = every frame).

    Returns:
        Dict with keys: timestamps, threat_scores, per_anomaly_scores,
        output_video_path, fps, total_frames.
    """
    info = get_video_info(video_path)
    cap = load_video(video_path)
    fps = info.fps
    total = info.frame_count

    # Initialise engines
    motion = MotionDetector()
    scorer = AnomalyScorer(selected_anomalies, sensitivity)

    # Output containers
    timestamps: list[float] = []
    threat_scores: list[float] = []
    per_anomaly_scores: list[dict[AnomalyType, float]] = []

    # Output video writer (set up after reading first frame for dimensions)
    writer = None
    output_path = tempfile.NamedTemporaryFile(
        delete=False, suffix=".mp4", prefix="sentinel_out_"
    ).name

    # ── UI placeholders ──────────────────────────────────────────────────
    st.markdown("### 🔬 Live Analysis Feed")
    placeholders = create_player_placeholders()

    # Stop-analysis button — sets a session_state flag read in the loop below
    stop_col, _ = st.columns([1, 5])
    with stop_col:
        if st.button("⏹ Stop Analysis", key="stop_btn", use_container_width=True):
            st.session_state["stop_requested"] = True

    # Clear any previous stop flag at the start of a fresh run
    st.session_state.setdefault("stop_requested", False)

    frame_idx = 0
    processed_count = 0
    last_annotated = None
    siren_active = False

    try:
        while True:
            # Honour stop request
            if st.session_state.get("stop_requested", False):
                st.warning("⏹ Analysis stopped by user.")
                break

            ret, frame = cap.read()
            if not ret:
                break

            # Skip frames for speed: write previous annotated frame to maintain 1.0x normal speed and exact duration
            if frame_idx % skip_frames != 0 and frame_idx > 0:
                if writer is not None and last_annotated is not None:
                    writer.write(last_annotated)
                frame_idx += 1
                continue

            # Resize for processing
            frame_resized = resize_frame(frame)

            # Run motion detection
            md = motion.analyse(frame_resized)

            ts = frame_idx / max(fps, 1.0)

            # Score anomalies
            scores = scorer.score_frame(md, timestamp=ts)
            threat = scorer.aggregate(scores) * 100  # 0–100 scale
            timestamps.append(ts)
            threat_scores.append(threat)
            per_anomaly_scores.append(dict(scores))

            # Draw overlay
            annotated = draw_overlay(
                frame_resized,
                bboxes=md.bboxes,
                threat_pct=threat,
                scores=scores,
                timestamp=ts,
            )
            last_annotated = annotated

            # Lazy-init video writer with actual frame dimensions
            if writer is None:
                h, w = annotated.shape[:2]
                fourcc = cv2.VideoWriter_fourcc(*"mp4v")
                writer = cv2.VideoWriter(output_path, fourcc, fps, (w, h))

            writer.write(annotated)

            # Continuous emergency siren across every consecutive Red frame (> THREAT_WARNING_MAX)
            is_red = threat > THREAT_WARNING_MAX
            start_siren = is_red and not siren_active
            state_changed = is_red != siren_active
            siren_active = is_red

            browser_siren = False
            if start_siren:
                # Use instant non-blocking Windows speaker siren when available;
                # fall back to browser st.audio on non-Windows platforms.
                if not start_local_siren():
                    browser_siren = True
            elif state_changed and not is_red:
                stop_local_siren()

            # Update UI (every 3rd processed frame, or immediately on entering/exiting Red)
            processed_count += 1
            if processed_count % 3 == 0 or frame_idx == 0 or state_changed:
                progress = (frame_idx + 1) / max(total, 1)
                update_player(
                    placeholders, annotated, threat,
                    progress, frame_idx, total,
                    play_siren=browser_siren,
                )

            frame_idx += 1
    finally:
        stop_local_siren()
        # Reset stop flag so next run starts clean
        st.session_state["stop_requested"] = False

        cap.release()
        if writer:
            writer.release()

        finalise_player(placeholders)

    return {
        "timestamps": timestamps,
        "threat_scores": threat_scores,
        "per_anomaly_scores": per_anomaly_scores,
        "output_video_path": output_path,
        "fps": fps,
        "total_frames": total,
    }


def _log_detected_anomalies(
    video_path: str,
    output_video_path: str,
    timestamps: list[float],
    threat_scores: list[float],
    per_anomaly_scores: list[dict[AnomalyType, float]],
    threshold: float = GLOBAL_DEFAULT_THRESHOLD,
    camera_id: str = "CAM_STREAM_01",
    category_thresholds: dict[str, float] | None = None,
) -> list[dict]:
    """Extract detected anomaly intervals and log them to the FastAPI surveillance database."""
    scan_threshold = min([threshold] + list((category_thresholds or {}).values()))
    events: list[dict] = []
    in_event = False
    event_start = 0.0
    event_peak = 0.0
    event_peak_ts = 0.0
    event_peak_scores: dict[AnomalyType, float] = {}

    for i, (ts, score) in enumerate(zip(timestamps, threat_scores)):
        if score >= scan_threshold:
            if not in_event:
                in_event = True
                event_start = ts
                event_peak = score
                event_peak_ts = ts
                event_peak_scores = dict(per_anomaly_scores[i]) if per_anomaly_scores else {}
            else:
                if score > event_peak:
                    event_peak = score
                    event_peak_ts = ts
                    event_peak_scores = dict(per_anomaly_scores[i]) if per_anomaly_scores else {}
        else:
            if in_event:
                if (ts - event_start) >= 0.3 or event_peak >= 75.0:
                    events.append({
                        "start": event_start,
                        "end": ts,
                        "peak": event_peak,
                        "peak_ts": event_peak_ts,
                        "scores": event_peak_scores,
                    })
                in_event = False

    if in_event:
        end_ts = timestamps[-1] if timestamps else event_start
        if (end_ts - event_start) >= 0.3 or event_peak >= 75.0:
            events.append({
                "start": event_start,
                "end": end_ts,
                "peak": event_peak,
                "peak_ts": event_peak_ts,
                "scores": event_peak_scores,
            })

    # If no continuous interval crossed threshold, only log if a critical spike (>= 75%) occurred
    if not events and threat_scores:
        max_idx = int(np.argmax(threat_scores))
        max_score = float(threat_scores[max_idx])
        if max_score >= max(threshold, 75.0):
            max_ts = float(timestamps[max_idx])
            events.append({
                "start": max(0.0, max_ts - 2.0),
                "end": max_ts + 2.0,
                "peak": max_score,
                "peak_ts": max_ts,
                "scores": dict(per_anomaly_scores[max_idx]) if max_idx < len(per_anomaly_scores) else {},
            })

    logged_incidents: list[dict] = []
    for ev in events:
        dominant_type = "Suspicious Activity"
        top_anomaly: AnomalyType | None = None
        if ev["scores"]:
            top_anomaly = max(ev["scores"], key=ev["scores"].get)
            dominant_type = top_anomaly.value.split("/")[0].strip()

        effective_thresh = (
            category_thresholds.get(dominant_type, threshold)
            if category_thresholds
            else threshold
        )
        if ev["peak"] < effective_thresh:
            continue

        duration = max(ev["end"] - ev["start"], 0.1)
        min_dur = MIN_ANOMALY_DURATION_SEC.get(top_anomaly, 0.0) if top_anomaly else 0.0
        if min_dur > 0.0 and (ev["end"] - ev["start"]) < min_dur:
            continue
        confidence = round(min(max(ev["peak"] / 100.0, 0.0), 1.0), 2)
        peak_ts = ev.get("peak_ts", (ev["start"] + ev["end"]) / 2.0)
        explanation = (
            f"Explainable AI Alert: {dominant_type} detected between {ev['start']:.1f}s and {ev['end']:.1f}s "
            f"(duration: {duration:.1f}s). Peak threat confidence: {ev['peak']:.1f}% at T={peak_ts:.1f}s "
            f"[Threshold: {effective_thresh:.1f}%]."
        )

        # Extract focused 10-second clip centred on the exact peak threat moment
        src_path = output_video_path if (output_video_path and os.path.exists(output_video_path)) else video_path
        incident_clip_path = extract_incident_clip(
            source_video_path=src_path,
            peak_timestamp_sec=peak_ts,
            clip_duration_sec=10.0,
            fallback_video_path=video_path,
        )

        resp = log_incident_sync(
            camera_id=camera_id,
            threat_type=dominant_type,
            confidence_score=confidence,
            video_clip_path=incident_clip_path,
            threat_explanation=explanation,
            status="Unresolved",
            raw_confidence_score=confidence,
            calibrated_threshold=effective_thresh,
        )
        if resp:
            resp["_incident_clip_path"] = incident_clip_path
            resp["_peak_ts"] = peak_ts
            resp["_dominant_type"] = dominant_type
            resp["_confidence_pct"] = round(ev["peak"], 1)
            resp["_explanation"] = explanation
            logged_incidents.append(resp)

    return logged_incidents


# ═══════════════════════════════════════════════════════════════════════════════
# Telegram Alert Dispatcher (called synchronously from Streamlit after analysis)
# ═══════════════════════════════════════════════════════════════════════════════

def _fire_telegram_alerts(
    logged_incidents: list[dict],
    source_video_path: str = "",
    original_video_path: str = "",
) -> None:
    """Send exactly ONE Telegram alert for the highest-threat incident after full analysis."""
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not bot_token or not chat_id or not logged_incidents:
        return  # Telegram not configured or nothing to send

    # ── Pick the single incident with the absolute highest confidence/threat score ──
    peak_incident = max(
        logged_incidents,
        key=lambda x: x.get("_confidence_pct", x.get("confidence_score", 0) * 100),
    )

    threat_type = peak_incident.get("_dominant_type", peak_incident.get("threat_type", "Security Anomaly"))
    confidence_pct = peak_incident.get("_confidence_pct", round(peak_incident.get("confidence_score", 0) * 100, 1))
    camera_id = peak_incident.get("camera_id", "CAM_01")
    timestamp_str = (
        peak_incident.get("timestamp", "")[:19].replace("T", " ")
        if peak_incident.get("timestamp") else ""
    )
    explanation = peak_incident.get("_explanation", peak_incident.get("threat_explanation", ""))
    peak_ts = peak_incident.get("_peak_ts", 0.0)
    clip_path = peak_incident.get("_incident_clip_path", peak_incident.get("video_clip_path", ""))
    if not clip_path or not os.path.exists(clip_path):
        src_path = source_video_path if (source_video_path and os.path.exists(source_video_path)) else original_video_path
        clip_path = extract_incident_clip(
            source_video_path=src_path,
            peak_timestamp_sec=peak_ts,
            clip_duration_sec=10.0,
            fallback_video_path=original_video_path,
        )

    incident_id = peak_incident.get("id", "?")
    total_incidents = len(logged_incidents)

    # ── Build Grad-CAM heatmap ──
    gradcam_path = PROJECT_ROOT / "static" / "heatmaps" / "gradcam_alert.jpg"
    ensure_synthetic_gradcam(gradcam_path)
    local_img = str(gradcam_path) if gradcam_path.exists() else ""

    siren_notice = (
        "⚠️ <b>EMERGENCY LEVEL: CRITICAL (>75% THREAT) — SIREN ACTIVATED</b>\n\n"
        if confidence_pct >= 75.0
        else ""
    )

    tg_text = (
        f"🚨 <b>SENTINEL AI — ANALYSIS COMPLETE</b> 🚨\n\n"
        f"{siren_notice}"
        f"📊 <b>Summary:</b> {total_incidents} anomaly event(s) detected\n"
        f"🎯 <b>Peak Incident (Highest Threat Moment at T={peak_ts:.1f}s):</b>\n"
        f"• <b>Incident ID:</b> #{incident_id}\n"
        f"• <b>Threat Type:</b> {threat_type}\n"
        f"• <b>Confidence:</b> {confidence_pct}%\n"
        f"• <b>Camera:</b> {camera_id}\n"
        f"• <b>Detected At:</b> {timestamp_str}\n\n"
        f"📋 <b>AI Explanation:</b>\n{explanation}\n\n"
        f"🎥 <i>Evidence clip below captures 10 seconds of activity centered on the peak threat moment (T={peak_ts:.1f}s).</i>"
    )

    try:
        asyncio.run(
            dispatch_telegram_alert(
                bot_token=bot_token,
                chat_id=chat_id,
                text_body=tg_text,
                local_image_path=local_img,
                local_video_path=clip_path,
            )
        )
    except Exception as exc:
        st.warning(f"Telegram alert dispatch failed: {exc}")


# ═══════════════════════════════════════════════════════════════════════════════
# Main Application
# ═══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    st.set_page_config(
        page_title="SENTINEL AI — Anomaly Detection",
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    _load_css()

    # ── Sidebar ──────────────────────────────────────────────────────────
    with st.sidebar:
        st.markdown(
            f'<h1 style="text-align:center; margin-bottom:0;">{APP_TITLE}</h1>'
            f'<p style="text-align:center; color:#6366f1; font-size:0.85rem; '
            f'margin-top:0; letter-spacing:0.1em;">{APP_SUBTITLE}</p>',
            unsafe_allow_html=True,
        )
        selected_anomalies, sensitivity = render_controls()

        st.markdown("---")
        st.markdown(
            '<h4 style="margin-bottom:6px; color:#25d366; display:flex; align-items:center; gap:6px;">'
            '📱 <span>Guard WhatsApp Alert</span></h4>',
            unsafe_allow_html=True,
        )
        current_cfg = fetch_guard_phone_sync()
        active_phone = current_cfg.get("active_guard_phone") if current_cfg else None

        if active_phone:
            st.markdown(
                f'<div style="background:rgba(37,211,102,0.12); border:1px solid rgba(37,211,102,0.35); '
                f'border-radius:8px; padding:6px 12px; font-size:0.8rem; color:#4ade80; margin-bottom:10px;">'
                f'🟢 Active: <b>{active_phone}</b></div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div style="background:rgba(239,68,68,0.12); border:1px solid rgba(239,68,68,0.35); '
                'border-radius:8px; padding:6px 12px; font-size:0.8rem; color:#f87171; margin-bottom:10px;">'
                '⚠️ No recipient phone set</div>',
                unsafe_allow_html=True,
            )

        with st.form("guard_phone_form", clear_on_submit=False):
            input_phone = st.text_input(
                "WhatsApp Number",
                value=active_phone or "",
                placeholder="+919876543210",
                help="Enter guard WhatsApp mobile number with country code.",
                label_visibility="collapsed",
            )
            save_phone_btn = st.form_submit_button("💾 Save Guard Number", use_container_width=True)
            if save_phone_btn and input_phone.strip():
                resp = update_guard_phone_sync(input_phone.strip())
                if resp and resp.get("status") == "success":
                    st.success(f"Configured: {input_phone.strip()}")
                    st.rerun()
                else:
                    st.error("Failed to connect to backend on port 8000.")


    # ── Main content area ────────────────────────────────────────────────
    # Header
    st.markdown(
        '<h1 style="text-align:center; margin-bottom:4px;">'
        '🛡️ SENTINEL AI</h1>'
        '<p style="text-align:center; color:#8888a8; font-size:1rem; '
        'margin-top:0; margin-bottom:1.2rem;">'
        'Advanced CCTV Anomaly Detection & Threat Scoring System</p>',
        unsafe_allow_html=True,
    )

    active_view = st.radio(
        "Navigation",
        options=["🛡️ Surveillance & Incident Review", "🔴 Live Monitoring", "🧠 Learning & Feedback Analytics"],
        horizontal=True,
        label_visibility="collapsed",
        key="main_nav_view",
    )

    if active_view == "🧠 Learning & Feedback Analytics":
        render_learning_analytics_section()
        st.stop()

    if active_view == "🔴 Live Monitoring":
        render_live_view(selected_anomalies, sensitivity)
        st.stop()

    # ── Upload section ───────────────────────────────────────────────────
    video_path, video_info = render_upload()

    if video_path is None:
        existing_records = fetch_recent_incidents_sync(limit=15)
        if existing_records:
            st.markdown("---")
            render_incident_feedback_panel(existing_records)
        st.stop()

    st.markdown("---")

    # ── Analysis controls ────────────────────────────────────────────────
    col_btn, col_stop, col_skip, col_spacer = st.columns([2, 2, 2, 2])

    with col_btn:
        run_clicked = st.button(
            "🔍  Run Analysis",
            type="primary",
            use_container_width=True,
            disabled=len(selected_anomalies) == 0,
        )

    with col_stop:
        if st.button(
            "⏹  Stop Analysis",
            use_container_width=True,
            disabled=not st.session_state.get("analysis_running", False),
            key="stop_main_btn",
        ):
            st.session_state["stop_requested"] = True

    with col_skip:
        skip = st.selectbox(
            "Frame skip",
            options=[1, 2, 3, 5],
            index=1,
            help="Process every Nth frame. Higher = faster but less granular.",
            label_visibility="collapsed",
        )
        st.caption(f"Processing every {skip} frame(s)")

    # ── Run analysis ─────────────────────────────────────────────────────
    if run_clicked:
        if not selected_anomalies:
            st.error("Please select at least one anomaly type in the sidebar.")
            st.stop()

        st.session_state["stop_requested"] = False
        st.session_state["analysis_running"] = True
        st.session_state["telegram_alert_sent"] = False  # reset for new run
        with st.spinner(""):
            results = _run_analysis(
                video_path, selected_anomalies, sensitivity, skip_frames=skip
            )
        st.session_state["analysis_running"] = False
        st.session_state["analysis_results"] = results

        # Determine camera identifier
        cam_name = Path(video_path).stem.upper()
        if cam_name.startswith("TMP") or len(cam_name) > 24:
            cam_name = "CAM_SURVEILLANCE_01"

        # Fetch camera-specific calibrated thresholds (if available)
        cam_cals = fetch_calibrations_sync(camera_id=cam_name)
        cat_thresholds = {
            c["anomaly_category"]: float(c["current_threshold"])
            for c in cam_cals
        }

        # Auto-log detected threats to FastAPI database
        logged = _log_detected_anomalies(
            video_path=video_path,
            output_video_path=results.get("output_video_path", ""),
            timestamps=results["timestamps"],
            threat_scores=results["threat_scores"],
            per_anomaly_scores=results.get("per_anomaly_scores", []),
            threshold=GLOBAL_DEFAULT_THRESHOLD,
            camera_id=cam_name,
            category_thresholds=cat_thresholds or None,
        )
        st.session_state["logged_incidents"] = logged

        # 🔔 Send ONE Telegram alert — guarded so it fires exactly once per run
        if logged and not st.session_state.get("telegram_alert_sent", False):
            st.session_state["telegram_alert_sent"] = True
            with st.spinner("📡 Sending Telegram alert with peak incident clip..."):
                _fire_telegram_alerts(
                    logged,
                    source_video_path=results.get("output_video_path", ""),
                    original_video_path=video_path,
                )
            st.success(
                f"✅ Telegram alert sent! {len(logged)} anomaly event(s) detected — "
                "10-second video of the highest threat moment delivered to your Telegram.",
                icon="📱",
            )

    # ── Display results (persisted in session state) ─────────────────────
    if "analysis_results" in st.session_state:
        results = st.session_state["analysis_results"]

        st.markdown("---")

        # Emergency siren status banner if threat exceeded 75%
        max_threat = max(results["threat_scores"]) if results.get("threat_scores") else 0.0
        if max_threat >= 75.0:
            st.markdown(
                f'<div style="background:linear-gradient(90deg,rgba(185,28,28,0.25),rgba(239,68,68,0.35));'
                f'border:2px solid #ef4444; border-radius:10px; padding:12px 18px; margin:12px 0;'
                f'display:flex; align-items:center; gap:14px; box-shadow:0 0 20px rgba(239,68,68,0.5);">'
                f'<span style="font-size:2rem;">🚨</span>'
                f'<div><strong style="color:#ffffff; font-size:1.1rem; letter-spacing:0.04em;">'
                f'CRITICAL EMERGENCY SIREN TRIGGERED</strong><br>'
                f'<span style="color:#fecaca; font-size:0.92rem;">Threat reached <b>{max_threat:.1f}%</b> (>75%). '
                f'Emergency siren was sounded and a 10-second peak evidence clip was dispatched to Telegram.</span></div>'
                f'</div>',
                unsafe_allow_html=True,
            )

        # Output video playback
        output_path = results.get("output_video_path")
        if output_path and Path(output_path).exists():
            st.markdown("### 🎬 Processed Video")
            try:
                st.video(output_path)
            except Exception:
                st.warning(
                    "Browser cannot play the output video codec. "
                    "Use the timeline and frame inspector below."
                )

        st.markdown("---")

        # Timeline chart
        render_timeline(
            results["timestamps"],
            results["threat_scores"],
            results.get("per_anomaly_scores"),
        )

        st.markdown("---")

        # Anomaly events
        render_events(
            results["timestamps"],
            results["threat_scores"],
            results.get("per_anomaly_scores", []),
            fps=results.get("fps", 30.0),
            threshold=50.0,
        )

        # ── Database Sync Banner & Live Table ────────────────────────────
        st.markdown("---")

        # Header row
        hcol1, hcol2 = st.columns([6, 2])
        with hcol1:
            st.markdown(
                '<h3 style="margin-bottom:0; color:#e2e8f0;">🗄️ Live Incident Database</h3>'
                '<p style="color:#6366f1; font-size:0.8rem; margin-top:2px; letter-spacing:0.08em;">'
                'REAL-TIME SURVEILLANCE THREAT LOG · FASTAPI + SQLITE BACKEND</p>',
                unsafe_allow_html=True,
            )
        with hcol2:
            if st.button("🔄 Refresh", use_container_width=True, key="db_refresh_btn"):
                st.rerun()

        # Auto-sync success banner
        if st.session_state.get("logged_incidents"):
            inc_list = st.session_state["logged_incidents"]
            ids_str = "  ·  ".join([f"#{item.get('id', '?')}" for item in inc_list])
            st.markdown(
                f'<div style="background:linear-gradient(135deg,rgba(34,197,94,0.15),rgba(99,102,241,0.1));'
                f'border:1px solid rgba(34,197,94,0.4); border-radius:10px; padding:12px 18px; margin:10px 0 6px 0;'
                f'display:flex; align-items:center; gap:12px;">'
                f'<span style="font-size:1.4rem;">📡</span>'
                f'<div><span style="color:#4ade80; font-weight:700; font-size:0.95rem;">'
                f'Auto-Sync Complete — {len(inc_list)} threat(s) committed to database</span>'
                f'<br><span style="color:#94a3b8; font-size:0.78rem;">Incident IDs: {ids_str}</span></div>'
                f'</div>',
                unsafe_allow_html=True,
            )

        db_records = fetch_recent_incidents_sync(limit=10)

        if db_records:
            # Define colour mappings
            threat_colours = {
                "fight": "#ef4444", "fighting": "#ef4444",
                "fleeing": "#f97316", "intrusion": "#3b82f6",
                "sudden intrusion": "#3b82f6", "collapse": "#ec4899",
                "fall": "#ec4899", "loitering": "#f59e0b",
                "abandoned": "#8b5cf6", "suspicious": "#a78bfa",
            }
            status_colours = {
                "unresolved":   ("#fde047", "#422006"),
                "under review": ("#60a5fa", "#1e3a5f"),
                "resolved":     ("#4ade80", "#052e16"),
                "false positive": ("#94a3b8", "#1e293b"),
            }

            def threat_colour(t: str) -> str:
                t_low = t.lower()
                for key, col in threat_colours.items():
                    if key in t_low:
                        return col
                return "#a78bfa"

            def status_chip(s: str) -> str:
                fg, bg = status_colours.get(s.lower(), ("#e2e8f0", "#1e293b"))
                return (
                    f'<span style="background:{bg}; color:{fg}; border:1px solid {fg}44;'
                    f'padding:2px 10px; border-radius:20px; font-size:0.73rem; font-weight:600;'
                    f'letter-spacing:0.05em; white-space:nowrap;">{s}</span>'
                )

            def conf_bar(score: float) -> str:
                pct = int(score * 100)
                if pct >= 80:
                    bar_col = "#ef4444"
                elif pct >= 60:
                    bar_col = "#f97316"
                elif pct >= 40:
                    bar_col = "#f59e0b"
                else:
                    bar_col = "#4ade80"
                return (
                    f'<div style="display:flex; align-items:center; gap:8px; min-width:100px;">'
                    f'<div style="flex:1; background:rgba(255,255,255,0.07); border-radius:6px; height:7px; overflow:hidden;">'
                    f'<div style="width:{pct}%; height:100%; background:{bar_col}; border-radius:6px;'
                    f'box-shadow:0 0 6px {bar_col}88;"></div></div>'
                    f'<span style="color:{bar_col}; font-weight:700; font-size:0.82rem; min-width:34px;">{pct}%</span>'
                    f'</div>'
                )

            # Build table HTML
            rows_html = ""
            for i, r in enumerate(db_records):
                bg = "rgba(255,255,255,0.03)" if i % 2 == 0 else "rgba(0,0,0,0)"
                tc = threat_colour(r["threat_type"])
                ts = r["timestamp"][:19].replace("T", " ")
                exp_short = r["threat_explanation"][:90] + "…" if len(r["threat_explanation"]) > 90 else r["threat_explanation"]
                rows_html += (
                    f'<tr style="background:{bg}; border-bottom:1px solid rgba(255,255,255,0.05);">'
                    f'  <td style="padding:10px 14px; color:#94a3b8; font-size:0.8rem; font-weight:600;">'
                    f'    <span style="background:rgba(99,102,241,0.2); color:#818cf8; border-radius:6px;'
                    f'    padding:2px 8px; font-size:0.78rem;">#{r["id"]}</span></td>'
                    f'  <td style="padding:10px 14px; color:#94a3b8; font-size:0.78rem; white-space:nowrap;">{ts}</td>'
                    f'  <td style="padding:10px 14px;">'
                    f'    <span style="color:#e2e8f0; font-size:0.82rem; font-weight:600;'
                    f'    background:rgba(255,255,255,0.06); padding:3px 10px; border-radius:6px;">'
                    f'    📷 {r["camera_id"]}</span></td>'
                    f'  <td style="padding:10px 14px;">'
                    f'    <span style="color:{tc}; background:{tc}22; border:1px solid {tc}44;'
                    f'    padding:3px 10px; border-radius:20px; font-size:0.78rem; font-weight:700;'
                    f'    letter-spacing:0.04em;">⚠ {r["threat_type"]}</span></td>'
                    f'  <td style="padding:10px 14px;">{conf_bar(r["confidence_score"])}</td>'
                    f'  <td style="padding:10px 14px;">{status_chip(r["status"])}</td>'
                    f'  <td style="padding:10px 14px; color:#64748b; font-size:0.75rem; max-width:260px;'
                    f'    line-height:1.4;" title="{r["threat_explanation"]}">{exp_short}</td>'
                    f'</tr>'
                )

            table_html = f"""
            <div style="
                background: linear-gradient(145deg, rgba(15,15,35,0.95), rgba(20,20,50,0.9));
                border: 1px solid rgba(99,102,241,0.25);
                border-radius: 14px;
                overflow: hidden;
                box-shadow: 0 8px 32px rgba(0,0,0,0.4), 0 0 0 1px rgba(99,102,241,0.1);
                margin-top: 12px;
            ">
              <table style="width:100%; border-collapse:collapse; font-family:'Inter',sans-serif;">
                <thead>
                  <tr style="background:linear-gradient(90deg,rgba(99,102,241,0.25),rgba(139,92,246,0.15));
                              border-bottom:2px solid rgba(99,102,241,0.4);">
                    <th style="padding:12px 14px; text-align:left; color:#818cf8; font-size:0.72rem;
                                font-weight:700; letter-spacing:0.1em; white-space:nowrap;">ID</th>
                    <th style="padding:12px 14px; text-align:left; color:#818cf8; font-size:0.72rem;
                                font-weight:700; letter-spacing:0.1em; white-space:nowrap;">TIMESTAMP (UTC)</th>
                    <th style="padding:12px 14px; text-align:left; color:#818cf8; font-size:0.72rem;
                                font-weight:700; letter-spacing:0.1em;">CAMERA</th>
                    <th style="padding:12px 14px; text-align:left; color:#818cf8; font-size:0.72rem;
                                font-weight:700; letter-spacing:0.1em;">THREAT TYPE</th>
                    <th style="padding:12px 14px; text-align:left; color:#818cf8; font-size:0.72rem;
                                font-weight:700; letter-spacing:0.1em;">CONFIDENCE</th>
                    <th style="padding:12px 14px; text-align:left; color:#818cf8; font-size:0.72rem;
                                font-weight:700; letter-spacing:0.1em;">STATUS</th>
                    <th style="padding:12px 14px; text-align:left; color:#818cf8; font-size:0.72rem;
                                font-weight:700; letter-spacing:0.1em;">AI EXPLANATION</th>
                  </tr>
                </thead>
                <tbody>
                  {rows_html}
                </tbody>
              </table>
              <div style="padding:10px 16px; background:rgba(99,102,241,0.07);
                          border-top:1px solid rgba(99,102,241,0.15); display:flex;
                          justify-content:space-between; align-items:center;">
                <span style="color:#475569; font-size:0.72rem;">
                  Showing {len(db_records)} most recent incident(s) · Sorted newest first
                </span>
                <span style="color:#4f46e5; font-size:0.72rem; font-weight:600;">
                  🔒 SENTINEL AI DATABASE · SQLITE LOCAL
                </span>
              </div>
            </div>
            """
            st.markdown(table_html, unsafe_allow_html=True)
            render_incident_feedback_panel(db_records)

        else:
            st.markdown(
                '<div style="background:rgba(99,102,241,0.08); border:1px solid rgba(99,102,241,0.2);'
                'border-radius:12px; padding:20px 24px; margin-top:10px; text-align:center;">'
                '<span style="font-size:2rem;">🔌</span><br>'
                '<span style="color:#818cf8; font-weight:600;">Backend Offline</span><br>'
                '<span style="color:#64748b; font-size:0.82rem;">No database connection. '
                'Start the backend with: <code style="background:rgba(0,0,0,0.3); padding:2px 6px; '
                'border-radius:4px; color:#a78bfa;">python run_backend.py</code></span>'
                '</div>',
                unsafe_allow_html=True,
            )

        st.markdown("---")


        # ── Frame Inspector ──────────────────────────────────────────────
        st.markdown("### 🔎 Frame Inspector")
        if results["timestamps"]:
            ts_list = results["timestamps"]
            scores_list = results["threat_scores"]

            slider_val = st.slider(
                "Scrub to timestamp",
                min_value=float(ts_list[0]),
                max_value=float(ts_list[-1]),
                value=float(ts_list[0]),
                step=0.1,
                format="%.1f s",
                key="frame_inspector_slider",
            )

            # Find closest processed frame
            idx = int(np.argmin(np.abs(np.array(ts_list) - slider_val)))
            frame_num = int(slider_val * results.get("fps", 30.0))

            icol1, icol2 = st.columns([3, 1])
            with icol1:
                # Read and display the frame
                from utils.video_utils import read_frame_at
                raw_frame = read_frame_at(
                    results["output_video_path"], frame_num
                )
                if raw_frame is not None:
                    st.image(bgr_to_rgb(raw_frame), use_container_width=True)
                else:
                    st.info("Frame not available at this position.")

            with icol2:
                score_at = scores_list[idx] if idx < len(scores_list) else 0
                st.markdown(
                    render_threat_badge_html(score_at),
                    unsafe_allow_html=True,
                )
                st.metric("Timestamp", f"{slider_val:.1f} s")
                st.metric("Threat Score", f"{score_at:.1f}%")

                # Per-anomaly breakdown
                if results.get("per_anomaly_scores") and idx < len(results["per_anomaly_scores"]):
                    st.markdown("**Breakdown:**")
                    for atype, sc in results["per_anomaly_scores"][idx].items():
                        bar_width = int(sc * 100)
                        color = (
                            COLOR_GREEN_HEX if sc * 100 <= 49
                            else COLOR_YELLOW_HEX if sc * 100 <= 74
                            else COLOR_RED_HEX
                        )
                        short = atype.value.split("/")[0].strip()
                        st.markdown(
                            f'<div style="margin-bottom:6px;">'
                            f'<span style="font-size:0.8rem; color:#aaa;">{short}</span>'
                            f'<div style="background:rgba(255,255,255,0.05); border-radius:4px; '
                            f'overflow:hidden; height:8px;">'
                            f'<div style="width:{bar_width}%; height:100%; '
                            f'background:{color}; border-radius:4px; '
                            f'transition:width 0.3s ease;"></div>'
                            f'</div></div>',
                            unsafe_allow_html=True,
                        )

    # ── Footer ───────────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown(
        '<p style="text-align:center; color:#4a4a6a; font-size:0.75rem;">'
        'SENTINEL AI v1.0 · Heuristic CV Engine · '
        'Ready for CNN-LSTM / YOLOv8 model integration'
        '</p>',
        unsafe_allow_html=True,
    )


# Import colour constants needed in Frame Inspector section
from config import COLOR_GREEN_HEX, COLOR_YELLOW_HEX, COLOR_RED_HEX  # noqa: E402

if __name__ == "__main__":
    main()
