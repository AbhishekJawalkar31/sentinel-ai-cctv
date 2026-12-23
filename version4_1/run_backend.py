from __future__ import annotations

import os
import sys
from pathlib import Path
import uvicorn
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv()

from backend.config import get_active_guard_phone, set_active_guard_phone

if __name__ == "__main__":
    current_phone = get_active_guard_phone()
    if not current_phone:
        try:
            if sys.stdin and sys.stdin.isatty():
                user_input = input("Enter Guard WhatsApp Phone Number with Country Code (e.g., +919876543210): ").strip()
                if user_input:
                    set_active_guard_phone(user_input)
                    os.environ["GUARD_PHONE_NUMBER"] = user_input
        except (EOFError, KeyboardInterrupt):
            pass

    uvicorn.run(
        "backend.main:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
    )
