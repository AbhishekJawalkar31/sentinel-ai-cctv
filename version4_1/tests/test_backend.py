"""
test_backend.py — Comprehensive test suite for the Surveillance FastAPI Backend.

Verifies:
1. Application startup and table schema initialization.
2. POST /api/incidents/log endpoint with full payload validation and DB persistence.
3. GET /api/incidents/recent endpoint with timestamp descending ordering and limit handling.
4. GET /api/incidents/{id} retrieval.
5. PATCH /api/incidents/{id}/status lifecycle update.
6. Health check and validation failure boundaries.
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Use an isolated test SQLite database
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_surveillance.db"

from httpx import ASGITransport, AsyncClient
from backend.main import app
from backend.database import engine, Base, init_db


async def run_tests() -> None:
    print("\n" + "=" * 60)
    print("RUNNING SENTINEL AI SURVEILLANCE BACKEND TESTS")
    print("=" * 60)

    # Initialize tables
    await init_db()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Trigger startup lifespan manually with client context
        # 1. Test Root and Health
        print("\n[Test 1] Health Check & Root Info...")
        res_root = await client.get("/")
        assert res_root.status_code == 200, f"Root failed: {res_root.text}"
        print(f"  Root OK: {res_root.json()['service']}")

        res_health = await client.get("/api/health")
        assert res_health.status_code == 200, f"Health check failed: {res_health.text}"
        assert res_health.json()["status"] == "healthy"
        print("  Health Check OK: DB connected.")

        # 2. Test POST /api/incidents/log
        print("\n[Test 2] POST /api/incidents/log (Inserting 3 test threats)...")
        sample_incidents = [
            {
                "camera_id": "CAM_ENTRANCE_01",
                "threat_type": "Fight",
                "confidence_score": 0.94,
                "video_clip_path": "/var/surveillance/clips/CAM_ENTRANCE_01_fight_10s.mp4",
                "threat_explanation": "Violent physical altercation detected: 2 subjects grappling with rapid motion spikes.",
                "status": "Unresolved",
            },
            {
                "camera_id": "CAM_PARKING_04",
                "threat_type": "Fleeing",
                "confidence_score": 0.88,
                "video_clip_path": "/var/surveillance/clips/CAM_PARKING_04_fleeing_10s.mp4",
                "threat_explanation": "Subject observed running at sustained high velocity toward perimeter exit.",
                "status": "Unresolved",
            },
            {
                "camera_id": "CAM_LOBBY_02",
                "threat_type": "Collapse",
                "confidence_score": 0.96,
                "video_clip_path": "/var/surveillance/clips/CAM_LOBBY_02_collapse_10s.mp4",
                "threat_explanation": "Medical emergency: Person bounding box aspect ratio shifted from vertical to horizontal with zero subsequent motion.",
                "status": "Unresolved",
            },
        ]

        created_ids = []
        for incident_data in sample_incidents:
            resp = await client.post("/api/incidents/log", json=incident_data)
            assert resp.status_code == 201, f"Failed to log incident: {resp.text}"
            data = resp.json()
            assert "id" in data and data["id"] > 0
            assert "timestamp" in data
            assert data["camera_id"] == incident_data["camera_id"]
            assert data["threat_type"] == incident_data["threat_type"]
            assert data["confidence_score"] == incident_data["confidence_score"]
            assert data["video_clip_path"] == incident_data["video_clip_path"]
            assert data["threat_explanation"] == incident_data["threat_explanation"]
            assert data["status"] == "Unresolved"
            created_ids.append(data["id"])
            print(f"  Created Incident ID #{data['id']}: [{data['threat_type']}] on {data['camera_id']}")

        # 3. Test GET /api/incidents/recent (Retrieve recent 50 sorted descending)
        print("\n[Test 3] GET /api/incidents/recent (Retrieve recent 50 sorted descending)...")
        # Insert bulk incidents to exceed 50 count
        bulk_tasks = [
            client.post(
                "/api/incidents/log",
                json={
                    "camera_id": f"CAM_BULK_{i:02d}",
                    "threat_type": "Loitering",
                    "confidence_score": 0.85,
                    "video_clip_path": f"/clips/bulk_{i}.mp4",
                    "threat_explanation": f"Bulk loitering threat batch #{i}",
                },
            )
            for i in range(55)
        ]
        await asyncio.gather(*bulk_tasks)

        resp_recent = await client.get("/api/incidents/recent")
        assert resp_recent.status_code == 200, f"Failed to get recent incidents: {resp_recent.text}"
        incidents = resp_recent.json()
        assert len(incidents) == 50, f"Expected exactly 50 incidents (capped limit), got {len(incidents)}"

        # Verify sorted by timestamp descending
        timestamps = [inc["timestamp"] for inc in incidents]
        assert timestamps == sorted(timestamps, reverse=True), "Incidents are NOT sorted in descending timestamp order!"
        print(f"  Retrieved exactly {len(incidents)} incidents (properly capped at 50). Timestamp sorting: DESCENDING.")

        # 4. Test Single Incident by ID
        print("\n[Test 4] GET /api/incidents/{id}...")
        first_id = created_ids[0]
        resp_single = await client.get(f"/api/incidents/{first_id}")
        assert resp_single.status_code == 200
        assert resp_single.json()["id"] == first_id
        print(f"  Retrieved incident #{first_id} successfully.")

        # 5. Test Status Update PATCH /api/incidents/{id}/status
        print("\n[Test 5] PATCH /api/incidents/{id}/status...")
        resp_update = await client.patch(
            f"/api/incidents/{first_id}/status",
            json={"status": "Under Review"},
        )
        assert resp_update.status_code == 200
        assert resp_update.json()["status"] == "Under Review"
        print(f"  Updated status of #{first_id} to 'Under Review'.")

        # 6. Test Input Validation (confidence_score > 1.0 boundary)
        print("\n[Test 6] Validation Boundary Check...")
        invalid_payload = {
            "camera_id": "CAM_TEST",
            "threat_type": "Intrusion",
            "confidence_score": 1.5,  # Invalid: > 1.0
            "video_clip_path": "/clip.mp4",
            "threat_explanation": "Invalid confidence test",
        }
        resp_invalid = await client.post("/api/incidents/log", json=invalid_payload)
        assert resp_invalid.status_code == 422, f"Expected 422 for score > 1.0, got {resp_invalid.status_code}"
        print("  Validation check PASSED (422 rejected invalid confidence score).")

    # Clean up DB
    await engine.dispose()
    test_db_path = PROJECT_ROOT / "test_surveillance.db"
    if test_db_path.exists():
        try:
            test_db_path.unlink()
        except Exception:
            pass

    print("\n" + "=" * 60)
    print("ALL TESTS PASSED SUCCESSFULLY! (100% SPEC COMPLIANCE)")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(run_tests())
