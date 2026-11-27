# Operations, Security & Monitoring Guide

## 1. Security Invariants

- **No Auto-Execution**: `BOT_ENABLE_AUTO_EXECUTION` is rejected by `Settings` validation and enforced by `tests/unit/test_security_execution_invariants.py`.
- **Fail-Closed AI & Risk**: Mandatory AI validation failures, provider timeouts, malformed JSON, or stale market ticks result in `REJECTED` / `RISK_REJECTED` signals with zero Telegram dispatches.
- **Log Redaction**: `app/logging_config.py` (`RedactingFilter`) masks Telegram bot tokens, PostgreSQL URLs, Bearer headers, and API keys (`nvapi-`, `sk-`, `AIza`) before writing to stdout, `logs/bot.log`, or `/api/dashboard/logs`.
- **Database Hardening**: Migration `h1c2d3e4f5a6` enables RLS across all tables, revokes `anon` access, and isolates `user_executions` / `trade_outcomes` by JWT `sub`.

## 2. Operational Endpoints

| Endpoint | Auth | Purpose |
| --- | --- | --- |
| `GET /health` | Public | Liveness probe (`status`, `environment`) |
| `GET /ready` | Public | Database readiness probe (`200` / `503`) |
| `GET /metrics` | Public | Prometheus metrics exposition |
| `GET /api/dashboard/system/health` | Bearer | Aggregated DB, MT5 freshness, AI runs (24h), and Telegram lifecycle health |

## 3. Prometheus Metrics Reference

- `http_request_duration_seconds` (`method`, `path`, `status_code`): FastAPI HTTP latency histogram (also returned as `X-Process-Time-Ms` header).
- `trading_signal_decisions_total` (`decision`): Signal decisions by outcome.
- `trading_signal_lifecycle_events_total` (`event_type`): `TRADE_LIVE`, `TRADE_PROGRESS`, `TRADE_COMPLETED`.
- `trading_ai_provider_failures_total` (`provider`): AI provider errors/timeouts.
- `trading_ai_provider_latency_seconds` (`provider`, `model`): AI provider inference latency.
- `trading_market_data_age_seconds` (`symbol`, `timeframe`): Age of latest validated market data.
- `trading_mt5_collection_errors_total` (`component`): MT5 connectivity/collection errors.
- `trading_risk_rejections_total` (`reason`): Risk Engine rejections.
- `trading_job_duration_seconds` (`job`): Background job duration.

## 4. Verification & CI/CD

GitHub Actions (`.github/workflows/ci.yml`) runs on Python `3.11`, `3.12`, and `3.14` plus Node `22`:
- `python -m pytest`
- `python -m ruff check app tests migrations`
- `python -m mypy app`
- `cd dashboard && npm ci && npm run build`
