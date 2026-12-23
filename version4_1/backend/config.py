from __future__ import annotations

import os
from functools import lru_cache
from typing import List, Optional
from dotenv import load_dotenv

load_dotenv()


class Settings:
    APP_TITLE: str = "SENTINEL AI Surveillance Backend"
    APP_DESCRIPTION: str = "High-performance asynchronous backend for logging and querying real-time security incidents detected by AI surveillance cameras."
    APP_VERSION: str = "1.0.0"
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))
    DEBUG: bool = os.getenv("DEBUG", "false").lower() in ("true", "1", "yes")
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "sqlite+aiosqlite:///./surveillance_incidents.db",
    )
    CORS_ORIGINS: List[str] = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:3000,http://localhost:5173,http://localhost:8501,http://127.0.0.1:3000,http://127.0.0.1:5173,http://127.0.0.1:8501,*",
        ).split(",")
        if origin.strip()
    ]
    WHATSAPP_TOKEN: str = os.getenv("WHATSAPP_TOKEN", "")
    WHATSAPP_PHONE_NUMBER_ID: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    SERVER_BASE_URL: str = os.getenv("SERVER_BASE_URL", "http://127.0.0.1:8000")
    STATIC_DIR: str = os.getenv("STATIC_DIR", "static")


@lru_cache()
def get_settings() -> Settings:
    return Settings()


class SystemState:
    active_guard_phone: Optional[str] = os.getenv("GUARD_PHONE_NUMBER", None)


system_state = SystemState()


def get_active_guard_phone() -> Optional[str]:
    return system_state.active_guard_phone


def set_active_guard_phone(phone_number: Optional[str]) -> None:
    system_state.active_guard_phone = phone_number
    if phone_number:
        os.environ["GUARD_PHONE_NUMBER"] = phone_number


def __getattr__(name: str):
    if name == "active_guard_phone":
        return system_state.active_guard_phone
    raise AttributeError(f"module '{__name__}' has no attribute '{name}'")
