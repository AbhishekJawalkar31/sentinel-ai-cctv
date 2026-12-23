"""
timeline.py — Interactive threat-score timeline and anomaly event list.

Uses Plotly for the timeline chart with colour-banded zones.
"""

from __future__ import annotations

import streamlit as st
import plotly.graph_objects as go
import numpy as np

from config import (
    AnomalyType,
    THREAT_NORMAL_MAX,
    THREAT_WARNING_MAX,
    COLOR_GREEN_HEX,
    COLOR_YELLOW_HEX,
    COLOR_RED_HEX,
    MIN_ANOMALY_DURATION_SEC,
)
from utils.visualization import threat_color_hex, threat_css_class


def render_timeline(
    timestamps: list[float],
    threat_scores: list[float],
    per_anomaly_scores: list[dict[AnomalyType, float]] | None = None,
) -> None:
    """Render an interactive Plotly timeline of threat scores.

    Args:
        timestamps:        List of timestamps in seconds.
        threat_scores:     List of aggregated threat scores (0–100).
        per_anomaly_scores: Optional per-frame per-anomaly breakdown.
    """
    st.markdown("### 📊 Threat Score Timeline")

    if not timestamps:
        st.info("No data to display.")
        return

    fig = go.Figure()

    # ── Colour-banded background zones ───────────────────────────────────
    fig.add_hrect(
        y0=0, y1=THREAT_NORMAL_MAX,
        fillcolor=COLOR_GREEN_HEX, opacity=0.07,
        layer="below", line_width=0,
    )
    fig.add_hrect(
        y0=THREAT_NORMAL_MAX, y1=THREAT_WARNING_MAX,
        fillcolor=COLOR_YELLOW_HEX, opacity=0.07,
        layer="below", line_width=0,
    )
    fig.add_hrect(
        y0=THREAT_WARNING_MAX, y1=100,
        fillcolor=COLOR_RED_HEX, opacity=0.07,
        layer="below", line_width=0,
    )

    # ── Main threat line ─────────────────────────────────────────────────
    # Build per-point colours
    colours = [threat_color_hex(s) for s in threat_scores]

    fig.add_trace(go.Scatter(
        x=timestamps,
        y=threat_scores,
        mode="lines",
        name="Threat Score",
        line=dict(width=2.5, color="rgba(99,102,241,0.85)"),
        fill="tozeroy",
        fillcolor="rgba(99,102,241,0.08)",
        hovertemplate="Time: %{x:.1f}s<br>Threat: %{y:.1f}%<extra></extra>",
    ))

    # ── Per-anomaly traces (thin, semi-transparent) ──────────────────────
    anomaly_colours = {
        AnomalyType.FIGHTING:      "#ef4444",
        AnomalyType.LOITERING:     "#f59e0b",
        AnomalyType.INTRUSION:     "#3b82f6",
        AnomalyType.ABANDONED_OBJ: "#8b5cf6",
        AnomalyType.FALL:          "#ec4899",
    }

    if per_anomaly_scores and per_anomaly_scores[0]:
        anomaly_types = list(per_anomaly_scores[0].keys())
        for atype in anomaly_types:
            values = [s.get(atype, 0.0) * 100 for s in per_anomaly_scores]
            fig.add_trace(go.Scatter(
                x=timestamps,
                y=values,
                mode="lines",
                name=atype.value.split("/")[0].strip(),
                line=dict(width=1.2, color=anomaly_colours.get(atype, "#888"), dash="dot"),
                opacity=0.6,
                hovertemplate=f"{atype.value}<br>Time: %{{x:.1f}}s<br>Score: %{{y:.1f}}%<extra></extra>",
            ))

    # ── Threshold lines ──────────────────────────────────────────────────
    fig.add_hline(
        y=THREAT_WARNING_MAX, line_dash="dash",
        line_color=COLOR_RED_HEX, opacity=0.5,
        annotation_text="High Alert (75%)",
        annotation_position="top right",
        annotation_font_color=COLOR_RED_HEX,
        annotation_font_size=10,
    )
    fig.add_hline(
        y=THREAT_NORMAL_MAX, line_dash="dash",
        line_color=COLOR_YELLOW_HEX, opacity=0.4,
        annotation_text="Warning (50%)",
        annotation_position="top right",
        annotation_font_color=COLOR_YELLOW_HEX,
        annotation_font_size=10,
    )

    # ── Layout ───────────────────────────────────────────────────────────
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(10,10,26,0.5)",
        font=dict(family="Inter, sans-serif", color="#c0c0d0"),
        xaxis=dict(
            title="Time (seconds)",
            gridcolor="rgba(255,255,255,0.04)",
            zeroline=False,
        ),
        yaxis=dict(
            title="Threat Score (%)",
            range=[0, 105],
            gridcolor="rgba(255,255,255,0.04)",
            zeroline=False,
        ),
        margin=dict(l=50, r=20, t=30, b=50),
        height=350,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=-0.35,
            xanchor="center",
            x=0.5,
            font_size=11,
        ),
        hovermode="x unified",
    )

    st.plotly_chart(fig, use_container_width=True)


def render_events(
    timestamps: list[float],
    threat_scores: list[float],
    per_anomaly_scores: list[dict[AnomalyType, float]],
    fps: float = 30.0,
    threshold: float = 50.0,
) -> None:
    """Render a list of detected anomaly events with timestamps.

    An "event" is any moment where the threat score exceeds *threshold*.
    Consecutive frames above threshold are merged into a single event
    spanning the duration.

    Args:
        timestamps:         Per-frame timestamps (seconds).
        threat_scores:      Per-frame threat scores (0–100).
        per_anomaly_scores: Per-frame anomaly breakdowns.
        fps:                Video FPS (for frame-index display).
        threshold:          Minimum score to count as an event.
    """
    st.markdown("### 🚨 Detected Anomaly Events")

    if not timestamps:
        st.info("No data to display.")
        return

    # ── Merge consecutive above-threshold frames into events ─────────
    events: list[dict] = []
    in_event = False
    event_start = 0.0
    event_peak = 0.0
    event_peak_scores: dict[AnomalyType, float] = {}

    for i, (ts, score) in enumerate(zip(timestamps, threat_scores)):
        if score >= threshold:
            if not in_event:
                in_event = True
                event_start = ts
                event_peak = score
                event_peak_scores = dict(per_anomaly_scores[i]) if per_anomaly_scores else {}
            else:
                if score > event_peak:
                    event_peak = score
                    event_peak_scores = dict(per_anomaly_scores[i]) if per_anomaly_scores else {}
        else:
            if in_event:
                # Close event
                events.append({
                    "start": event_start,
                    "end": ts,
                    "peak": event_peak,
                    "scores": event_peak_scores,
                })
                in_event = False

    # Close trailing event
    if in_event:
        events.append({
            "start": event_start,
            "end": timestamps[-1],
            "peak": event_peak,
            "scores": event_peak_scores,
        })

    # Ignore anomaly events shorter than their configured minimum duration
    filtered_events: list[dict] = []
    for ev in events:
        top = max(ev["scores"], key=ev["scores"].get) if ev["scores"] else None
        min_dur = MIN_ANOMALY_DURATION_SEC.get(top, 0.0) if top else 0.0
        if min_dur > 0.0 and (ev["end"] - ev["start"]) < min_dur:
            continue
        filtered_events.append(ev)
    events = filtered_events

    # ── Display ──────────────────────────────────────────────────────
    if not events:
        st.success("✅ No anomalies detected above the threshold.")
        return

    st.markdown(f"**{len(events)}** event(s) detected above **{threshold:.0f}%** threshold:")

    for idx, ev in enumerate(events, 1):
        # Determine dominant anomaly
        dominant = ""
        if ev["scores"]:
            top = max(ev["scores"], key=ev["scores"].get)
            dominant = top.value

        color_class = threat_css_class(ev["peak"])
        color_hex = threat_color_hex(ev["peak"])

        start_fmt = _fmt_time(ev["start"])
        end_fmt = _fmt_time(ev["end"])
        duration = ev["end"] - ev["start"]

        st.markdown(
            f'<div class="event-card" style="border-left-color: {color_hex};">'
            f'  <div style="display:flex; justify-content:space-between; align-items:center;">'
            f'    <span class="event-time">⏱ {start_fmt} — {end_fmt}  '
            f'    ({duration:.1f}s)</span>'
            f'    <span class="event-score" style="color:{color_hex};">'
            f'    Peak: {ev["peak"]:.0f}%</span>'
            f'  </div>'
            f'  <div class="event-type" style="margin-top:4px;">🎯 {dominant}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

    # ── Summary metrics ──────────────────────────────────────────────
    st.markdown("---")
    mcol1, mcol2, mcol3, mcol4 = st.columns(4)
    peak_overall = max(threat_scores) if threat_scores else 0
    avg_overall = float(np.mean(threat_scores)) if threat_scores else 0
    time_above = sum(1 for s in threat_scores if s >= threshold) / max(len(threat_scores), 1) * 100

    mcol1.metric("Peak Threat", f"{peak_overall:.0f}%")
    mcol2.metric("Avg Threat", f"{avg_overall:.1f}%")
    mcol3.metric("Events", f"{len(events)}")
    mcol4.metric("Time Above Threshold", f"{time_above:.1f}%")


def _fmt_time(seconds: float) -> str:
    """Format seconds as ``MM:SS``."""
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}"
