"""
live.py — Real-time monitoring from a webcam, phone camera or CCTV (RTSP) stream.

The camera is opened by the computer that runs Streamlit, not by the browser.
"""

from __future__ import annotations

import asyncio
import base64
import os
import tempfile
import threading
import time
from collections import deque

import cv2
import streamlit as st

from config import AnomalyType, GLOBAL_DEFAULT_THRESHOLD, THREAT_WARNING_MAX
from processors.anomaly_scorer import AnomalyScorer
from processors.motion_detector import MotionDetector
from services.whatsapp_service import dispatch_telegram_alert
from utils.audio_utils import get_siren_wav_bytes, start_local_siren, stop_local_siren
from utils.backend_client import fetch_calibrations_sync, log_incident_sync
from utils.video_utils import resize_frame
from utils.visualization import bgr_to_rgb, draw_overlay

TARGET_FPS = 15        # matches the default "every 2nd frame" of a 30 fps upload
WARMUP_SEC = 3.0       # background model needs time to learn the empty scene
PRE_EVENT_SEC = 5.0
POST_EVENT_SEC = 5.0
COOLDOWN_SEC = 60.0    # minimum gap between two alerts
HOLD_SEC = 0.3         # threat must stay above threshold this long


class CameraStream:
    """Read frames in a background thread and keep only the newest one."""

    def __init__(self, source: int | str) -> None:
        self.cap = cv2.VideoCapture(source)
        self.opened = self.cap.isOpened()
        # A video file (for testing) must be paced, or it is read all at once
        is_file = isinstance(source, str) and os.path.isfile(source)
        self._delay = 1.0 / (self.cap.get(cv2.CAP_PROP_FPS) or 30.0) if is_file else 0.0
        self._frame = None
        self._count = 0
        self._running = self.opened
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._read, daemon=True)
        if self.opened:
            self._thread.start()

    def _read(self) -> None:
        while self._running:
            ok, frame = self.cap.read()
            if not ok:
                break
            with self._lock:
                self._frame = frame
                self._count += 1
            time.sleep(self._delay)
        self._running = False
        self.cap.release()

    def latest(self):
        with self._lock:
            return self._count, self._frame

    @property
    def running(self) -> bool:
        return self._running

    def stop(self) -> None:
        self._running = False
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)


def _save_and_alert(frames, threat_type, peak, threshold, camera_id) -> None:
    """Write the evidence clip, log the incident and send the Telegram alert."""
    duration = frames[-1][0] - frames[0][0]
    fps = (len(frames) - 1) / duration if duration > 0 else TARGET_FPS
    fd, path = tempfile.mkstemp(prefix="sentinel_live_", suffix=".mp4")
    os.close(fd)
    h, w = frames[0][1].shape[:2]
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for _, frame in frames:
        writer.write(frame)
    writer.release()

    text = (f"Live alert: {threat_type} on {camera_id}. "
            f"Peak threat {peak:.1f}% [threshold {threshold:.1f}%].")
    confidence = round(min(peak / 100.0, 1.0), 2)
    log_incident_sync(
        camera_id=camera_id,
        threat_type=threat_type,
        confidence_score=confidence,
        video_clip_path=path,
        threat_explanation=text,
        raw_confidence_score=confidence,
        calibrated_threshold=threshold,
    )

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if token and chat_id:
        asyncio.run(dispatch_telegram_alert(token, chat_id, f"🚨 SENTINEL AI\n{text}", "", path))


def render_live_view(selected: set[AnomalyType], sensitivity: int) -> None:
    st.markdown("### 🔴 Live Monitoring")
    source_text = st.text_input(
        "Camera source",
        value="0",
        help="0 = laptop webcam, 1 = USB camera, or a stream URL such as "
             "http://PHONE-IP:8080/video or rtsp://user:password@CAMERA-IP:554/...",
    ).strip()
    camera_id = st.text_input("Camera name", value="CAM_LIVE_01").strip() or "CAM_LIVE_01"
    active = st.toggle("Start live monitoring", disabled=not selected)

    if not active:
        stop_local_siren()
        st.info("Switch on to start. Keep the camera still. Changing any setting restarts detection.")
        return

    source = int(source_text) if source_text.isdigit() else source_text
    stream = CameraStream(source)
    if not stream.opened:
        st.error("Could not open the camera. Check the source and close other apps using it.")
        return

    status_ph, frame_ph, audio_ph, events_ph = st.empty(), st.empty(), st.empty(), st.empty()
    thresholds = {c["anomaly_category"]: float(c["current_threshold"])
                  for c in fetch_calibrations_sync(camera_id=camera_id)}

    siren_html = ("<audio autoplay loop src='data:audio/wav;base64,"
                  + base64.b64encode(get_siren_wav_bytes()).decode() + "'></audio>")
    motion, scorer = MotionDetector(), AnomalyScorer(selected, sensitivity)
    history: deque = deque()   # (time, frame) for the last few seconds
    pending = None             # incident still collecting its "after" footage
    events: list[str] = []
    started = time.monotonic()
    above_since = None
    last_alert = -COOLDOWN_SEC
    last_count = 0
    siren_on = False

    try:
        while True:
            loop_start = time.monotonic()
            count, frame = stream.latest()
            if count == last_count:
                if not stream.running:
                    st.warning("Camera stream ended or disconnected.")
                    break
                time.sleep(0.01)
                continue
            last_count = count

            now = time.monotonic() - started
            small = resize_frame(frame)
            md = motion.analyse(small)
            scores = scorer.score_frame(md, timestamp=now)
            threat = scorer.aggregate(scores) * 100
            if now < WARMUP_SEC:
                threat = 0.0
            annotated = draw_overlay(small, bboxes=md.bboxes, threat_pct=threat,
                                     scores=scores, timestamp=now)

            history.append((now, annotated))
            while history and now - history[0][0] > PRE_EVENT_SEC:
                history.popleft()

            top = max(scores, key=scores.get)
            name = top.value.split("/")[0].strip()
            threshold = thresholds.get(name, GLOBAL_DEFAULT_THRESHOLD)
            above_since = (above_since if above_since is not None else now) if threat >= threshold else None

            if pending:
                pending["frames"].append((now, annotated))
                if threat > pending["peak"]:
                    pending.update(peak=threat, name=name, threshold=threshold)
                if now - pending["start"] >= POST_EVENT_SEC:
                    threading.Thread(target=_save_and_alert, args=(
                        pending["frames"], pending["name"], pending["peak"],
                        pending["threshold"], camera_id)).start()
                    pending = None
            elif (above_since is not None and now - last_alert >= COOLDOWN_SEC
                  and (now - above_since >= HOLD_SEC or threat >= 75.0)):
                pending = {"start": now, "frames": list(history), "peak": threat,
                           "name": name, "threshold": threshold}
                last_alert = now
                events.insert(0, f"{time.strftime('%H:%M:%S')} — {name} ({threat:.0f}%)")
                events_ph.markdown("**Alerts this session**\n\n" + "\n".join(f"- {e}" for e in events[:10]))

            red = threat > THREAT_WARNING_MAX
            if red != siren_on:
                siren_on = red
                if red and not start_local_siren():
                    # Plain HTML: st.audio raises a duplicate-ID error on the second siren
                    audio_ph.markdown(siren_html, unsafe_allow_html=True)
                elif not red:
                    stop_local_siren()
                    audio_ph.empty()

            label = "Learning the scene…" if now < WARMUP_SEC else f"Threat: {threat:.0f}%"
            (status_ph.error if red else status_ph.success)(label)
            frame_ph.image(bgr_to_rgb(annotated), use_container_width=True)

            time.sleep(max(0.0, 1.0 / TARGET_FPS - (time.monotonic() - loop_start)))
    finally:
        stream.stop()
        stop_local_siren()
        if pending:  # stopped mid-incident: still save what was captured
            threading.Thread(target=_save_and_alert, args=(
                pending["frames"], pending["name"], pending["peak"],
                pending["threshold"], camera_id)).start()
