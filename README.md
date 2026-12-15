# AI Forex & Gold Trading Bot

Semi-manual Forex and Gold (`XAU/USD`) trading signal platform built with FastAPI, SQLAlchemy, MetaTrader 5 market connectivity, dual-AI consensus (NVIDIA NIM), Telegram lifecycle notifications, Supabase PostgreSQL (RLS-hardened), and a read-only Next.js dashboard.

**Automatic order execution is strictly disabled** — the platform generates, validates, tracks, and notifies signals for human execution only.

## Architecture & Security Highlights

- **Deterministic Strategy + Dual-AI Consensus**: Multi-timeframe (`H1` / `M15`) technical and SMC analysis (`EMA_PULLBACK`, `BREAKOUT_RETEST`, `LIQUIDITY_SWEEP_MSS`) validated by two independent AI models under a strict fail-closed policy.
- **Risk Engine**: Enforces spread, risk-reward, simultaneous open trades, daily drawdown, consecutive-loss cooldown, commission/slippage sizing, and stale-data rejection.
- **Database Security (Supabase PostgreSQL)**: Row-Level Security (RLS) enabled on all tables, `anon` revoked, `authenticated` restricted to read-only public views and `auth.uid()`-isolated execution/outcome tables.
- **Observability**: `/health`, `/ready`, `/metrics` (Prometheus), `/api/dashboard/system/health`, and `X-Process-Time-Ms` latency headers. See [`docs/OPERATIONS_AND_MONITORING.md`](docs/OPERATIONS_AND_MONITORING.md).

## Local Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
python -m pytest
```

Apply database migrations:

```powershell
python -m alembic upgrade head
```

Run the API locally:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run the dashboard in a separate terminal:

```powershell
Set-Location dashboard
npm ci
$env:BACKEND_API_URL="http://127.0.0.1:8000"
$env:DASHBOARD_READ_TOKEN="<same value as BOT_DASHBOARD_READ_TOKEN>"
npm run build
npm run start
```

The browser never receives database credentials or the backend read token; the Next.js BFF proxies only allowlisted read-only endpoints.

The Telegram settings and test actions require a separate `BOT_DASHBOARD_ADMIN_TOKEN` in the backend `.env`. Use a random value of at least 16 characters distinct from the read token. Enter it in the Notifications panel when administering Telegram. The Telegram read views continue to use `DASHBOARD_READ_TOKEN`.

The dashboard converts simulated results from R to USD using `BOT_SIMULATION_CAPITAL_USD` and `BOT_SIMULATION_RISK_FRACTION`. Risk exposure and loss limits use actual trades. The daily allocation budget counts signals persisted with a status other than `REJECTED`.
