# AI Forex & Gold Trading Bot

This project is being developed as a semi-manual Forex and Gold signal
platform. It uses MT5 for market connectivity, deterministic Python analysis
and risk controls, independent Claude and GPT analysis, read-only MCP tools,
Telegram notifications, and Supabase PostgreSQL persistence.

Automatic order execution is not part of V1.

## Current status

Phase 15 adds a read-only Next.js dashboard. See
[`ARCHITECTURE.md`](ARCHITECTURE.md) and
[`DEVELOPMENT_ROADMAP.md`](DEVELOPMENT_ROADMAP.md) for the approved design and
phase gates.

## Local setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
python -m pytest
```

Run the API locally with:

```powershell
python -m uvicorn app.main:app --reload
```

Run the dashboard in a separate terminal:

```powershell
Set-Location dashboard
npm install
$env:BACKEND_API_URL="http://127.0.0.1:8000"
$env:DASHBOARD_READ_TOKEN="<same value as BOT_DASHBOARD_READ_TOKEN>"
npm run dev
```

The browser never receives database credentials or the backend read token;
the Next.js server calls the protected read-only API.
