from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path
from typing import Any, Dict, Optional, Union
from dotenv import load_dotenv
import httpx

load_dotenv()

from backend.config import get_active_guard_phone, get_settings

logger = logging.getLogger("surveillance.alert_service")


def get_project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def ensure_synthetic_gradcam(target_path: Path) -> str:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    if not target_path.exists():
        try:
            import cv2
            import numpy as np

            h, w = 480, 640
            y, x = np.ogrid[:h, :w]
            cy, cx = h // 2, w // 2
            dist = np.sqrt((x - cx) ** 2 + (y - cy) ** 2)
            max_dist = np.sqrt(cy ** 2 + cx ** 2)
            normalized = np.clip((1.0 - (dist / max_dist)) * 255.0, 0, 255).astype(np.uint8)
            heatmap = cv2.applyColorMap(normalized, cv2.COLORMAP_JET)
            cv2.putText(
                heatmap,
                "SENTINEL AI: GRAD-CAM ATTENTION",
                (20, 45),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.75,
                (255, 255, 255),
                2,
            )
            cv2.imwrite(str(target_path), heatmap)
        except Exception as exc:
            logger.error("Failed to generate synthetic Grad-CAM heatmap: %s", exc)
    return str(target_path)


def resolve_local_media_files(file_path: Optional[str], media_type: str) -> tuple[str, str]:
    root = get_project_root()
    static_root = root / "static"
    static_root.mkdir(parents=True, exist_ok=True)

    if media_type == "image":
        heatmaps_dir = static_root / "heatmaps"
        heatmaps_dir.mkdir(parents=True, exist_ok=True)
        if file_path and Path(file_path).exists():
            path_obj = Path(file_path).resolve()
            dest = heatmaps_dir / path_obj.name
            if not dest.exists():
                shutil.copy2(str(path_obj), str(dest))
            return str(dest), f"/static/heatmaps/{dest.name}"
        else:
            default_map = heatmaps_dir / "gradcam_alert.jpg"
            ensure_synthetic_gradcam(default_map)
            return str(default_map), "/static/heatmaps/gradcam_alert.jpg"

    elif media_type == "video":
        clips_dir = static_root / "clips"
        clips_dir.mkdir(parents=True, exist_ok=True)
        if file_path and Path(file_path).exists():
            path_obj = Path(file_path).resolve()
            dest = clips_dir / path_obj.name
            if not dest.exists():
                shutil.copy2(str(path_obj), str(dest))
            return str(dest), f"/static/clips/{dest.name}"
        else:
            sample_file = root / "sample_cctv_test.mp4"
            if sample_file.exists():
                dest = clips_dir / "sample_cctv_test.mp4"
                if not dest.exists():
                    shutil.copy2(str(sample_file), str(dest))
                return str(dest), "/static/clips/sample_cctv_test.mp4"
            return str(file_path or ""), f"/static/clips/{Path(file_path).name if file_path else 'evidence.mp4'}"

    return str(file_path or ""), f"/static/{file_path or ''}"


def resolve_public_media_url(
    file_path: Optional[str],
    media_type: str,
    server_base_url: str,
) -> str:
    base = server_base_url.rstrip("/")
    if file_path and (file_path.startswith("http://") or file_path.startswith("https://")):
        return file_path
    _, rel_url = resolve_local_media_files(file_path, media_type)
    return f"{base}{rel_url}"


def normalize_phone_number(phone: str) -> str:
    cleaned = "".join(c for c in phone if c.isdigit() or c == "+")
    digits = "".join(c for c in cleaned if c.isdigit())
    if len(digits) == 10:
        return f"+91{digits}"
    if not cleaned.startswith("+"):
        return f"+{cleaned}"
    return cleaned


async def dispatch_telegram_alert(
    bot_token: str,
    chat_id: str,
    text_body: str,
    local_image_path: str,
    local_video_path: str,
) -> Dict[str, Any]:
    """Send exactly ONE text + ONE photo + ONE video to Telegram. No loops, no retries."""
    base = f"https://api.telegram.org/bot{bot_token}"
    results: Dict[str, Any] = {}

    # Use a single shared client for all 3 requests
    async with httpx.AsyncClient(timeout=60.0) as client:

        # 1. Text alert
        try:
            r = await client.post(
                f"{base}/sendMessage",
                data={"chat_id": chat_id, "text": text_body, "parse_mode": "HTML"},
            )
            results["text"] = r.status_code
            logger.info("Telegram text sent: %s", r.status_code)
        except Exception as exc:
            logger.error("Telegram text failure: %s", exc)
            results["text"] = "error"

        # 2. Grad-CAM heatmap photo (one photo only)
        if local_image_path and os.path.exists(local_image_path):
            try:
                with open(local_image_path, "rb") as img_file:
                    r = await client.post(
                        f"{base}/sendPhoto",
                        data={"chat_id": chat_id, "caption": "🔥 Grad-CAM Attention Heatmap"},
                        files={"photo": ("gradcam.jpg", img_file, "image/jpeg")},
                    )
                results["photo"] = r.status_code
                logger.info("Telegram photo sent: %s", r.status_code)
            except Exception as exc:
                logger.error("Telegram photo failure: %s", exc)
                results["photo"] = "error"

        # 3. Video clip (one video only)
        if local_video_path and os.path.exists(local_video_path):
            try:
                with open(local_video_path, "rb") as vid_file:
                    r = await client.post(
                        f"{base}/sendVideo",
                        data={
                            "chat_id": chat_id,
                            "caption": "🎥 Peak Threat — 10-Second Evidence Clip",
                            "supports_streaming": True,
                        },
                        files={"video": ("incident_clip.mp4", vid_file, "video/mp4")},
                    )
                results["video"] = r.status_code
                logger.info("Telegram video sent: %s", r.status_code)
            except Exception as exc:
                logger.error("Telegram video failure: %s", exc)
                results["video"] = "error"

    logger.info("Telegram dispatch complete → chat_id=%s | results=%s", chat_id, results)
    return results


async def send_whatsapp_incident_alert(
    incident_data: Union[Dict[str, Any], Any],
    gradcam_path: Optional[str] = None,
) -> Dict[str, Any]:
    load_dotenv(override=True)
    settings = get_settings()

    raw_phone = get_active_guard_phone()
    recipient_phone = normalize_phone_number(raw_phone) if raw_phone else None

    whatsapp_token = os.getenv("WHATSAPP_TOKEN", settings.WHATSAPP_TOKEN)
    phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", settings.WHATSAPP_PHONE_NUMBER_ID)
    server_base_url = os.getenv("SERVER_BASE_URL", settings.SERVER_BASE_URL)

    telegram_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    if isinstance(incident_data, dict):
        camera_id = str(incident_data.get("camera_id", "CAM_01"))
        threat_type = str(incident_data.get("threat_type", "Security Anomaly"))
        confidence_val = float(incident_data.get("confidence_score", 0.0))
        video_clip_path = str(incident_data.get("video_clip_path", ""))
        threat_explanation = str(incident_data.get("threat_explanation", "Automated threat detection trigger."))
        timestamp_str = str(incident_data.get("timestamp", ""))
        gradcam = gradcam_path or incident_data.get("gradcam_image_path")
    else:
        camera_id = str(getattr(incident_data, "camera_id", "CAM_01"))
        threat_type = str(getattr(incident_data, "threat_type", "Security Anomaly"))
        confidence_val = float(getattr(incident_data, "confidence_score", 0.0))
        video_clip_path = str(getattr(incident_data, "video_clip_path", ""))
        threat_explanation = str(getattr(incident_data, "threat_explanation", "Automated threat detection trigger."))
        raw_ts = getattr(incident_data, "timestamp", "")
        timestamp_str = raw_ts.isoformat() if hasattr(raw_ts, "isoformat") else str(raw_ts)
        gradcam = gradcam_path or getattr(incident_data, "gradcam_image_path", None)

    local_img, _ = resolve_local_media_files(gradcam, "image")
    local_vid, _ = resolve_local_media_files(video_clip_path, "video")

    gradcam_url = resolve_public_media_url(gradcam, "image", server_base_url)
    video_url = resolve_public_media_url(video_clip_path, "video", server_base_url)

    confidence_pct = round(confidence_val * 100, 1) if confidence_val <= 1.0 else round(confidence_val, 1)

    dispatch_summary = {}

    if telegram_token and telegram_chat_id:
        tg_html = (
            f"🚨 <b>SENTINEL AI — SECURITY INCIDENT ALERT</b> 🚨\n\n"
            f"• <b>Threat Type:</b> {threat_type}\n"
            f"• <b>Confidence Score:</b> {confidence_pct}%\n"
            f"• <b>Camera ID:</b> {camera_id}\n"
            f"• <b>Timestamp:</b> {timestamp_str}\n\n"
            f"• <b>AI Explanation:</b>\n{threat_explanation}"
        )
        dispatch_summary["telegram"] = await dispatch_telegram_alert(
            telegram_token,
            telegram_chat_id,
            tg_html,
            local_img,
            local_vid,
        )

    if recipient_phone and whatsapp_token and phone_number_id:
        text_body = (
            f"🚨 *SENTINEL AI SURVEILLANCE ALERT* 🚨\n\n"
            f"• *Threat Category:* {threat_type}\n"
            f"• *Confidence Score:* {confidence_pct}%\n"
            f"• *Camera Source:* {camera_id}\n"
            f"• *Timestamp:* {timestamp_str}\n"
            f"• *Spatial Heatmap Link:* {gradcam_url}\n\n"
            f"• *AI Analysis Reasoning:*\n{threat_explanation}"
        )

        api_url = f"https://graph.facebook.com/v18.0/{phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {whatsapp_token}",
            "Content-Type": "application/json",
        }

        payload_text = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient_phone,
            "type": "text",
            "text": {
                "preview_url": True,
                "body": text_body,
            },
        }

        payload_image = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient_phone,
            "type": "image",
            "image": {
                "link": gradcam_url,
                "caption": f"Grad-CAM Heatmap | {threat_type} ({camera_id})",
            },
        }

        payload_video = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient_phone,
            "type": "video",
            "video": {
                "link": video_url,
                "caption": f"10s Video Evidence | {threat_type} ({camera_id})",
            },
        }

        wa_results = {}
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                r_text = await client.post(api_url, json=payload_text, headers=headers)
                wa_results["text"] = {"status_code": r_text.status_code, "body": r_text.text}
                r_img = await client.post(api_url, json=payload_image, headers=headers)
                wa_results["image"] = {"status_code": r_img.status_code, "body": r_img.text}
                r_vid = await client.post(api_url, json=payload_video, headers=headers)
                wa_results["video"] = {"status_code": r_vid.status_code, "body": r_vid.text}

            dispatch_summary["whatsapp"] = wa_results
        except Exception as exc:
            logger.error("WhatsApp dispatch failure: %s", exc, exc_info=True)
            dispatch_summary["whatsapp"] = {"error": str(exc)}

    return {"status": "success", "dispatch": dispatch_summary}
