# Security & Operational Safety Audit Report

**Project:** AI-Powered Forex & Gold Trading Signal Bot  
**Audit Date:** November 2026  
**Auditor:** Quantitative Trading Systems Auditor & Security Specialist  

---

## 1. Executive Security Summary

The codebase was audited against critical financial software security standards:
- Prevention of unauthorized or automated order execution.
- Credential and secret management.
- Injection vulnerabilities (SQL, command, deserialization).
- API authentication and authorization controls.
- Information leakage and logging.

### Key Finding on Trading Safety:
**The codebase is strictly non-executing.** An exhaustive static search across the entire repository confirmed that **no real order placement mechanism exists**. There is zero usage of `mt5.order_send()`, `order_check()`, or any automated trade execution pathway.

---

## 2. Order Execution Surface Audit

A regex and symbol search was executed across all `.py` files in `app/`, `tests/`, and root scripts for dangerous trading execution keywords:

| Search Pattern | Occurrences in Source Code | Assessment |
| :--- | :---: | :--- |
| `order_send` | 0 | **CLEAN.** No MT5 order placement function is imported or called anywhere. |
| `order_check` | 0 | **CLEAN.** No margin pre-check or broker order check is called. |
| `auto_execute` | 0 | **CLEAN.** No automated trade routine exists. |
| `execute_trade` | 0 | **CLEAN.** No execution abstraction exists. |
| `broker_order` | 0 | **CLEAN.** No broker order models exist. |
| `ENABLE_AUTO_EXECUTION` | 2 | Defined only in `app/config.py` (lines 89, 92) and `.env.example`. **Never referenced or used in any application logic.** |

### Analysis of `enable_auto_execution` in Settings:
`app/config.py` defines:
```python
enable_auto_execution: bool = Field(
    default=False,
    validation_alias=AliasChoices(
        "ENABLE_AUTO_EXECUTION", "BOT_ENABLE_AUTO_EXECUTION"
    ),
)
```
- **Finding:** While default is `False` and it is never connected to any execution code, retaining this setting creates an ambiguous surface and might mislead an operator into thinking auto-execution can be toggled via environment variables.
- **Recommendation:** Remove `enable_auto_execution` from `Settings` and `.env.example` entirely to enforce the architectural principle that V1 is strictly a manual signal service.

---

## 3. Secret Management & Credential Exposure

### 3.1 Git Tracking & Environment Files
- `.env` is listed on line 1 of `.gitignore`.
- `.env.example` contains safe dummy placeholders with no credentials.
- Verification confirmed that no live API keys, broker passwords, or Telegram tokens are committed in git-tracked files.

### 3.2 Secret Types in Code
- API keys, database credentials, and Telegram tokens use Pydantic `SecretStr` across `app/config.py`.
- `AIOrchestrator` and `PromptManager` explicitly sanitize prompts: market context serialized into prompts does not include credentials, passwords, or connection strings.

### 3.3 Logging Leakage Risk (MEDIUM SEVERITY)
- **File:** `app/logging_config.py` (`JsonFormatter`)
- **Vulnerability:** `JsonFormatter` formats `record.getMessage()` and `self.formatException(record.exc_info)` directly into structured JSON.
- **Evidence:** If an unhandled database connection exception occurs (e.g. from SQLAlchemy `create_engine` or `connection.execute`), the exception string may contain the complete database connection URI, including plaintext PostgreSQL passwords (`postgresql://user:PASSWORD@host/db`).
- **Correction:** Implement an explicit sanitization filter in `JsonFormatter` that scrubs URL credentials, `Bearer` tokens, and known secret patterns using regular expressions before writing to stdout.

---

## 4. API & Interface Security

### 4.1 Dashboard API (`app/api/dashboard.py`)
- **Authentication:** All `/api/dashboard/*` routes require a `Bearer` token validated using `secrets.compare_digest` to prevent timing attacks.
- **Data Sanitization:** The `DashboardSignal` schema exposes only business levels (`entry_min`, `entry_max`, `stop_loss`, `take_profit`, `status`), excluding all broker account numbers, raw provider prompts, and internal API keys.
- **Rate Limiting:** Currently missing at the FastAPI route level. A public-facing deployment should add rate-limiting middleware (e.g. `slowapi`).

### 4.2 Telegram Bot Interface (`app/telegram/`)
- **User Authorization:** `TelegramAuthorization` checks incoming user IDs against a strictly configured whitelist (`telegram_allowed_user_ids`).
- **Callback Tampering:** Callback data formats (`signal:<uuid>:<action>`) validate UUID syntax and allowed action names (`accept`, `reject`, `confirm_execution`, `report_closed`).
- **Operational Safety:** `/start`, `/help`, and `/status` provide basic status information without revealing credentials, active account balances, or server topology.

### 4.3 MCP Service Boundary (`app/mcp_server/`)
- **Tool Scopes:** All exposed MCP tools (`get_market_data`, `get_current_price`, `get_indicators`, `get_market_structure`, `get_signal_history`, `get_trade_performance`, `get_risk_status`, `get_strategy_stats`) are strictly **read-only**.
- **Execution Exposure:** No tool exists to place orders, execute trades, modify risk parameters, or update database records.
- **SQL Injection:** MCP facade delegates to typed repository methods; no raw SQL execution is permitted.

---

## 5. Database Security & Injection Analysis

### 5.1 SQL Injection
- Database queries use SQLAlchemy 2.0 type-safe expressions (`select()`, `session.get()`).
- No raw SQL concatenation (`text(f"...")`) or unsanitized user inputs were detected.
- All database IDs use UUIDs (`uuid_column()`).

### 5.2 Deserialization & Data Integrity
- JSON columns in PostgreSQL use `StructuredJSON` (mapped to `JSONB` on Postgres).
- Data models enforce foreign key relationships (`symbols.id`, `strategies.id`, `signals.id`, `user_executions.id`).
- Unique constraints prevent duplicate candles (`(symbol_id, timeframe, open_time)`) and duplicate signals (`idempotency_key`).

### 5.3 Row-Level Security (RLS)
- Migration `9f2d1e4a6b7c_phase2_security_and_audit.py` enables PostgreSQL Row-Level Security (RLS) on all tables.
- Read access is granted to `authenticated` users, while write privileges are restricted exclusively to `service_role`.
- Browser clients in the Next.js dashboard never communicate directly with Supabase, preventing credential leakage to the frontend.

---

## 6. Dependency Vulnerability & Code Execution Risks

- **Unsafe Shell Calls:** No `subprocess.run()`, `os.system()`, `eval()`, or `pickle.loads()` calls exist in application code.
- **Dependency Hygiene:** `pyproject.toml` pins dependencies within compatible version ranges.
- **Security Posture Verdict:** **STRONG ON EXECUTION SAFETY AND ACCESS CONTROLS; NEEDS SECRETS REDACTION IN STRUCTURED LOGS.**
