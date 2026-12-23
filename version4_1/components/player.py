"""
player.py — Processed-frame display with live threat score badge and emergency siren.
"""

from __future__ import annotations

import streamlit as st
import numpy as np

from config import THREAT_WARNING_MAX
from utils.visualization import bgr_to_rgb, render_threat_badge_html
from utils.audio_utils import get_siren_wav_bytes


def create_player_placeholders() -> dict:
    """Create and return Streamlit placeholder containers for live display.

    Call this once before the processing loop.  The returned dict contains
    handles that are updated frame-by-frame during analysis.
    """
    # Emergency Siren Alert Banner & Audio Player
    siren_banner_ph = st.empty()
    siren_audio_ph = st.empty()

    # Threat badge
    badge_ph = st.empty()

    # Frame display
    frame_ph = st.empty()

    # Progress
    progress_ph = st.empty()
    status_ph = st.empty()

    return {
        "siren_banner": siren_banner_ph,
        "siren_audio": siren_audio_ph,
        "badge": badge_ph,
        "frame": frame_ph,
        "progress": progress_ph,
        "status": status_ph,
    }


def update_player(
    placeholders: dict,
    frame_bgr: np.ndarray,
    threat_pct: float,
    progress: float,
    frame_idx: int,
    total_frames: int,
    play_siren: bool = False,
    **kwargs,
) -> None:
    """Update the live player with the current processed frame.

    Args:
        placeholders:  Dict returned by :func:`create_player_placeholders`.
        frame_bgr:     Annotated frame in BGR format.
        threat_pct:    Current threat score (0–100).
        progress:      Processing progress (0.0–1.0).
        frame_idx:     Current frame index.
        total_frames:  Total frame count.
        play_siren:    Whether to trigger the emergency siren audio this cycle.
    """
    # ── Emergency Siren (Red frames: threat > THREAT_WARNING_MAX) ─────────
    if threat_pct > THREAT_WARNING_MAX:
        placeholders["siren_banner"].markdown(
            f"""
            <div style="
                background: linear-gradient(135deg, #b91c1c 0%, #ef4444 50%, #b91c1c 100%);
                color: #ffffff;
                padding: 12px 20px;
                border-radius: 10px;
                font-weight: 800;
                font-size: 1.15rem;
                letter-spacing: 0.08em;
                text-align: center;
                box-shadow: 0 0 30px rgba(239, 68, 68, 0.95);
                border: 2px solid #fecaca;
                margin-bottom: 12px;
            ">
                🚨 CRITICAL THREAT DETECTED: {threat_pct:.0f}% — EMERGENCY SIREN ACTIVE 🚨
            </div>
            """,
            unsafe_allow_html=True,
        )
        if play_siren:
            try:
                placeholders["siren_audio"].audio(
                    get_siren_wav_bytes(),
                    format="audio/wav",
                    autoplay=True,
                    loop=True,
                )
            except Exception:
                pass
    else:
        placeholders["siren_banner"].empty()
        placeholders["siren_audio"].empty()

    # Threat badge
    placeholders["badge"].markdown(
        render_threat_badge_html(threat_pct),
        unsafe_allow_html=True,
    )

    # Frame (convert BGR → RGB for Streamlit)
    placeholders["frame"].image(
        bgr_to_rgb(frame_bgr),
        use_container_width=True,
    )

    # Progress bar
    placeholders["progress"].progress(
        min(progress, 1.0),
        text=f"Analysing frame {frame_idx + 1:,} / {total_frames:,}",
    )


def finalise_player(placeholders: dict) -> None:
    """Clean up after processing is complete."""
    placeholders["siren_banner"].empty()
    placeholders["siren_audio"].empty()
    placeholders["progress"].empty()
    placeholders["status"].success("✅ Analysis complete!")

