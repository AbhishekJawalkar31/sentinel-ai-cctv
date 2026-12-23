"""
create_test_video.py — Helper to generate a sample 5-second surveillance video.

Creates a synthetic CCTV video with motion and sudden activity to test anomaly detection
and automatic database incident logging in SENTINEL AI.
"""

from pathlib import Path
import cv2
import numpy as np

def generate_sample_surveillance_video(output_path: str = "sample_cctv_test.mp4") -> str:
    fps = 30
    duration_sec = 4
    total_frames = fps * duration_sec
    width, height = 640, 480

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    print(f"Generating synthetic CCTV footage: {output_path}...")
    for f in range(total_frames):
        # Dark CCTV background with noise
        frame = np.ones((height, width, 3), dtype=np.uint8) * 40
        noise = np.random.randint(0, 15, (height, width, 3), dtype=np.uint8)
        frame = cv2.add(frame, noise)

        # Draw CCTV timestamp text
        cv2.putText(
            frame,
            f"CAM-01 [LIVE] FRAME {f:04d}",
            (20, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (0, 255, 0),
            1,
        )

        # Simulate normal movement initially, then sudden erratic motion / conflict in frames 30-90
        if f > 25:
            # Box 1 (Subject A)
            x1 = int(200 + 100 * np.sin(f * 0.2))
            y1 = int(240 + 50 * np.cos(f * 0.3))
            cv2.rectangle(frame, (x1, y1), (x1 + 60, y1 + 100), (220, 220, 220), -1)

            # Box 2 (Subject B) - rapid interaction / overlap
            x2 = int(250 - 80 * np.sin(f * 0.25))
            y2 = int(240 - 40 * np.cos(f * 0.35))
            cv2.rectangle(frame, (x2, y2), (x2 + 50, y2 + 90), (180, 180, 240), -1)

        writer.write(frame)

    writer.release()
    abs_path = str(Path(output_path).resolve())
    print(f"Saved synthetic video to: {abs_path}")
    return abs_path

if __name__ == "__main__":
    generate_sample_surveillance_video()
