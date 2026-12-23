"""
controls.py — Anomaly selection checkboxes and sensitivity slider.
"""

from __future__ import annotations

import streamlit as st

from config import AnomalyType, ANOMALY_LABELS, DEFAULT_SENSITIVITY


def render_controls() -> tuple[set[AnomalyType], int]:
    """Render sidebar controls and return ``(selected_anomalies, sensitivity)``.

    Returns:
        selected_anomalies: Set of :class:`AnomalyType` the user wants to scan.
        sensitivity:        Integer 0–100.
    """
    st.markdown("## ⚙️ Detection Settings")
    st.markdown("---")

    # ── Anomaly type selection ───────────────────────────────────────────
    st.markdown("### 🎯 Anomalies to Detect")

    # Icons for each anomaly type
    icons = {
        AnomalyType.FIGHTING:      "🥊",
        AnomalyType.LOITERING:     "🚶",
        AnomalyType.INTRUSION:     "⚡",
        AnomalyType.ABANDONED_OBJ: "🎒",
        AnomalyType.FALL:          "🩺",
    }

    selected: set[AnomalyType] = set()
    for atype in AnomalyType:
        icon = icons.get(atype, "•")
        checked = st.checkbox(
            f"{icon}  {atype.value}",
            value=True,
            key=f"chk_{atype.name}",
        )
        if checked:
            selected.add(atype)

    if not selected:
        st.warning("⚠️ Select at least one anomaly type.")

    st.markdown("---")

    # ── Sensitivity slider ───────────────────────────────────────────────
    st.markdown("### 🔧 Sensitivity")
    sensitivity = st.slider(
        "Detection threshold",
        min_value=0,
        max_value=100,
        value=DEFAULT_SENSITIVITY,
        step=5,
        key="sensitivity_slider",
        help="Higher = more sensitive (more alerts, more false positives). "
             "Lower = fewer alerts, higher confidence.",
    )

    # Visual feedback
    if sensitivity < 30:
        st.caption("🟢 Conservative — only high-confidence detections")
    elif sensitivity < 70:
        st.caption("🟡 Balanced — recommended for general use")
    else:
        st.caption("🔴 Aggressive — may produce false positives")

    st.markdown("---")

    # ── Emergency Siren (>75%) ───────────────────────────────────────────
    st.markdown("### 🚨 Emergency Siren")
    st.caption("Automatically plays a wailing alarm through your speakers when threat > 75%.")
    if st.button("🔊 Test Siren Sound", key="test_siren_btn", use_container_width=True):
        from utils.audio_utils import get_siren_wav_bytes
        st.audio(get_siren_wav_bytes(), format="audio/wav", autoplay=True)
        st.success("🔊 Siren playing! Audio output confirmed.")

    st.markdown("---")

    # ── Info box ─────────────────────────────────────────────────────────
    with st.expander("ℹ️ How detection works", expanded=False):
        st.markdown(
            "The system uses **computer-vision heuristics** based on:\n\n"
            "- **Frame differencing** for motion detection\n"
            "- **Dense optical flow** for velocity analysis\n"
            "- **Background subtraction** for scene modelling\n"
            "- **Contour analysis** for object tracking\n\n"
            "Each anomaly type has a specialised scoring algorithm. "
            "The sensitivity slider adjusts internal thresholds — "
            "higher values lower the bar for triggering alerts."
        )

    return selected, sensitivity
