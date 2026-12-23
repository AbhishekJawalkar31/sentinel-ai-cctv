"""
upload.py — Video upload section with preview player.
"""

from __future__ import annotations

import streamlit as st

from config import SUPPORTED_FORMATS
from utils.video_utils import save_uploaded_file, get_video_info


def render_upload() -> tuple[str | None, object | None]:
    """Render the video upload area and return ``(video_path, video_info)``.

    Returns ``(None, None)`` if no file has been uploaded yet.
    """
    st.markdown("### 📹 Upload CCTV Footage")
    st.caption(
        f"Supported formats: {', '.join(f'.{f}' for f in SUPPORTED_FORMATS)}  ·  "
        "Max 200 MB"
    )

    uploaded = st.file_uploader(
        "Drag & drop or browse",
        type=SUPPORTED_FORMATS,
        key="video_uploader",
        label_visibility="collapsed",
    )

    if uploaded is None:
        # Show a placeholder prompt
        st.markdown(
            '<div style="text-align:center; padding:60px 20px; '
            'color:#5a5a7a; font-size:1.1rem;">'
            '⬆️ Upload a video to begin analysis'
            '</div>',
            unsafe_allow_html=True,
        )
        return None, None

    # Save to temp file (only once per upload)
    cache_key = f"_vid_path_{uploaded.file_id}"
    if cache_key not in st.session_state:
        path = save_uploaded_file(uploaded)
        st.session_state[cache_key] = path
    video_path = st.session_state[cache_key]

    # Extract metadata
    info = get_video_info(video_path)

    # Preview player
    st.video(uploaded)

    # Metadata badges
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Duration", f"{info.duration:.1f} s")
    col2.metric("FPS", f"{info.fps:.0f}")
    col3.metric("Resolution", f"{info.width}×{info.height}")
    col4.metric("Frames", f"{info.frame_count:,}")

    return video_path, info
