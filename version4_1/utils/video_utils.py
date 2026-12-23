"""
video_utils.py — Video I/O and frame-manipulation helpers.

Handles file saving, video metadata extraction, frame resizing,
and output video writing with codec fallback.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from config import PROCESSING_WIDTH


@dataclass
class VideoInfo:
    """Metadata about a loaded video file.

    Attributes:
        path:        Absolute path to the temporary video file.
        fps:         Frames per second.
        frame_count: Total number of frames.
        width:       Original pixel width.
        height:      Original pixel height.
        duration:    Duration in seconds.
    """
    path: str
    fps: float
    frame_count: int
    width: int
    height: int
    duration: float


def save_uploaded_file(uploaded_file) -> str:
    """Write a Streamlit UploadedFile to a temporary file and return its path."""
    suffix = Path(uploaded_file.name).suffix
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.write(uploaded_file.read())
    tmp.close()
    return tmp.name


def get_video_info(path: str) -> VideoInfo:
    """Open *path* with OpenCV and extract metadata."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise IOError(f"Cannot open video: {path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    duration = frame_count / fps if fps > 0 else 0.0

    cap.release()
    return VideoInfo(
        path=path,
        fps=fps,
        frame_count=frame_count,
        width=width,
        height=height,
        duration=duration,
    )


def load_video(path: str) -> cv2.VideoCapture:
    """Return an opened ``cv2.VideoCapture`` for *path*."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise IOError(f"Cannot open video: {path}")
    return cap


def resize_frame(frame: np.ndarray, target_width: int = PROCESSING_WIDTH) -> np.ndarray:
    """Resize *frame* so that its width equals *target_width* (aspect preserved)."""
    h, w = frame.shape[:2]
    if w == target_width:
        return frame
    scale = target_width / w
    new_h = int(h * scale)
    return cv2.resize(frame, (target_width, new_h), interpolation=cv2.INTER_AREA)


def create_video_writer(
    output_path: str, fps: float, width: int, height: int
) -> cv2.VideoWriter:
    """Create a ``cv2.VideoWriter`` with codec fallback.

    Tries H264 first, then mp4v, then XVID (AVI).
    """
    codecs = [
        ("avc1", ".mp4"),
        ("mp4v", ".mp4"),
        ("XVID", ".avi"),
    ]
    for codec, ext in codecs:
        fourcc = cv2.VideoWriter_fourcc(*codec)
        # Adjust extension if needed
        actual_path = str(Path(output_path).with_suffix(ext))
        writer = cv2.VideoWriter(actual_path, fourcc, fps, (width, height))
        if writer.isOpened():
            return writer
        writer.release()

    raise RuntimeError("No suitable video codec found. Install ffmpeg or update OpenCV.")


def read_frame_at(path: str, frame_idx: int) -> np.ndarray | None:
    """Read a single frame at *frame_idx* from the video at *path*."""
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
    ret, frame = cap.read()
    cap.release()
    return frame if ret else None


def extract_incident_clip(
    source_video_path: str,
    peak_timestamp_sec: float,
    clip_duration_sec: float = 10.0,
    fallback_video_path: str | None = None,
    output_suffix: str = "_incident_clip",
) -> str:
    """Extract a short clip centred on *peak_timestamp_sec* from *source_video_path*.

    Guarantees that the clip spans up to *clip_duration_sec* (default 10s) without being
    shortened when the peak occurs near the beginning or end of the video.

    Args:
        source_video_path:   Path to the video to cut from (processed or original).
        peak_timestamp_sec:  Time (seconds) of the peak threat moment.
        clip_duration_sec:   Total duration of the extracted clip (default 10s).
        fallback_video_path: Optional fallback video if source has missing frames.
        output_suffix:       Suffix appended to the temp file name.

    Returns:
        Path to the extracted .mp4 clip file.
    """
    video_to_use = source_video_path
    cap = cv2.VideoCapture(video_to_use)
    if not cap.isOpened() or int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) <= 0:
        if fallback_video_path and os.path.exists(fallback_video_path):
            video_to_use = fallback_video_path
            cap = cv2.VideoCapture(video_to_use)
            if not cap.isOpened():
                return source_video_path
        else:
            return source_video_path

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    total_duration = total_frames / fps if total_frames > 0 else 0.0

    # If the video is shorter than or equal to requested clip duration, return it
    if total_duration <= clip_duration_sec or total_frames <= 0:
        cap.release()
        return video_to_use

    half = clip_duration_sec / 2.0
    start_sec = peak_timestamp_sec - half
    end_sec = peak_timestamp_sec + half

    # Slide window so it always spans clip_duration_sec within [0, total_duration]
    if start_sec < 0.0:
        start_sec = 0.0
        end_sec = min(total_duration, clip_duration_sec)
    elif end_sec > total_duration:
        end_sec = total_duration
        start_sec = max(0.0, total_duration - clip_duration_sec)

    start_frame = int(start_sec * fps)
    end_frame = int(end_sec * fps)

    # Ensure exact full duration in frames if available
    needed_frames = int(clip_duration_sec * fps)
    if (end_frame - start_frame) < needed_frames:
        end_frame = min(total_frames, start_frame + needed_frames)
        if (end_frame - start_frame) < needed_frames:
            start_frame = max(0, end_frame - needed_frames)

    # Get dimensions from first frame
    cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
    ret, sample = cap.read()
    if not ret:
        cap.release()
        # Fallback to original video if processed video failed to seek
        if fallback_video_path and video_to_use != fallback_video_path:
            return extract_incident_clip(
                source_video_path=fallback_video_path,
                peak_timestamp_sec=peak_timestamp_sec,
                clip_duration_sec=clip_duration_sec,
            )
        return video_to_use

    h, w = sample.shape[:2]
    tmp = tempfile.NamedTemporaryFile(
        delete=False, suffix=".mp4", prefix=f"sentinel{output_suffix}_"
    )
    tmp.close()
    out_path = tmp.name

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(out_path, fourcc, fps, (w, h))
    writer.write(sample)  # write the already-read sample frame

    for _ in range(start_frame + 1, end_frame):
        ret, frame = cap.read()
        if not ret:
            break
        writer.write(frame)

    cap.release()
    writer.release()
    return out_path

