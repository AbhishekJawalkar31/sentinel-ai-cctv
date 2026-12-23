"""
start_system.py — 1-Click launcher for SENTINEL AI Surveillance System.

Starts both the FastAPI Backend (port 8000) and the Streamlit Web UI (port 8501),
opens your browser, and cleanly shuts down both on Ctrl+C.
"""

import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent

def check_env():
    """Ensure .env file exists."""
    env_file = PROJECT_ROOT / ".env"
    env_example = PROJECT_ROOT / ".env.example"
    if not env_file.exists():
        if env_example.exists():
            shutil.copy2(str(env_example), str(env_file))
            print("[INFO] Created .env configuration from .env.example")
        else:
            print("[WARNING] .env file not found.")

def main():
    print("=" * 70)
    print("🛡️  SENTINEL AI — CCTV Anomaly Detection & Threat Alert System")
    print("=" * 70)

    check_env()

    python_bin = sys.executable

    # 1. Start FastAPI Backend (Port 8000)
    print("\n[1/2] Starting FastAPI Backend on http://127.0.0.1:8000 ...")
    backend_cmd = [
        python_bin,
        "-m",
        "uvicorn",
        "backend.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        "8000",
    ]
    backend_proc = subprocess.Popen(backend_cmd, cwd=str(PROJECT_ROOT))
    time.sleep(2)

    # 2. Start Streamlit Frontend (Port 8501)
    print("[2/2] Starting Streamlit Web Application on http://localhost:8501 ...")
    frontend_cmd = [
        python_bin,
        "-m",
        "streamlit",
        "run",
        "app.py",
        "--server.port",
        "8501",
        "--server.headless",
        "false",
    ]
    frontend_proc = subprocess.Popen(frontend_cmd, cwd=str(PROJECT_ROOT))

    time.sleep(2)
    print("\n" + "=" * 70)
    print("🚀 SENTINEL AI is now running!")
    print("👉 Web Application: http://localhost:8501")
    print("👉 API Documentation: http://127.0.0.1:8000/docs")
    print("=" * 70)
    print("Press Ctrl+C in this terminal to stop both services.\n")

    try:
        webbrowser.open("http://localhost:8501")
    except Exception:
        pass

    try:
        while True:
            time.sleep(1)
            # If any process dies prematurely, exit loop
            if backend_proc.poll() is not None or frontend_proc.poll() is not None:
                break
    except KeyboardInterrupt:
        print("\n[INFO] Stopping SENTINEL AI services...")
    finally:
        for proc, name in [(frontend_proc, "Streamlit Frontend"), (backend_proc, "FastAPI Backend")]:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                print(f"[INFO] {name} stopped.")
        print("[INFO] System shutdown complete. Have a great day!")

if __name__ == "__main__":
    main()
