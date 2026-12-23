"""
visualization.py — Drawing overlays, bounding boxes, and HUD elements.

All drawing operates on BGR images (OpenCV native format).
Conversion to RGB is done only when handing frames to Streamlit.
"""

from __future__ import annotations

import cv2
import numpy as np

from config import (
    AnomalyType,
    THREAT_NORMAL_MAX,
    THREAT_WARNING_MAX,
    COLOR_GREEN_BGR,
    COLOR_YELLOW_BGR,
    COLOR_RED_BGR,
    COLOR_GREEN_HEX,
    COLOR_YELLOW_HEX,
    COLOR_RED_HEX,
)


# ═══════════════════════════════════════════════════════════════════════════════
# Colour helpers
# ═══════════════════════════════════════════════════════════════════════════════

def threat_color_bgr(score_pct: float) -> tuple[int, int, int]:
    """Return the BGR colour for a given threat percentage (0–100)."""
    if score_pct <= THREAT_NORMAL_MAX:
        return COLOR_GREEN_BGR
    elif score_pct <= THREAT_WARNING_MAX:
        return COLOR_YELLOW_BGR
    return COLOR_RED_BGR


def threat_color_hex(score_pct: float) -> str:
    """Return the hex colour string for a given threat percentage (0–100)."""
    if score_pct <= THREAT_NORMAL_MAX:
        return COLOR_GREEN_HEX
    elif score_pct <= THREAT_WARNING_MAX:
        return COLOR_YELLOW_HEX
    return COLOR_RED_HEX


def threat_label(score_pct: float) -> str:
    """Human-readable threat level label."""
    if score_pct <= THREAT_NORMAL_MAX:
        return "NORMAL"
    elif score_pct <= THREAT_WARNING_MAX:
        return "WARNING"
    return "HIGH ALERT"


def threat_css_class(score_pct: float) -> str:
    """CSS class name for the threat badge."""
    if score_pct <= THREAT_NORMAL_MAX:
        return "green"
    elif score_pct <= THREAT_WARNING_MAX:
        return "yellow"
    return "red"


# ═══════════════════════════════════════════════════════════════════════════════
# Frame overlay drawing
# ═══════════════════════════════════════════════════════════════════════════════

def draw_overlay(
    frame: np.ndarray,
    bboxes: list[tuple[int, int, int, int]],
    threat_pct: float,
    scores: dict[AnomalyType, float] | None = None,
    timestamp: float = 0.0,
) -> np.ndarray:
    """Draw the full detection overlay on *frame* (BGR, mutated in-place).

    Includes:
    - Bounding boxes around detected regions
    - Coloured border indicating threat level
    - Top HUD bar with threat score and timestamp
    - Per-anomaly score readout (bottom-left)

    Returns the annotated frame.
    """
    out = frame.copy()
    h, w = out.shape[:2]
    color = threat_color_bgr(threat_pct)

    # ── Bounding boxes ───────────────────────────────────────────────────
    for (bx, by, bw, bh) in bboxes:
        cv2.rectangle(out, (bx, by), (bx + bw, by + bh), color, 2)
        # Small filled corner indicator
        cv2.rectangle(out, (bx, by), (bx + 12, by + 12), color, -1)

    # ── Threat border (glowing edge) ─────────────────────────────────────
    border_thickness = 3 if threat_pct < 75 else 5
    cv2.rectangle(out, (0, 0), (w - 1, h - 1), color, border_thickness)

    # ── Top HUD bar ──────────────────────────────────────────────────────
    bar_h = 44
    overlay = out.copy()
    cv2.rectangle(overlay, (0, 0), (w, bar_h), (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.65, out, 0.35, 0, out)

    # Threat score text
    label = f"THREAT: {threat_pct:.0f}%  [{threat_label(threat_pct)}]"
    cv2.putText(
        out, label, (12, 30),
        cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2, cv2.LINE_AA,
    )

    # Timestamp
    ts_text = f"T: {timestamp:.1f}s"
    ts_size = cv2.getTextSize(ts_text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)[0]
    cv2.putText(
        out, ts_text, (w - ts_size[0] - 12, 30),
        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 1, cv2.LINE_AA,
    )

    # ── Per-anomaly score readout (bottom-left) ──────────────────────────
    if scores:
        y_offset = h - 16
        for atype, sc in reversed(list(scores.items())):
            sc_pct = sc * 100
            sc_color = threat_color_bgr(sc_pct)
            short_name = _short_name(atype)
            text = f"{short_name}: {sc_pct:.0f}%"
            cv2.putText(
                out, text, (10, y_offset),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, sc_color, 1, cv2.LINE_AA,
            )
            y_offset -= 22

    # ── Small "REC" indicator (top-right) ────────────────────────────────
    cv2.circle(out, (w - 22, 22), 6, (0, 0, 255), -1)
    cv2.putText(
        out, "REC", (w - 60, 28),
        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 255), 1, cv2.LINE_AA,
    )

    return out


def _short_name(atype: AnomalyType) -> str:
    """Abbreviated name for HUD display."""
    mapping = {
        AnomalyType.FIGHTING:      "FIGHT",
        AnomalyType.LOITERING:     "LOITER",
        AnomalyType.INTRUSION:     "INTRUS",
        AnomalyType.ABANDONED_OBJ: "OBJECT",
        AnomalyType.FALL:          "FALL",
    }
    return mapping.get(atype, atype.name[:6])


# ═══════════════════════════════════════════════════════════════════════════════
# Streamlit-specific helpers
# ═══════════════════════════════════════════════════════════════════════════════

def bgr_to_rgb(frame: np.ndarray) -> np.ndarray:
    """Convert BGR (OpenCV) to RGB (Streamlit / PIL)."""
    return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)


def render_threat_badge_html(threat_pct: float) -> str:
    """Return an HTML snippet for the colour-coded threat badge."""
    css_class = threat_css_class(threat_pct)
    label = threat_label(threat_pct)
    return (
        f'<div class="threat-badge {css_class}">'
        f'<span class="status-dot {css_class}"></span>'
        f'{threat_pct:.0f}% — {label}'
        f'</div>'
    )
