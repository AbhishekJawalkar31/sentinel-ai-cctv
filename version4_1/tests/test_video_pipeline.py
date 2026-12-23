import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import AnomalyType
from app import _run_analysis, _log_detected_anomalies
from utils.backend_client import fetch_recent_incidents_sync

print("Running pipeline test on sample_cctv_test.mp4...")
results = _run_analysis("sample_cctv_test.mp4", {AnomalyType.FIGHTING, AnomalyType.INTRUSION}, 80, skip_frames=2)
max_threat = max(results["threat_scores"]) if results["threat_scores"] else 0.0
print(f"Max threat score detected: {max_threat:.1f}%")

logged = _log_detected_anomalies(
    video_path="sample_cctv_test.mp4",
    output_video_path=results["output_video_path"],
    timestamps=results["timestamps"],
    threat_scores=results["threat_scores"],
    per_anomaly_scores=results["per_anomaly_scores"],
    threshold=50.0,
    camera_id="CAM_TEST_CCTV_01",
)
print(f"Logged {len(logged)} threats to database!")
for item in logged:
    print(f" -> DB Incident ID #{item['id']}: {item['threat_type']} (Confidence: {item['confidence_score']:.2f})")

recent = fetch_recent_incidents_sync(limit=5)
print(f"Database recent records count: {len(recent)}")
print("Test completed successfully!")
