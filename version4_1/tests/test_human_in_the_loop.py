"""
test_human_in_the_loop.py — Comprehensive unit & integration tests for the
Human-in-the-Loop Learning System with Adaptive Anomaly Detection.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Configure isolated test database BEFORE importing backend modules
_TEST_DB_PATH = Path(tempfile.gettempdir()) / "sentinel_hil_test.db"
if _TEST_DB_PATH.exists():
    _TEST_DB_PATH.unlink()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TEST_DB_PATH.as_posix()}"

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from backend.database import Base, engine, init_db
from backend.main import app
from backend.migrations import run_migrations
from config import (
    CALIBRATION_MAX_STEP_UP,
    CALIBRATION_MAX_THRESHOLD,
    CALIBRATION_MIN_SAMPLES,
    CALIBRATION_MIN_THRESHOLD,
    GLOBAL_DEFAULT_THRESHOLD,
)
from services.calibration_service import compute_calibrated_threshold


class CalibrationUnitTests(unittest.TestCase):
    """Pure unit tests for adaptive threshold calibration logic."""

    def test_minimum_feedback_sample_requirement(self) -> None:
        labels = ["False Alarm"] * (CALIBRATION_MIN_SAMPLES - 1)
        decision = compute_calibrated_threshold(
            current_threshold=GLOBAL_DEFAULT_THRESHOLD,
            default_threshold=GLOBAL_DEFAULT_THRESHOLD,
            feedback_labels=labels,
        )
        self.assertFalse(decision.changed)
        self.assertEqual(decision.new_threshold, GLOBAL_DEFAULT_THRESHOLD)
        self.assertEqual(decision.decisive_sample_size, CALIBRATION_MIN_SAMPLES - 1)

    def test_uncertain_feedback_excluded(self) -> None:
        labels = ["Uncertain"] * 12 + ["False Alarm"] * (CALIBRATION_MIN_SAMPLES - 1)
        decision = compute_calibrated_threshold(
            current_threshold=GLOBAL_DEFAULT_THRESHOLD,
            default_threshold=GLOBAL_DEFAULT_THRESHOLD,
            feedback_labels=labels,
        )
        self.assertFalse(decision.changed)
        self.assertEqual(decision.new_threshold, GLOBAL_DEFAULT_THRESHOLD)
        self.assertEqual(decision.decisive_sample_size, CALIBRATION_MIN_SAMPLES - 1)

    def test_threshold_adjustment_after_false_alarms(self) -> None:
        labels = ["False Alarm"] * CALIBRATION_MIN_SAMPLES
        decision = compute_calibrated_threshold(
            current_threshold=GLOBAL_DEFAULT_THRESHOLD,
            default_threshold=GLOBAL_DEFAULT_THRESHOLD,
            feedback_labels=labels,
        )
        self.assertTrue(decision.changed)
        self.assertGreater(decision.new_threshold, GLOBAL_DEFAULT_THRESHOLD)
        self.assertLessEqual(
            decision.new_threshold - GLOBAL_DEFAULT_THRESHOLD,
            CALIBRATION_MAX_STEP_UP,
        )

    def test_threshold_behavior_after_true_anomalies(self) -> None:
        labels = ["True Anomaly"] * (CALIBRATION_MIN_SAMPLES + 3)
        decision = compute_calibrated_threshold(
            current_threshold=GLOBAL_DEFAULT_THRESHOLD,
            default_threshold=GLOBAL_DEFAULT_THRESHOLD,
            feedback_labels=labels,
        )
        self.assertFalse(decision.changed)
        self.assertEqual(decision.new_threshold, GLOBAL_DEFAULT_THRESHOLD)

    def test_threshold_bounds(self) -> None:
        labels = ["False Alarm"] * 20
        decision = compute_calibrated_threshold(
            current_threshold=CALIBRATION_MAX_THRESHOLD - 1.0,
            default_threshold=GLOBAL_DEFAULT_THRESHOLD,
            feedback_labels=labels,
        )
        self.assertLessEqual(decision.new_threshold, CALIBRATION_MAX_THRESHOLD)
        self.assertGreaterEqual(decision.new_threshold, CALIBRATION_MIN_THRESHOLD)


class MigrationAndIntegrationTests(unittest.IsolatedAsyncioTestCase):
    """Integration tests for migration, API endpoints, isolation, analytics, and export."""

    async def asyncSetUp(self) -> None:
        await engine.dispose()
        if _TEST_DB_PATH.exists():
            _TEST_DB_PATH.unlink()
        await init_db()

    async def asyncTearDown(self) -> None:
        await engine.dispose()

    async def test_database_migration_preserves_legacy_incidents(self) -> None:
        legacy_db = Path(tempfile.gettempdir()) / "sentinel_legacy_mig_test.db"
        if legacy_db.exists():
            legacy_db.unlink()

        # Create a legacy incidents table without new columns
        conn = sqlite3.connect(legacy_db)
        conn.execute(
            """
            CREATE TABLE incidents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME NOT NULL,
                camera_id VARCHAR(100) NOT NULL,
                threat_type VARCHAR(100) NOT NULL,
                confidence_score FLOAT NOT NULL,
                video_clip_path VARCHAR(512) NOT NULL,
                threat_explanation TEXT NOT NULL,
                status VARCHAR(50) NOT NULL DEFAULT 'Unresolved'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO incidents (timestamp, camera_id, threat_type, confidence_score, video_clip_path, threat_explanation, status)
            VALUES ('2026-12-01T10:00:00', 'CAM_LEGACY', 'Fighting', 0.82, 'clip.mp4', 'Legacy row', 'Unresolved')
            """
        )
        conn.commit()
        conn.close()

        mig_engine = create_async_engine(f"sqlite+aiosqlite:///{legacy_db.as_posix()}")
        async with mig_engine.begin() as aconn:
            await aconn.run_sync(Base.metadata.create_all)
            await run_migrations(aconn)
            cols = (await aconn.execute(text("PRAGMA table_info(incidents)"))).fetchall()
            col_names = {c[1] for c in cols}
            self.assertIn("raw_confidence_score", col_names)
            self.assertIn("calibrated_threshold", col_names)
            row = (await aconn.execute(text("SELECT camera_id FROM incidents WHERE camera_id='CAM_LEGACY'"))).fetchone()
            self.assertIsNotNone(row)
        await mig_engine.dispose()
        if legacy_db.exists():
            legacy_db.unlink()

    async def test_end_to_end_feedback_calibration_analytics_and_export(self) -> None:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            async def create_inc(cam: str, threat: str, conf: float = 0.72) -> int:
                res = await client.post(
                    "/api/incidents/log",
                    json={
                        "camera_id": cam,
                        "threat_type": threat,
                        "confidence_score": conf,
                        "video_clip_path": "sample_cctv_test.mp4",
                        "threat_explanation": f"Test {threat} on {cam}",
                    },
                )
                self.assertEqual(res.status_code, 201, res.text)
                return res.json()["id"]

            # Camera 1: 6 False Alarms on Fighting → threshold increases (and stays >=5 decisive even after 1 Uncertain)
            cam1_ids = [await create_inc("CAM_1", "Fighting") for _ in range(CALIBRATION_MIN_SAMPLES + 1)]
            for idx, inc_id in enumerate(cam1_ids):
                r = await client.post(
                    f"/api/incidents/{inc_id}/feedback",
                    json={
                        "feedback_label": "False Alarm",
                        "reviewer_id": f"rev_{idx}",
                        "comments": "Normal crowd movement",
                    },
                )
                self.assertEqual(r.status_code, 201, r.text)

            # Duplicate prevention for same reviewer
            dup = await client.post(
                f"/api/incidents/{cam1_ids[0]}/feedback",
                json={"feedback_label": "True Anomaly", "reviewer_id": "rev_0"},
            )
            self.assertEqual(dup.status_code, 409)

            # Explicit update via PUT
            upd = await client.put(
                f"/api/incidents/{cam1_ids[0]}/feedback",
                json={
                    "feedback_label": "Uncertain",
                    "reviewer_id": "rev_0",
                    "comments": "Updated to uncertain",
                },
            )
            self.assertEqual(upd.status_code, 200, upd.text)
            self.assertEqual(upd.json()["feedback_label"], "Uncertain")

            # Retrieve feedback for incident
            fb_list = await client.get(f"/api/incidents/{cam1_ids[0]}/feedback")
            self.assertEqual(fb_list.status_code, 200)
            self.assertEqual(len(fb_list.json()), 1)

            # Camera 2: 5 True Anomalies on Fighting → maintains default threshold
            cam2_ids = [await create_inc("CAM_2", "Fighting") for _ in range(CALIBRATION_MIN_SAMPLES)]
            for inc_id in cam2_ids:
                r = await client.post(
                    f"/api/incidents/{inc_id}/feedback",
                    json={"feedback_label": "True Anomaly", "reviewer_id": "op_2"},
                )
                self.assertEqual(r.status_code, 201, r.text)

            # Camera 3: only 1 review → remains at global default
            cam3_id = await create_inc("CAM_3", "Intrusion")
            await client.post(
                f"/api/incidents/{cam3_id}/feedback",
                json={"feedback_label": "False Alarm", "reviewer_id": "op_3"},
            )

            # Check camera-specific calibration isolation
            eff1 = (await client.get("/api/calibration/effective", params={"camera_id": "CAM_1", "anomaly_category": "Fighting"})).json()
            eff2 = (await client.get("/api/calibration/effective", params={"camera_id": "CAM_2", "anomaly_category": "Fighting"})).json()
            eff3 = (await client.get("/api/calibration/effective", params={"camera_id": "CAM_3", "anomaly_category": "Intrusion"})).json()
            self.assertGreater(eff1["effective_threshold"], GLOBAL_DEFAULT_THRESHOLD)
            self.assertEqual(eff2["effective_threshold"], GLOBAL_DEFAULT_THRESHOLD)
            self.assertEqual(eff3["effective_threshold"], GLOBAL_DEFAULT_THRESHOLD)

            # Check calibration history
            hist = (await client.get("/api/calibration/history", params={"camera_id": "CAM_1"})).json()
            self.assertGreaterEqual(len(hist), 1)
            self.assertEqual(hist[0]["camera_id"], "CAM_1")

            # Check feedback stats (6 on CAM_1 + 5 on CAM_2 + 1 on CAM_3 = 12)
            stats = (await client.get("/api/feedback/stats")).json()
            self.assertEqual(stats["total_reviewed"], 12)
            self.assertEqual(stats["true_anomaly_count"], 5)
            self.assertEqual(stats["false_alarm_count"], 6)
            self.assertEqual(stats["uncertain_count"], 1)
            self.assertAlmostEqual(stats["false_alarm_percentage"], 54.55, places=1)

            # Check export (excludes Uncertain by default → 11 decisive samples)
            exp_json = (await client.get("/api/training/export", params={"export_format": "json"})).json()
            self.assertEqual(exp_json["count"], 11)
            self.assertTrue(all(s["feedback_label"] != "Uncertain" for s in exp_json["samples"]))

            exp_csv_res = await client.get(
                "/api/training/export",
                params={"export_format": "csv", "include_uncertain": "true"},
            )
            self.assertEqual(exp_csv_res.status_code, 200)
            rows = list(csv.DictReader(io.StringIO(exp_csv_res.text)))
            self.assertEqual(len(rows), 12)

            # Admin calibration reset (preserves feedback!)
            reset_res = await client.post(
                "/api/calibration/reset",
                json={"camera_id": "CAM_1", "anomaly_category": "Fighting", "admin_id": "chief_sec"},
            )
            self.assertEqual(reset_res.status_code, 200, reset_res.text)
            eff1_after = (await client.get("/api/calibration/effective", params={"camera_id": "CAM_1", "anomaly_category": "Fighting"})).json()
            self.assertEqual(eff1_after["effective_threshold"], GLOBAL_DEFAULT_THRESHOLD)

            # Feedback records still exist after reset
            fb_cam1 = (await client.get("/api/feedback", params={"camera_id": "CAM_1"})).json()
            self.assertEqual(len(fb_cam1), CALIBRATION_MIN_SAMPLES + 1)


if __name__ == "__main__":
    unittest.main()
