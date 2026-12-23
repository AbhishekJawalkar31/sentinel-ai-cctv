from __future__ import annotations

import json
import urllib.request
import sys

BASE_URL = "http://127.0.0.1:8000"


def print_step(title: str, ok: bool, details: str = "") -> None:
    badge = "PASS" if ok else "FAIL"
    print(f"[{badge}] {title}")
    if details:
        print(f"       -> {details}")


def verify_system() -> None:
    print("\n" + "=" * 65)
    print("SENTINEL AI - WHATSAPP & VIDEO VERIFICATION SUITE")
    print("=" * 65)

    try:
        with urllib.request.urlopen(f"{BASE_URL}/api/health", timeout=3) as r:
            health = json.loads(r.read())
            print_step("Backend Server Connection", True, f"Status: {health.get('status')} | Database: {health.get('database')}")
    except Exception as exc:
        print_step("Backend Server Connection", False, f"Could not reach {BASE_URL}. Is uvicorn running? Error: {exc}")
        sys.exit(1)

    try:
        with urllib.request.urlopen(f"{BASE_URL}/api/config/phone", timeout=3) as r:
            data = json.loads(r.read())
            phone = data.get("active_guard_phone")
            ok = phone == "+919923196508"
            print_step("Guard WhatsApp Number in Backend", ok, f"Active Phone: {phone}")
    except Exception as exc:
        print_step("Guard WhatsApp Number in Backend", False, str(exc))

    try:
        img_url = f"{BASE_URL}/static/heatmaps/gradcam_alert.jpg"
        with urllib.request.urlopen(img_url, timeout=3) as r:
            img_bytes = len(r.read())
            print_step("Grad-CAM Heatmap Static Mount", r.status == 200, f"URL: {img_url} ({img_bytes:,} bytes)")
    except Exception as exc:
        print_step("Grad-CAM Heatmap Static Mount", False, str(exc))

    try:
        vid_url = f"{BASE_URL}/static/clips/sample_cctv_test.mp4"
        with urllib.request.urlopen(vid_url, timeout=3) as r:
            vid_bytes = len(r.read())
            print_step("10-Second Evidence Video Static Mount", r.status == 200, f"URL: {vid_url} ({vid_bytes:,} bytes)")
    except Exception as exc:
        print_step("10-Second Evidence Video Static Mount", False, str(exc))

    try:
        from dotenv import dotenv_values
        env_vars = dotenv_values(".env")
        token = env_vars.get("WHATSAPP_TOKEN", "").strip()
        phone_id = env_vars.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
        if token and phone_id:
            print_step("Meta WhatsApp Cloud Credentials", True, f"Token: Set | Phone Number ID: {phone_id}")
        else:
            print_step("Meta WhatsApp Cloud Credentials", False, "WHATSAPP_TOKEN or WHATSAPP_PHONE_NUMBER_ID is empty in .env. Live WhatsApp message requires Meta credentials.")
    except Exception as exc:
        print_step("Meta WhatsApp Cloud Credentials", False, str(exc))

    try:
        req = urllib.request.Request(
            f"{BASE_URL}/api/incidents/log",
            data=json.dumps({
                "camera_id": "CAM_CHECKPOINT_01",
                "threat_type": "Fight",
                "confidence_score": 0.98,
                "video_clip_path": "sample_cctv_test.mp4",
                "threat_explanation": "Automated test trigger verifying background dispatch to +919923196508",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=3) as r:
            resp = json.loads(r.read())
            print_step("Background Alert Logging Pipeline", r.status == 201, f"Logged Threat ID #{resp.get('id')} -> Triggers background alert to +919923196508")
    except Exception as exc:
        print_step("Background Alert Logging Pipeline", False, str(exc))

    print("\n" + "=" * 65)
    print("VERIFICATION COMPLETE")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    verify_system()
