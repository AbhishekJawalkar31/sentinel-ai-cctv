from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_whatsapp.db"
os.environ["WHATSAPP_TOKEN"] = "test_meta_token_xyz"
os.environ["WHATSAPP_PHONE_NUMBER_ID"] = "1234567890"
os.environ["SERVER_BASE_URL"] = "http://127.0.0.1:8000"

from httpx import ASGITransport, AsyncClient, Response
from backend.main import app
from backend.config import get_active_guard_phone, set_active_guard_phone
from backend.database import init_db
from services.whatsapp_service import send_whatsapp_incident_alert, resolve_public_media_url


async def run_whatsapp_tests() -> None:
    await init_db()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as client:

        set_active_guard_phone(None)
        res_get_init = await client.get("/api/config/phone")
        assert res_get_init.status_code == 200
        assert res_get_init.json()["status"] == "unconfigured"

        res_set = await client.post("/api/config/phone", json={"phone_number": "+919876543210"})
        assert res_set.status_code == 200
        assert res_set.json()["status"] == "success"
        assert res_set.json()["active_guard_phone"] == "+919876543210"

        res_get = await client.get("/api/config/phone")
        assert res_get.status_code == 200
        assert res_get.json()["status"] == "configured"
        assert res_get.json()["active_guard_phone"] == "+919876543210"

        assert get_active_guard_phone() == "+919876543210"

        img_url = resolve_public_media_url(None, "image", "http://127.0.0.1:8000")
        assert "/static/heatmaps/gradcam_alert.jpg" in img_url

        vid_url = resolve_public_media_url("sample_cctv_test.mp4", "video", "http://127.0.0.1:8000")
        assert "/static/clips/sample_cctv_test.mp4" in vid_url

        res_static_img = await client.get("/static/heatmaps/gradcam_alert.jpg")
        assert res_static_img.status_code == 200

        res_static_vid = await client.get("/static/clips/sample_cctv_test.mp4")
        assert res_static_vid.status_code in (200, 206)

        captured_requests = []

        class MockHttpClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass

            async def post(self, url, *args, **kwargs):
                json_body = kwargs.get("json", {})
                headers = kwargs.get("headers", {})
                captured_requests.append({"url": url, "json": json_body, "headers": headers})
                mock_res = AsyncMock(spec=Response)
                mock_res.status_code = 200
                mock_res.is_error = False
                mock_res.text = '{"messaging_product": "whatsapp", "messages": [{"id": "wamid.HBgL"}]}'
                return mock_res

        with patch("services.whatsapp_service.httpx.AsyncClient", return_value=MockHttpClient()):
            incident_payload = {
                "camera_id": "CAM_WEST_GATE",
                "threat_type": "Fight",
                "confidence_score": 0.94,
                "video_clip_path": "sample_cctv_test.mp4",
                "threat_explanation": "Violent altercation observed between two individuals near perimeter.",
                "status": "Unresolved",
            }
            res_log = await client.post("/api/incidents/log", json=incident_payload)
            assert res_log.status_code == 201
            log_data = res_log.json()
            assert log_data["id"] is not None
            assert log_data["camera_id"] == "CAM_WEST_GATE"

            await asyncio.sleep(0.5)

            assert len(captured_requests) == 3

            text_req = captured_requests[0]
            assert text_req["url"] == "https://graph.facebook.com/v18.0/1234567890/messages"
            assert text_req["json"]["to"] == "+919876543210"
            assert text_req["json"]["type"] == "text"
            body = text_req["json"]["text"]["body"]
            assert "Fight" in body
            assert "94.0%" in body
            assert "CAM_WEST_GATE" in body
            assert "Spatial Heatmap Link" in body

            image_req = captured_requests[1]
            assert image_req["json"]["to"] == "+919876543210"
            assert image_req["json"]["type"] == "image"
            assert "/static/heatmaps/" in image_req["json"]["image"]["link"]

            video_req = captured_requests[2]
            assert video_req["json"]["to"] == "+919876543210"
            assert video_req["json"]["type"] == "video"
            assert "/static/clips/" in video_req["json"]["video"]["link"]

        set_active_guard_phone(None)
        res_skipped = await send_whatsapp_incident_alert({
            "camera_id": "CAM_TEST",
            "threat_type": "Fall",
            "confidence_score": 0.88,
            "video_clip_path": "",
            "threat_explanation": "Test fall",
        })
        assert res_skipped["status"] == "skipped"
        assert res_skipped["reason"] == "no_guard_phone"

        set_active_guard_phone("+919876543210")
        class ErrorHttpClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass

            async def post(self, url, *args, **kwargs):
                raise ConnectionError("Connection refused to Meta")

        with patch("services.whatsapp_service.httpx.AsyncClient", return_value=ErrorHttpClient()):
            res_error = await send_whatsapp_incident_alert({
                "camera_id": "CAM_TEST",
                "threat_type": "Fall",
                "confidence_score": 0.88,
                "video_clip_path": "",
                "threat_explanation": "Test fall",
            })
            assert res_error["status"] == "error"
            assert "Connection refused" in res_error["error"]

    print("ALL WHATSAPP FLOW TESTS PASSED SUCCESSFULLY!")


if __name__ == "__main__":
    asyncio.run(run_whatsapp_tests())
