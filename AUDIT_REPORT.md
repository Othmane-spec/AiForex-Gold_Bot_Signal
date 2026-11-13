# Comprehensive Technical & Functional Audit Report
**Project:** AI-Powered Forex & Gold Trading Signal Bot  
**Auditor Role:** Senior Python Engineer, Quantitative Trading Systems Auditor & QA Specialist  
**Audit Date:** November 2026  
**Final Readiness Classification:** **NOT READY**

---

## 1. Executive Summary

A comprehensive architectural, mathematical, security, and functional audit was performed on the AI-Powered Forex and Gold Trading Signal Bot. The codebase was inspected statically across all modules (`app/`, `tests/`, `migrations/`, `ops/`, `docs/`) without modifying existing application or test files.

### Core Audit Verdict: **NOT READY**
While the repository demonstrates good software craftsmanship in isolated domain units (strict typing, Pydantic schemas, Decimal financial arithmetic, and clear separation of concerns in some modules), the system is **not currently capable of performing paper trading or live signal generation**.

The primary blockers are:
1. **Critical Architectural Disconnection:** There is **no runtime signal generation worker or service**. `MarketDataProcess` collects candles into PostgreSQL, and `TelegramRunner` waits for button callbacks on existing signals, but the pipeline connecting market data collection -> indicator calculation -> strategy evaluation -> dual AI consensus -> risk validation -> Telegram notification is **never invoked or scheduled in production**.
2. **Fatal AI Provider Name Collision:** In `app/ai/orchestrator.py` and `app/ai/provider_manager.py`, providers are keyed by `provider.name`. When using the two specified NVIDIA NIM models (Analyst A: Mistral Large 4, Analyst B: Nemotron 3.5 Super VL), both share `name = "nvidia"`. As a result, the dictionary comprehension overwrites Analyst A with Analyst B, running only Analyst B and completely breaking independent dual-analyst consensus.
3. **Market Data Weekend / Rollover Crash:** `DataValidator.validate_gaps()` strictly requires consecutive candles without gap tolerance for Forex/Gold weekend closures (Friday 21:00 UTC to Sunday 22:00 UTC) or Gold daily maintenance rollover breaks (1h daily). Consequently, every Monday morning (and daily on Gold), candle collection will crash with `MarketDataGapError`.
4. **Database Connection Pool Exhaustion:** `app/database/session.py` creates a brand new SQLAlchemy `Engine` and connection pool on every invocation of `session_scope()`. None of these engines are disposed, which will rapidly exhaust available database connection slots on Supabase PostgreSQL.
5. **Prompt Schema Absence:** `PromptManager` sends a minimal prompt without providing the JSON schema or describing the 13 required fields of `AIResponseSchema`. Any external LLM will generate unstructured or schema-mismatched JSON, failing response validation 100% of the time.
6. **Missing Specified Core Infrastructure:** Neither **Redis**, **Celery**, nor **VectorBT** is present in the codebase or listed in `pyproject.toml`, despite being explicitly mandated in the project context and technical specifications.

---

## 2. Project Architecture Assessment

### 2.1 Component Separation and Boundaries
- **Market Data Layer (`app/market_data/`):** Contains MT5 connector protocol, candle collection, symbol mapping, and validation. Isolation behind `MT5Gateway` protocol is clean, but MT5 error recovery, timezone normalization, and symbol selection in MT5 MarketWatch are incomplete.
- **Analysis Layer (`app/analysis/`):** Computes indicators (EMA, RSI, MACD, ATR, ADX, Bollinger Bands) and market structure (swing points, BOS, CHoCH, liquidity sweeps). Calculations are strictly causal, but `confirmed_swings` contains an asymmetrical window calculation bug.
- **Strategy Layer (`app/strategies/`):** Contains `TrendPullbackStrategy`. Precondition checks fail closed. However, entry price is set to the mid-market price `(bid + ask) / 2` with redundant ternary branches, and pullback/confirmation logic relies on uncalculated boolean inputs.
- **AI Intelligence Layer (`app/ai/`):** Multi-provider abstraction (`OpenAICompatibleProvider`, `NvidiaProvider`, `ClaudeClient`, `GPTClient`, `GeminiClient`). Orchestrator implements bounded retries and timeouts, but suffers from provider name collisions, single fallback reuse violating independence, and prompts lacking schema definitions.
- **Risk Engine Layer (`app/risk/`):** Deterministic authority using Python `Decimal`. Effectively validates direction, equity, drawdown, position bounds, and stop distances. Does not incorporate spread, slippage, or commission into monetary risk sizing.
- **Signal & Telegram Layer (`app/signals/`, `app/telegram/`):** State machine enforces transitions (`CANDIDATE` -> `VALIDATED` -> `SENT` -> `ACCEPTED` -> `EXECUTION_CONFIRMED` -> `CLOSED`). Telegram commands enforce user ID authorization. However, signal delivery notification service is never hooked up to Telegram runner and lacks retry/rate-limit error handling.
- **Persistence Layer (`app/database/`):** 14 tables declared with Alembic migrations. Uses exact `Numeric(24, 10)` for financial data. Suffers from engine connection leakage.

---

## 3. Detailed Component Audit

| Component | Status | Key Findings |
| :--- | :--- | :--- |
| **MT5 Connectivity** | **NEEDS WORK** | Re-initializes on every call; assumes broker timestamps are UTC; does not call `symbol_select(symbol, True)`. |
| **Market Data Validator** | **DEFECTIVE** | `validate_gaps` rejects normal weekend and daily rollover market closes, crashing collection every Monday. |
| **Technical Indicators** | **MOSTLY COMPLIANT** | Math is causal and reproducible. First 200 bars properly handled. `confirmed_swings` has window calculation bug. |
| **Trading Strategy** | **DEFECTIVE** | Mid-price entry distorts real risk/reward; pullback and candle confirmation are stub booleans; no session filter. |
| **AI Orchestration** | **CRITICAL DEFECT** | `provider.name` collision collapses NVIDIA models; same fallback reused twice; prompt omits schema. |
| **Risk Engine** | **PASS WITH OBSERVATIONS** | Deterministic, fail-closed, solid lot sizing. Excludes spread/commission from position risk calculation. |
| **Signal Lifecycle & Telegram** | **INCOMPLETE** | Lifecycle state machine is sound. Notification delivery is unhandled, uncalled, and lacks retry/logging. |
| **Database & Migrations** | **CRITICAL DEFECT** | `create_engine` called on every session, leaking connections. SQLite tests mask Postgres dialect differences. |
| **Backtesting Engine** | **NON-COMPLIANT** | VectorBT missing. Iterative engine does not enforce simultaneous trade limits or dynamic equity sizing. |
| **Security & Safety** | **COMPLIANT ON ORDER_SEND** | Zero automatic execution code. Log formatter fails to scrub secrets from stack traces. |
| **Celery & Redis** | **MISSING** | Mandated by spec, but completely absent from repo and dependencies. |

---

## 4. Confirmed Bugs Summary

1. **BUG-01 (CRITICAL):** AI Orchestrator & Provider Manager `provider.name` dictionary collision collapses multiple models from the same vendor (Analyst A and Analyst B on NVIDIA NIM).
2. **BUG-02 (CRITICAL):** `session_scope` in `app/database/session.py` instantiates an undisposed `create_engine` on every transaction, causing fatal connection leakage.
3. **BUG-03 (HIGH):** `DataValidator.validate_gaps` does not handle market closures, causing fatal `MarketDataGapError` every weekend and daily session break.
4. **BUG-04 (HIGH):** `confirmed_swings` in `app/analysis/market_structure.py` incorrectly uses `right` for high window and `left` for low window, breaking asymmetrical window calculations.
5. **BUG-05 (HIGH):** `TrendPullbackStrategy._build_decision` sets `entry_min` and `entry_max` with identical ternary conditions and sets `entry` to mid-price `(bid + ask) / 2`, violating realistic order fill prices and degrading real Risk/Reward below 1:2.
6. **BUG-06 (HIGH):** `PromptManager.build()` does not supply the JSON schema to the AI model, guaranteeing validation failure on external LLMs.
7. **BUG-07 (MEDIUM):** Fallback Manager reuses the same fallback provider for both Analyst A and Analyst B, violating the independent two-analyst mandate during primary outages.
8. **BUG-08 (MEDIUM):** `MarketDataScheduler` uses a strict `now.second < 2` window, causing missed candle collection if loop sleep or task latency exceeds 2 seconds.

---

## 5. Architectural Gaps & Missing Implementations

1. **Missing End-to-End Execution Pipeline:** There is no service or worker that fetches new candles, evaluates indicators, triggers strategy, runs AI consensus, assesses risk, stores the signal, and sends a Telegram message.
2. **Missing Mandated Dependencies:** Celery, Redis, and VectorBT are completely missing from `pyproject.toml` and application code.
3. **Missing Automated Pullback & Candlestick Confirmation:** `m15_pullback`, `bullish_confirmation`, and `bearish_confirmation` are uncalculated stub arguments in `SignalPipelineInput`.
4. **Missing News Integration:** `news_status` is a stub string check; no economic calendar or news filter service exists.
5. **Missing Trading Session Filter:** No filter exists to restrict trading to London/New York overlap or prevent low-liquidity Asian session trades on Gold.
6. **Missing Telegram Sender Error & Retry Handler:** `SignalNotificationService` has no retry, timeout, or failure logging.

---

## 6. Recommendations & Prioritized Roadmap

See `BUGS_AND_RISKS.md` for full defect reproduction steps and `DEVELOPMENT_ROADMAP.md` updates for the approved resolution order.

### Stage Priority:
- **Priority 1 (Blockers):** Fix AI provider collision, DB engine connection leak, and weekend gap validation.
- **Priority 2 (Core Strategy & AI):** Add schema to PromptManager, fix entry price / spread math in strategy, implement real pullback/confirmation indicator logic.
- **Priority 3 (End-to-End Wiring):** Create unified `SignalOrchestratorService` that triggers on closed candles and dispatches to Telegram.
- **Priority 4 (Infrastructure & Testing):** Add Redis/Celery if distributed execution is required, add comprehensive mocked MT5 and AI provider tests, test against PostgreSQL.
