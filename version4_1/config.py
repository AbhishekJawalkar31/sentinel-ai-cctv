"""
config.py — Central configuration for SENTINEL AI.

All tuneable constants, thresholds, color definitions, and processing
parameters live here so they can be adjusted in one place.
"""

from enum import Enum


# ═══════════════════════════════════════════════════════════════════════════════
# Anomaly Types
# ═══════════════════════════════════════════════════════════════════════════════
class AnomalyType(Enum):
    """Enumeration of detectable anomaly categories."""
    FIGHTING       = "Fighting / Physical Violence"
    LOITERING      = "Loitering / Unauthorized Presence"
    INTRUSION      = "Sudden Intrusion / Fast Movement"
    ABANDONED_OBJ  = "Abandoned Object / Bag"
    FALL           = "Fall"


# Human-friendly labels → enum mapping (used by UI checkboxes)
ANOMALY_LABELS: dict[str, AnomalyType] = {at.value: at for at in AnomalyType}


# ═══════════════════════════════════════════════════════════════════════════════
# Threat-Level Colour Bands
# ═══════════════════════════════════════════════════════════════════════════════
THREAT_NORMAL_MAX  = 49   # 0–49 %  → Green  (Normal)
THREAT_WARNING_MAX = 74   # 50–74 % → Yellow (Warning)
#                           75–100 % → Red    (High Alert)

# BGR tuples (OpenCV native order)
COLOR_GREEN_BGR  = (83, 200, 0)
COLOR_YELLOW_BGR = (0, 215, 255)
COLOR_RED_BGR    = (0, 69, 255)

# RGB tuples (Pillow / Matplotlib)
COLOR_GREEN_RGB  = (0, 200, 83)
COLOR_YELLOW_RGB = (255, 215, 0)
COLOR_RED_RGB    = (255, 69, 0)

# Hex strings (CSS / Plotly)
COLOR_GREEN_HEX  = "#00C853"
COLOR_YELLOW_HEX = "#FFD700"
COLOR_RED_HEX    = "#FF4500"


# ═══════════════════════════════════════════════════════════════════════════════
# Video Processing Parameters
# ═══════════════════════════════════════════════════════════════════════════════
PROCESSING_WIDTH = 640  # Resize longer edge to this for speed

OPTICAL_FLOW_PARAMS: dict = dict(
    pyr_scale=0.5,
    levels=3,
    winsize=15,
    iterations=3,
    poly_n=5,
    poly_sigma=1.2,
    flags=0,
)

MOG2_HISTORY        = 300
MOG2_VAR_THRESHOLD  = 16
MOG2_DETECT_SHADOWS = True


# ═══════════════════════════════════════════════════════════════════════════════
# Anomaly Scorer Parameters
# ═══════════════════════════════════════════════════════════════════════════════
MIN_CONTOUR_AREA         = 500    # px² — ignore tiny blobs
LOITERING_WINDOW_FRAMES  = 90    # ~3 s at 30 fps
ABANDONED_PERSIST_FRAMES = 120   # ~4 s at 30 fps
FALL_ASPECT_THRESHOLD    = 0.55  # height/width ratio change trigger
MOTION_SPIKE_RATIO       = 3.0   # spike = N × rolling average
INTRUSION_MIN_MAG        = 1.5   # minimum frame-diff magnitude to consider intrusion
INTRUSION_MIN_FLOW       = 0.35  # minimum optical flow speed to consider intrusion
INTRUSION_MIN_DURATION_SEC = 0.35 # minimum intrusion duration to suppress 1-frame flickers
FIGHTING_PROXIMITY_PX    = 180   # max distance between fighting blobs
FIGHTING_MIN_ACTIVITY    = 22.0  # minimum combined ROI activity for two-blob altercation
FIGHTING_MERGED_MIN_AREA = 5500  # minimum contour area for merged fighting fallback
FIGHTING_MERGED_MIN_ACTIVITY = 30.0 # minimum ROI activity for merged fighting fallback
FIGHTING_MIN_DURATION_SEC = 1.0  # minimum fighting duration to report as anomaly
FALL_MIN_DURATION_SEC     = 0.25 # minimum fall duration to report as anomaly

MIN_ANOMALY_DURATION_SEC: dict[AnomalyType, float] = {
    AnomalyType.FIGHTING:  FIGHTING_MIN_DURATION_SEC,
    AnomalyType.INTRUSION: INTRUSION_MIN_DURATION_SEC,
    AnomalyType.FALL:      FALL_MIN_DURATION_SEC,
}


# ═══════════════════════════════════════════════════════════════════════════════
# Adaptive Calibration Parameters (Human-in-the-Loop)
# ═══════════════════════════════════════════════════════════════════════════════
GLOBAL_DEFAULT_THRESHOLD    = 50.0  # Default threat % threshold for uncalibrated cameras
CALIBRATION_MIN_SAMPLES     = 5     # Min decisive feedback samples (True/False) before adjusting
CALIBRATION_MIN_THRESHOLD   = 40.0  # Lower bound for calibrated threshold (%)
CALIBRATION_MAX_THRESHOLD   = 85.0  # Upper bound for calibrated threshold (%)
CALIBRATION_MAX_STEP_UP     = 5.0   # Max single-update threshold increase (%)
CALIBRATION_MAX_STEP_DOWN   = 3.0   # Max single-update threshold decrease (%)


# ═══════════════════════════════════════════════════════════════════════════════
# UI Constants
# ═══════════════════════════════════════════════════════════════════════════════
DEFAULT_SENSITIVITY = 50
APP_TITLE           = "🛡️ SENTINEL AI"
APP_SUBTITLE        = "CCTV Anomaly Detection System"
SUPPORTED_FORMATS   = ["mp4", "avi", "mov"]
