# Sentinel AI CCTV

Sentinel AI is a local CCTV video-analysis prototype with a Streamlit interface and a FastAPI backend. It analyzes uploaded video or a live camera feed, scores selected motion patterns, and lets an operator review and label incidents.

> **Prototype notice:** Detection is based on classical computer-vision heuristics, not a validated safety-critical model. Scores can be wrong or miss events. Do not use this project as the sole means of security, emergency response, or safety monitoring.

## Features

- Analyze uploaded videos and live camera feeds.
- Score configured anomaly categories: fighting, loitering, intrusion, abandoned objects, and falls.
- Review incident timelines, evidence clips, and heatmap visualizations.
- Store incidents in SQLite by default, with a PostgreSQL connection option.
- Record operator feedback, inspect feedback analytics, and calibrate thresholds by camera and category.
- Export reviewed samples for offline analysis or retraining.
- Optionally send Telegram notifications when bot credentials are configured.
- Provide a FastAPI backend with interactive API documentation.

## Quick start

Requirements: Python 3.10 or later.

### Windows

From the repository root, run:

```powershell
cd version4_1
.\run.bat
```

The launcher creates a virtual environment if needed, installs dependencies when missing, creates `.env` from `.env.example` if needed, and starts the backend and Streamlit UI.

### macOS or Linux

```bash
cd version4_1
chmod +x run.sh
./run.sh
```

### Manual setup

From `version4_1`, create and activate a virtual environment, then install the dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python start_system.py
```

On macOS or Linux, use the platform-specific activation and copy commands:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python start_system.py
```

If `.env` already exists, keep it and edit it rather than copying over it. The launcher starts both services and opens the Streamlit interface.

## Open the application

- Web interface: <http://localhost:8501>
- Backend API: <http://127.0.0.1:8000>
- Interactive API docs: <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/api/health>

Stop both services with `Ctrl+C` in the launcher terminal.

## Configuration and secrets

Configuration is read from `version4_1/.env`. The checked-in `version4_1/.env.example` is a template; it contains no live credentials. Copy it to `.env` for local use and set only the values you need.

Telegram notifications require `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. Other available settings, including database, server, guard phone, and WhatsApp-related values, are documented in the template.

**Never commit `.env` or paste credentials into issues, chats, or logs.** The repository ignore rules exclude `.env` files but allow `.env.example`. Removing a secret from the latest version does not remove it from earlier Git commits. If a credential was committed, revoke or rotate it and clean the repository history before publishing.

The application is intended for local development. Do not expose the API or dashboard to an untrusted network without adding appropriate authentication, access controls, and deployment hardening.

## Data and privacy

The default database is SQLite (`surveillance_incidents.db`) in the application directory. Videos, generated clips, and incident records may contain sensitive personal data. Use footage only when authorized, limit access to stored data, and remove local test data when it is no longer needed.

## API overview

The API includes endpoints for health, incident logging and retrieval, incident feedback, feedback statistics, camera calibration, and reviewed-sample export. See `/docs` while the backend is running for request schemas and the full endpoint list.

The backend defaults to SQLite. `DATABASE_URL` can be set to a compatible PostgreSQL URL for a separately configured database.

## Tests

From `version4_1`, run the standalone test scripts with the project environment active:

```bash
python tests/test_human_in_the_loop.py
python tests/test_backend.py
python tests/test_whatsapp_flow.py
```

Some tests exercise database and notification behavior; use a disposable local database and test credentials or mocks as appropriate.

## Project layout

```text
sentinel-ai-cctv/
├── README.md
├── .gitignore
└── version4_1/
    ├── app.py                 # Streamlit interface and video analysis flow
    ├── start_system.py        # Starts the API and Streamlit app
    ├── run.bat / run.sh       # Platform launchers
    ├── .env.example           # Safe configuration template
    ├── backend/               # FastAPI API, database, models, and migrations
    ├── components/            # Streamlit UI components
    ├── processors/            # Motion and anomaly scoring
    ├── services/              # Calibration, exports, and alert integrations
    ├── tests/                 # Test scripts
    └── utils/                 # Video, audio, visualization, and API helpers
```
