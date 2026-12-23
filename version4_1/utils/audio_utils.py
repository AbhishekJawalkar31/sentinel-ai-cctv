"""
audio_utils.py — In-memory audio synthesis for emergency security sirens.
"""

from __future__ import annotations

import io
import math
import os
import struct
import sys
import tempfile
import wave


def generate_siren_wav(
    duration_sec: float = 1.2,
    sample_rate: int = 22050,
    base_freq: float = 900.0,
    mod_depth: float = 300.0,
    mod_rate: float = 2.5,
) -> bytes:
    """Synthesize a dual-tone wailing emergency siren as PCM WAV bytes in memory.

    Args:
        duration_sec: Total duration of the audio clip in seconds.
        sample_rate: Audio sampling frequency in Hz (default: 22050 Hz).
        base_freq: Center carrier frequency in Hz (default: 900 Hz).
        mod_depth: Frequency sweep depth (+/- Hz around base_freq).
        mod_rate: Modulation sweeps per second (wail speed).

    Returns:
        Standard RIFF/WAV file bytes suitable for st.audio(..., autoplay=True).
    """
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(1)       # Mono
        wav_file.setsampwidth(2)       # 16-bit
        wav_file.setframerate(sample_rate)

        total_samples = int(duration_sec * sample_rate)
        frames = bytearray()

        two_pi = 2.0 * math.pi
        for i in range(total_samples):
            t = i / sample_rate
            # Phase is the integral of 2*pi*(base_freq + mod_depth * sin(2*pi*mod_rate*t)) dt
            integral_mod = -(mod_depth / (two_pi * mod_rate)) * math.cos(two_pi * mod_rate * t)
            phase = two_pi * (base_freq * t + integral_mod)

            # Amplitude envelope: slight fade in and fade out to avoid clicks
            env = 1.0
            if i < sample_rate * 0.05:
                env = i / (sample_rate * 0.05)
            elif i > total_samples - sample_rate * 0.05:
                env = (total_samples - i) / (sample_rate * 0.05)

            sample_val = int(32767.0 * 0.70 * env * math.sin(phase))
            # Clamp to 16-bit range
            clamped = max(-32767, min(32767, sample_val))
            frames.extend(struct.pack("<h", clamped))

        wav_file.writeframes(frames)

    return buf.getvalue()


# Cache the generated siren bytes and temp WAV path for fast reuse
_SIREN_BYTES: bytes | None = None
_SIREN_WAV_PATH: str | None = None


def get_siren_wav_bytes() -> bytes:
    """Return pre-synthesized emergency siren audio bytes."""
    global _SIREN_BYTES
    if _SIREN_BYTES is None:
        _SIREN_BYTES = generate_siren_wav(duration_sec=1.2)
    return _SIREN_BYTES


def _get_siren_wav_path() -> str:
    """Return path to a cached WAV file containing the siren sound."""
    global _SIREN_WAV_PATH
    if _SIREN_WAV_PATH is None or not os.path.exists(_SIREN_WAV_PATH):
        fd, path = tempfile.mkstemp(prefix="sentinel_siren_", suffix=".wav")
        os.close(fd)
        with open(path, "wb") as f:
            f.write(get_siren_wav_bytes())
        _SIREN_WAV_PATH = path
    return _SIREN_WAV_PATH


def start_local_siren() -> bool:
    """Start looping the emergency siren asynchronously on Windows speakers.

    Returns True if native playback started, False otherwise.
    """
    if sys.platform != "win32":
        return False
    try:
        import winsound

        winsound.PlaySound(
            _get_siren_wav_path(),
            winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP,
        )
        return True
    except Exception:
        return False


def stop_local_siren() -> None:
    """Immediately stop any active local Windows siren playback."""
    if sys.platform != "win32":
        return
    try:
        import winsound

        winsound.PlaySound(None, winsound.SND_PURGE)
    except Exception:
        pass
