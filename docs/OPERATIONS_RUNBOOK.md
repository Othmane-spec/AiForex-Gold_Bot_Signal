# Operations Runbook

## Safety boundary

V1 is semi-manual. The system never calls MT5 `order_send()` and never treats
Telegram acceptance as execution. A missing market-data dependency, failed AI
provider, stale price, or failed Risk Engine check must result in no validated
signal.

## Startup checks

1. Create a local `.env` from `.env.example`; never commit it.
2. Confirm the Supabase PostgreSQL URL is available only to the backend.
3. Confirm the MT5 terminal is installed, connected, and mapped symbols are
   explicit for the broker.
4. Run migrations with `python -m alembic upgrade head`.
5. Run `python -m pytest`, `python -m ruff check .`, and
   `python -m mypy app --python-version 3.14`.
6. Check `/health` and `/ready` before enabling scheduled jobs. `/ready` must
   return HTTP 200; otherwise keep signal generation disabled.

## Observability endpoints

- `GET /health` is a liveness check and must not require external services.
- `GET /ready` performs a database `SELECT 1` check and returns HTTP 503 when
  the database is unavailable or not configured.
- `GET /metrics` exposes Prometheus metrics. Restrict this endpoint to the
  internal monitoring network; it must not be published publicly.
- Prometheus and alert rules are in
  [`ops/monitoring/`](../ops/monitoring/). The readiness target uses the
  Prometheus Blackbox Exporter on `127.0.0.1:9115`; keep both monitoring
  components on the private network.
- Import
  [`grafana-dashboard.json`](../ops/monitoring/grafana-dashboard.json) into
  Grafana and bind its Prometheus datasource to `${DS_PROMETHEUS}`.

## MCP service

The MCP boundary exposes read-only tools only. Authenticate the caller before
constructing the `ReadOnlyMCPFacade` with `BearerTokenAuthorizer`, configure
only the required `read:*` scopes, and connect an approved audit sink.
Transport exposure must remain on the private network; never expose the MCP
server or bearer token on a public interface.

## Market-data worker

Register the Windows Task Scheduler entries from an elevated PowerShell:

```powershell
.\ops\windows\register-supervised-tasks.ps1 `
  -ProjectRoot "C:\path\to\AiForex&Gold_Bot_Signal" `
  -PythonExecutable "C:\path\to\python.exe"
```

The script registers separate `AiForexGold-MT5-Worker` and
`AiForexGold-Telegram` tasks with restart-on-failure and `IgnoreNew`
multi-instance policy. Configure the task Run As identity to the Windows user
that owns the MT5 terminal and has access to `.env`. Verify that only one task
pair is registered for the account.

To run the worker manually:

```powershell
python -m app.market_data.runner
```

The worker handles `SIGINT`/`SIGTERM`, keeps M15 and H1 jobs on UTC
boundaries, uses bounded collection transactions, and closes the MT5 terminal
on shutdown. Use a Windows Service, Task Scheduler, NSSM, or an equivalent
process supervisor to restart it after an unexpected exit. Do not run more than
one worker for the same database and broker account.

## Telegram service

Install the optional Telegram dependency and start the database-backed runner:

```powershell
python -m pip install -e ".[telegram]"
python -m app.telegram.runner
```

`app.telegram.runner` opens one database transaction per lifecycle callback.
`create_telegram_application` registers `/start`, `/status`, `/help`, and
authorized `signal:` callbacks. `run_telegram_polling` is the supervised
entry point, and
the bot never calls MT5 order execution; `confirm_execution` only records a
manual user report.

The `report_closed` button starts a two-step closure report. Reply with four
space-separated values:

```text
exit_price pnl r_multiple label
```

For example: `2010 50 2 WIN`. The values are validated before the lifecycle
store records the `CLOSED` transition.

Before enabling lifecycle callbacks, apply the latest migration:

```powershell
python -m alembic upgrade head
```

## Incident response

### MT5 or stale-data failure

- Stop signal generation.
- Preserve the failure event and last known freshness metrics.
- Do not substitute synthetic or stale market data.
- Restore the terminal connection and verify fresh completed candles before
  resuming.

### AI provider failure

- Keep the candidate unvalidated.
- Inspect provider timeout/error metrics without logging credentials.
- Resume only after bounded timeout/retry behavior is healthy.

### Risk or database failure

- Fail closed and do not send a validated signal.
- Preserve the error and transaction context.
- Verify database connectivity and migration state before retrying.

### Telegram failure

- Keep the signal state durable and distinguish unsent from sent.
- Retry through the notification policy; do not duplicate lifecycle actions.

## Data and recovery

- PostgreSQL/Supabase is the source of truth.
- Redis/cache contents may be discarded and rebuilt.
- Create scheduled custom-format backups with
  [`backup.ps1`](../ops/postgres/backup.ps1), storing them outside the
  application directory:

  ```powershell
  .\ops\postgres\backup.ps1 `
    -DatabaseUrl $env:BOT_DATABASE_URL `
    -BackupDirectory "D:\private-backups\ai-forex-gold" `
    -RetentionDays 30
  ```

- Test every backup in an isolated PostgreSQL database with
  [`restore.ps1`](../ops/postgres/restore.ps1), then run
  `python -m alembic upgrade head` and the `/ready` check. Never restore over
  production during a drill.
- Configure the provider's encrypted backup/PITR facility in addition to the
  local dump schedule. Record backup timestamp, restore timestamp, database
  target, and migration revision in the change record.
- Rotate API, MT5, database, dashboard, and Telegram secrets in the external
  deployment secret manager. Update the process environment, restart the
  supervised workers, verify `/ready` and Telegram `getMe`, then revoke the
  old credentials. Never put secret values in scripts, logs, metrics, backup
  filenames, or incident reports.

## Verification commands

```powershell
python -m pytest
python -m ruff check .
python -m mypy app --python-version 3.14
```

These commands validate the local codebase; they do not prove live MT5,
Supabase, AI, Telegram, or MCP connectivity.

The same Python checks and the dashboard production build run automatically in
GitHub Actions on pushes and pull requests. CI does not contain or require
provider credentials.
