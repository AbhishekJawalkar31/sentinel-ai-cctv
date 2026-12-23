#!/usr/bin/env bash
# ==============================================================================
# SENTINEL AI - Surveillance System Launcher for macOS / Linux
# ==============================================================================

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "======================================================================"
echo "   SENTINEL AI: CCTV Anomaly Detection & Threat Alert System"
echo "======================================================================"
echo ""

# 1. Check Python
PYTHON_CMD="python3"
if ! command -v $PYTHON_CMD &> /dev/null; then
    PYTHON_CMD="python"
    if ! command -v $PYTHON_CMD &> /dev/null; then
        echo "[ERROR] Python was not found. Please install Python 3.10+."
        exit 1
    fi
fi

# 2. Check / Create Virtual Environment
if [ ! -d ".venv" ]; then
    echo "[SETUP] Creating Python virtual environment (.venv)..."
    $PYTHON_CMD -m venv .venv
fi

# 3. Activate Virtual Environment
source .venv/bin/activate

# 4. Install Dependencies
echo "[SETUP] Verifying dependencies from requirements.txt..."
pip install -r requirements.txt --quiet --disable-pip-version-check

# 5. Copy .env if not present
if [ ! -f ".env" ] && [ -f ".env.example" ]; then
    cp .env.example .env
    echo "[SETUP] Created .env configuration file from template."
fi

# 6. Launch Unified System
echo ""
echo "[LAUNCH] Starting SENTINEL AI System..."
python start_system.py
