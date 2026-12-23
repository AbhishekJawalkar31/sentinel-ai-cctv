# 🛡️ SENTINEL AI — CCTV Anomaly Detection & Threat Alert System

An explainable AI surveillance system that detects security anomalies in CCTV feeds in real time, generates Grad-CAM attention heatmaps, logs incidents to a FastAPI + SQLite backend, sounds an emergency audio siren on critical threats (>75%), and dispatches Telegram alerts with full 10-second incident video clips.

---

## ⚡ Quick Start (1-Click Run)

### 🪟 Windows:
Just **double-click `run.bat`** (or open Command Prompt / PowerShell in this folder and run `run.bat`).
It will automatically:
1. Create a Python virtual environment (`.venv`)
2. Install all required dependencies from `requirements.txt`
3. Launch both the FastAPI Backend and the Streamlit Web Application
4. Open the web interface in your browser at `http://localhost:8501`

### 🍎 macOS / 🐧 Linux:
Open Terminal in the project directory and run:
```bash
chmod +x run.sh
./run.sh
```

---

## 🛠️ Manual Run (Alternative)

If you prefer to run using standard Python terminal commands:

1. **Create and activate a virtual environment**:
   ```bash
   # Windows:
   python -m venv .venv
   .venv\Scripts\activate

   # macOS/Linux:
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Launch the entire system with 1 command**:
   ```bash
   python start_system.py
   ```
   *(This automatically starts both the FastAPI backend on port 8000 and Streamlit on port 8501, and opens your browser).*

---

## 📱 Telegram Alerts Configuration

The system is already pre-configured to send instant Telegram security alerts after analysis completes:
- **Alert Channel**: Telegram Bot (`TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` inside `.env`)
- **What is delivered on threat**:
  1. 🚨 **Detailed AI Security Report**: Threat type, confidence %, timestamp, camera ID, and explainable AI summary.
  2. 🔥 **Grad-CAM Attention Heatmap**: Visual attention map highlighting detected anomaly regions.
  3. 🎥 **10-Second Evidence Video**: Exact 10-second clip centered on the peak anomaly moment.

To change the Telegram recipient to your own Telegram account:
1. Open `.env` in any text editor.
2. Update `TELEGRAM_BOT_TOKEN` (get from `@BotFather`) and `TELEGRAM_CHAT_ID` (get from `@userinfobot`).

---

## 🚨 Key Features

- **Live Surveillance Player**: Real-time HUD showing threat percentage, bounding boxes, and glowing status borders.
- **Emergency Siren**: Automatically wails an alarm through your device speakers whenever threat score reaches **>75%**. (You can also test the siren anytime using the **🔊 Test Siren Sound** button in the sidebar).
- **Incident Database**: FastAPI + SQLite backend tracking all historical surveillance events with status resolution.
- **Human-in-the-Loop Learning System**: Security personnel can review incidents (`True Anomaly`, `False Alarm`, `Uncertain`) with comments and reviewer tracking. Camera- and category-specific thresholds adapt conservatively once minimum decisive feedback samples are collected.
- **Learning & Feedback Analytics Dashboard**: Built-in analytics tab with filters, false-alarm metrics, camera calibration status, adjustment history, administrator calibration reset, and CSV/JSON export for offline retraining.
- **Explainable AI (XAI)**: Grad-CAM attention visualizations explaining why an action was flagged.
- **Sample CCTV Video Included**: Comes with `sample_cctv_test.mp4` so you can test right out of the box without needing your own video!

---

## 📂 Project Structure

```text
EDI Project/
├── app.py                     # Streamlit frontend & surveillance pipeline
├── start_system.py            # Unified runner for Backend + Frontend
├── run.bat                    # 1-Click launcher for Windows
├── run.sh                     # 1-Click launcher for macOS / Linux
├── config.py                  # Core system constants & anomaly thresholds
├── requirements.txt           # Python package dependencies
├── .env                       # Active environment & Telegram bot credentials
├── .env.example               # Environment template
├── sample_cctv_test.mp4       # Pre-loaded CCTV test video
├── backend/
│   ├── main.py                # FastAPI REST API endpoints (incidents, feedback, calibration, export)
│   ├── database.py            # SQLite database schema & connection
│   ├── migrations.py          # Non-destructive SQLite schema migrations
│   └── models.py              # SQLAlchemy tables (Incident, IncidentFeedback, CameraCalibration, CalibrationHistory)
├── components/
│   ├── player.py              # Live video player & emergency siren engine
│   ├── controls.py            # Detection controls & siren test
│   ├── upload.py              # Video upload & format validator
│   ├── timeline.py            # Threat score charts & event log
│   └── learning_dashboard.py  # Incident feedback UI & Learning Analytics dashboard
├── processors/
│   ├── anomaly_scorer.py      # Optical flow & threat heuristics
│   └── motion_detector.py     # Background subtraction & contour tracking
├── utils/
│   ├── audio_utils.py         # In-memory dual-tone emergency siren synthesizer
│   ├── video_utils.py         # Video loader & 10-second peak clip extractor
│   ├── visualization.py       # Detection HUD, bounding boxes & heatmaps
│   └── backend_client.py      # API client communicating with backend
└── services/
    ├── calibration_service.py     # Adaptive camera/category threshold calibration
    ├── training_export_service.py # CSV/JSON export of reviewed samples for retraining
    └── whatsapp_service.py        # Telegram alert dispatcher (text, photo, video)
```

---

## 🧪 Running Tests

Run the Human-in-the-Loop and Backend tests:
```bash
python tests/test_human_in_the_loop.py
python tests/test_backend.py
```

---

## 🛑 Stopping the System
Press `Ctrl + C` in the terminal where `start_system.py` or `run.bat` is running. Both the backend and web server will safely shut down.
