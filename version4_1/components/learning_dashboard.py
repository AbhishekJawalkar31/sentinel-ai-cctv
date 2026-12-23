"""
learning_dashboard.py — Streamlit UI for Human-in-the-Loop Feedback & Adaptive Learning.

Provides:
1. ``render_incident_feedback_panel`` — Per-incident review controls (True Anomaly,
   False Alarm, Uncertain), duplicate-review protection / explicit update flow,
   and feedback status indicators.
2. ``render_learning_analytics_section`` — Full "Learning & Feedback Analytics"
   dashboard with filters, KPIs, Plotly charts, camera calibration status,
   adjustment history, admin reset, and CSV/JSON training sample export.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import cv2
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config import AnomalyType, GLOBAL_DEFAULT_THRESHOLD
from utils.backend_client import (
    export_training_samples_sync,
    fetch_all_feedback_sync,
    fetch_calibration_history_sync,
    fetch_calibrations_sync,
    fetch_feedback_stats_sync,
    fetch_incident_feedback_sync,
    fetch_recent_incidents_sync,
    reset_calibration_sync,
    submit_feedback_sync,
    update_feedback_sync,
)


def _feedback_badge_html(label: str) -> str:
    styles = {
        "True Anomaly": ("#4ade80", "rgba(34,197,94,0.16)", "✅"),
        "False Alarm": ("#f87171", "rgba(239,68,68,0.16)", "🚫"),
        "Uncertain": ("#facc15", "rgba(234,179,8,0.16)", "❓"),
    }
    fg, bg, icon = styles.get(label, ("#94a3b8", "rgba(148,163,184,0.14)", "•"))
    return (
        f'<span style="background:{bg}; color:{fg}; border:1px solid {fg}55; '
        f'padding:3px 10px; border-radius:20px; font-size:0.78rem; font-weight:600;">'
        f'{icon} {label}</span>'
    )


def _extract_clip_preview_frame(clip_path: str) -> Any:
    """Read the middle frame (RGB) from an incident clip for instant visual preview."""
    try:
        cap = cv2.VideoCapture(clip_path)
        if not cap.isOpened():
            return None
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        if total > 0:
            cap.set(cv2.CAP_PROP_POS_FRAMES, total // 2)
        ret, frame = cap.read()
        cap.release()
        if ret and frame is not None:
            return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    except Exception:
        return None
    return None


def render_incident_feedback_panel(db_records: list[dict[str, Any]]) -> None:
    """Render the interactive incident review & feedback panel."""
    if not db_records:
        return

    with st.expander("📝 Incident Review & Human-in-the-Loop Feedback", expanded=True):
        st.caption(
            "Review detected incidents as **True Anomaly**, **False Alarm**, or **Uncertain**. "
            "Confirmed feedback is stored in SQLite and conservatively calibrates camera-specific thresholds."
        )

        # Build quick lookup of latest feedback per incident
        all_fb = fetch_all_feedback_sync(limit=500)
        fb_by_incident: dict[int, list[dict[str, Any]]] = {}
        for fb in all_fb:
            fb_by_incident.setdefault(int(fb["incident_id"]), []).append(fb)

        options = []
        record_map: dict[str, dict[str, Any]] = {}
        for r in db_records:
            inc_id = int(r["id"])
            reviews = fb_by_incident.get(inc_id, [])
            status_tag = f"[{reviews[0]['feedback_label']}]" if reviews else "[Unreviewed]"
            label = (
                f"#{inc_id} · {r['camera_id']} · {r['threat_type']} "
                f"({int(r['confidence_score'] * 100)}%) {status_tag}"
            )
            options.append(label)
            record_map[label] = r

        col_sel, col_rev = st.columns([2, 1])
        with col_sel:
            selected_label = st.selectbox(
                "Select Incident to Review",
                options=options,
                key="hil_selected_incident",
            )
        with col_rev:
            reviewer_id = st.text_input(
                "Reviewer ID",
                value=st.session_state.get("hil_reviewer_id", "operator"),
                key="hil_reviewer_id_input",
                help="Used to prevent duplicate reviews from the same reviewer.",
            ).strip() or "operator"
            st.session_state["hil_reviewer_id"] = reviewer_id

        inc = record_map[selected_label]
        inc_id = int(inc["id"])
        existing_reviews = fetch_incident_feedback_sync(inc_id)
        my_review = next(
            (r for r in existing_reviews if r.get("reviewer_id") == reviewer_id),
            None,
        )

        # Incident details summary
        dcol1, dcol2, dcol3, dcol4 = st.columns(4)
        dcol1.metric("Incident ID", f"#{inc_id}")
        dcol2.metric("Camera", inc["camera_id"])
        dcol3.metric("Original Score", f"{inc['confidence_score'] * 100:.1f}%")
        cal_t = inc.get("calibrated_threshold")
        dcol4.metric(
            "Threshold Used",
            f"{cal_t:.1f}%" if cal_t is not None else f"{GLOBAL_DEFAULT_THRESHOLD:.1f}%",
        )

        # Visual Evidence Preview (Video Clip + Keyframe + AI Explanation)
        clip_path = inc.get("video_clip_path") or ""
        clip_exists = bool(clip_path and Path(clip_path).exists())
        ev_col1, ev_col2 = st.columns([3, 2])
        with ev_col1:
            if clip_exists:
                st.markdown(f"**🎥 Evidence Clip (`{Path(clip_path).name}`)**")
                st.video(clip_path)
                preview_rgb = _extract_clip_preview_frame(clip_path)
                if preview_rgb is not None:
                    with st.expander("🖼️ Peak Moment Snapshot (if video codec doesn't play in browser)", expanded=False):
                        st.image(preview_rgb, caption=f"Incident #{inc_id} — Peak Frame Preview", use_container_width=True)
            else:
                st.info(f"Evidence clip not found on disk (`{clip_path or 'N/A'}`).")

        with ev_col2:
            ts_str = str(inc.get("timestamp", ""))[:19].replace("T", " ")
            st.markdown("**📋 Incident Context**")
            st.markdown(f"- **Threat Type:** `{inc.get('threat_type', 'Unknown')}`")
            st.markdown(f"- **Timestamp (UTC):** `{ts_str}`")
            st.markdown(f"- **Status:** `{inc.get('status', 'Unresolved')}`")
            st.markdown(f"- **AI Explanation:** {inc.get('threat_explanation', 'N/A')}")

        if existing_reviews:
            badges = " ".join(_feedback_badge_html(r["feedback_label"]) + f" <span style='color:#94a3b8;font-size:0.76rem;'>by {r['reviewer_id']}</span>" for r in existing_reviews)
            st.markdown(f"**Current Feedback Status:** {badges}", unsafe_allow_html=True)
        else:
            st.markdown("**Current Feedback Status:** <span style='color:#94a3b8;'>Pending Review</span>", unsafe_allow_html=True)

        default_comment = my_review.get("comments") or "" if my_review else ""
        comments = st.text_input(
            "Reviewer Comments (optional)",
            value=default_comment,
            key=f"hil_comments_{inc_id}_{reviewer_id}",
            placeholder="e.g., Normal crowd flow at entrance, or confirmed altercation...",
        )

        if my_review:
            st.info(
                f"You (`{reviewer_id}`) already classified Incident #{inc_id} as "
                f"**{my_review['feedback_label']}**. Clicking a button below will explicitly update your review."
            )

        bcol1, bcol2, bcol3 = st.columns(3)
        action_label: str | None = None
        if bcol1.button("✅ True Anomaly", key=f"btn_true_{inc_id}", use_container_width=True):
            action_label = "True Anomaly"
        if bcol2.button("🚫 False Alarm", key=f"btn_false_{inc_id}", use_container_width=True):
            action_label = "False Alarm"
        if bcol3.button("❓ Uncertain", key=f"btn_unc_{inc_id}", use_container_width=True):
            action_label = "Uncertain"

        if action_label:
            if my_review:
                ok, _, err = update_feedback_sync(
                    incident_id=inc_id,
                    feedback_label=action_label,
                    reviewer_id=reviewer_id,
                    comments=comments or None,
                )
                verb = "updated"
            else:
                ok, _, err = submit_feedback_sync(
                    incident_id=inc_id,
                    feedback_label=action_label,
                    reviewer_id=reviewer_id,
                    comments=comments or None,
                )
                verb = "submitted"

            if ok:
                st.success(f"Feedback {verb} for Incident #{inc_id}: **{action_label}**")
                st.rerun()
            else:
                st.error(f"Could not save feedback: {err}")


def render_learning_analytics_section() -> None:
    """Render the complete Learning & Feedback Analytics dashboard."""
    st.markdown("## 🧠 Learning & Feedback Analytics")
    st.caption(
        "Monitor human review metrics, camera-specific adaptive thresholds, calibration history, "
        "and export verified samples for offline model retraining."
    )

    all_incidents = fetch_recent_incidents_sync(limit=100)
    all_feedback = fetch_all_feedback_sync(limit=500)

    cameras = sorted(
        {r["camera_id"] for r in all_incidents} | {f["camera_id"] for f in all_feedback}
    )
    anomaly_cats = sorted(
        {at.value.split("/")[0].strip() for at in AnomalyType}
        | {f["detected_anomaly_type"] for f in all_feedback}
    )

    # ── Filters ──────────────────────────────────────────────────────────
    with st.expander("🔍 Analytics Filters", expanded=True):
        fcol1, fcol2, fcol3, fcol4 = st.columns(4)
        cam_filter = fcol1.selectbox(
            "Camera ID", ["All"] + cameras, key="analytics_cam_filter"
        )
        cat_filter = fcol2.selectbox(
            "Anomaly Type", ["All"] + anomaly_cats, key="analytics_cat_filter"
        )
        label_filter = fcol3.selectbox(
            "Feedback Classification",
            ["All", "True Anomaly", "False Alarm", "Uncertain"],
            key="analytics_label_filter",
        )
        date_range = fcol4.date_input(
            "Date Range",
            value=(date.today() - timedelta(days=30), date.today() + timedelta(days=1)),
            key="analytics_date_range",
        )

    cam_param = None if cam_filter == "All" else cam_filter
    cat_param = None if cat_filter == "All" else cat_filter
    lbl_param = None if label_filter == "All" else label_filter

    start_iso = None
    end_iso = None
    if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
        start_iso = f"{date_range[0].isoformat()}T00:00:00+00:00"
        end_iso = f"{date_range[1].isoformat()}T23:59:59+00:00"

    stats = fetch_feedback_stats_sync(
        camera_id=cam_param,
        anomaly_type=cat_param,
        feedback_label=lbl_param,
        start_date=start_iso,
        end_date=end_iso,
    )

    if stats is None:
        st.warning("Backend offline — start the FastAPI server to view Learning & Feedback Analytics.")
        return

    # ── KPI Metrics ──────────────────────────────────────────────────────
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Total Reviewed", stats["total_reviewed"])
    k2.metric("✅ True Anomalies", stats["true_anomaly_count"])
    k3.metric("🚫 False Alarms", stats["false_alarm_count"])
    k4.metric("❓ Uncertain", stats["uncertain_count"])
    k5.metric("False Alarm Rate", f"{stats['false_alarm_percentage']:.1f}%")

    # Before vs After Calibration
    b1, b2 = st.columns(2)
    b1.metric("Incidents Before First Calibration", stats["before_calibration_incidents"])
    b2.metric("Incidents After First Calibration", stats["after_calibration_incidents"])

    st.markdown("---")

    # ── Camera-wise & Category-wise Charts & Tables ──────────────────────
    ch1, ch2 = st.columns(2)

    with ch1:
        st.markdown("### 📷 Camera-Wise Feedback")
        cam_stats = stats.get("camera_stats", [])
        if cam_stats:
            df_cam = pd.DataFrame(cam_stats)
            fig_cam = go.Figure(
                data=[
                    go.Bar(name="True Anomaly", x=df_cam["camera_id"], y=df_cam["true_anomaly"], marker_color="#4ade80"),
                    go.Bar(name="False Alarm", x=df_cam["camera_id"], y=df_cam["false_alarm"], marker_color="#f87171"),
                    go.Bar(name="Uncertain", x=df_cam["camera_id"], y=df_cam["uncertain"], marker_color="#facc15"),
                ]
            )
            fig_cam.update_layout(
                barmode="group",
                template="plotly_dark",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                height=300,
                margin=dict(l=20, r=20, t=20, b=20),
            )
            st.plotly_chart(fig_cam, use_container_width=True)
            st.dataframe(df_cam, use_container_width=True, hide_index=True)
        else:
            st.info("No camera feedback data matching the selected filters.")

    with ch2:
        st.markdown("### 🎯 Anomaly-Category Feedback")
        cat_stats = stats.get("category_stats", [])
        if cat_stats:
            df_cat = pd.DataFrame(cat_stats)
            fig_cat = go.Figure(
                data=[
                    go.Bar(name="True Anomaly", x=df_cat["anomaly_type"], y=df_cat["true_anomaly"], marker_color="#4ade80"),
                    go.Bar(name="False Alarm", x=df_cat["anomaly_type"], y=df_cat["false_alarm"], marker_color="#f87171"),
                    go.Bar(name="Uncertain", x=df_cat["anomaly_type"], y=df_cat["uncertain"], marker_color="#facc15"),
                ]
            )
            fig_cat.update_layout(
                barmode="group",
                template="plotly_dark",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                height=300,
                margin=dict(l=20, r=20, t=20, b=20),
            )
            st.plotly_chart(fig_cat, use_container_width=True)
            st.dataframe(df_cat, use_container_width=True, hide_index=True)
        else:
            st.info("No category feedback data matching the selected filters.")

    st.markdown("---")

    # ── Camera Calibration Status ────────────────────────────────────────
    st.markdown("### 🎚️ Camera-Specific Detection Thresholds")
    cals = fetch_calibrations_sync(camera_id=cam_param)
    if cals:
        df_cals = pd.DataFrame(cals)[
            [
                "camera_id",
                "anomaly_category",
                "current_threshold",
                "default_threshold",
                "sample_size",
                "true_anomaly_count",
                "false_alarm_count",
                "updated_at",
            ]
        ]
        st.dataframe(df_cals, use_container_width=True, hide_index=True)
    else:
        st.info(
            f"All cameras are currently using the global default threshold ({GLOBAL_DEFAULT_THRESHOLD:.1f}%)."
        )

    # ── Adaptive Learning History ────────────────────────────────────────
    st.markdown("### 📜 Threshold Adjustment History")
    history = fetch_calibration_history_sync(camera_id=cam_param, anomaly_category=cat_param)
    if history:
        df_hist = pd.DataFrame(history)[
            [
                "created_at",
                "camera_id",
                "anomaly_category",
                "previous_threshold",
                "new_threshold",
                "feedback_sample_size",
                "reason",
            ]
        ]
        st.dataframe(df_hist, use_container_width=True, hide_index=True)
    else:
        st.info("No threshold adjustments recorded yet. Adjustments occur once minimum decisive feedback is reached.")

    # ── Admin Reset Calibration ──────────────────────────────────────────
    with st.expander("🛡️ Administrator: Reset Camera Calibration", expanded=False):
        st.caption(
            "Reset a camera's adaptive threshold(s) back to the global default without deleting any feedback records."
        )
        rcol1, rcol2, rcol3 = st.columns(3)
        reset_cam = rcol1.selectbox(
            "Camera to Reset",
            options=cameras if cameras else ["CAM_SURVEILLANCE_01"],
            key="admin_reset_cam",
        )
        reset_cat = rcol2.selectbox(
            "Anomaly Category",
            options=["All Categories"] + anomaly_cats,
            key="admin_reset_cat",
        )
        admin_id = rcol3.text_input("Administrator ID", value="admin", key="admin_reset_id")
        confirm_reset = st.checkbox(
            "Confirm administrator reset to global default",
            key="admin_reset_confirm",
        )
        if st.button("🔄 Reset Camera Calibration", disabled=not confirm_reset, key="btn_admin_reset"):
            cat_arg = None if reset_cat == "All Categories" else reset_cat
            res = reset_calibration_sync(
                camera_id=reset_cam,
                anomaly_category=cat_arg,
                admin_id=admin_id.strip() or "admin",
            )
            if res is not None:
                st.success(f"Calibration reset for `{reset_cam}` ({reset_cat}). Feedback records preserved.")
                st.rerun()
            else:
                st.error("Failed to reset camera calibration.")

    st.markdown("---")

    # ── Model Retraining Preparation (Safe Export) ───────────────────────
    st.markdown("### 📦 Export Reviewed Samples for Offline Retraining")
    st.caption(
        "Exports structured metadata with video clip references. "
        "**Uncertain** samples are excluded by default."
    )
    ecol1, ecol2, ecol3 = st.columns([1, 1, 2])
    include_unc = ecol1.checkbox("Include Uncertain samples", value=False, key="export_inc_unc")
    csv_bytes = export_training_samples_sync(
        export_format="csv",
        include_uncertain=include_unc,
        camera_id=cam_param,
        anomaly_type=cat_param,
    )
    json_bytes = export_training_samples_sync(
        export_format="json",
        include_uncertain=include_unc,
        camera_id=cam_param,
        anomaly_type=cat_param,
    )
    if csv_bytes is not None:
        ecol2.download_button(
            "⬇️ Download CSV",
            data=csv_bytes,
            file_name="sentinel_reviewed_samples.csv",
            mime="text/csv",
            use_container_width=True,
        )
    if json_bytes is not None:
        ecol3.download_button(
            "⬇️ Download JSON",
            data=json_bytes,
            file_name="sentinel_reviewed_samples.json",
            mime="application/json",
            use_container_width=True,
        )
