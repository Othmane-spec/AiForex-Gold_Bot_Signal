# Automated Test Coverage & Gap Analysis Report

**Project:** AI-Powered Forex & Gold Trading Signal Bot  
**Audit Date:** November 2026  
**Auditor:** Senior QA Specialist & Quantitative Trading Systems Auditor  

---

## 1. Existing Test Suite Inventory

The existing automated test suite consists of 20 test files in `tests/unit/`:

| Test Module | Primary Subject | Test Cases Count | Status | Key Gaps |
| :--- | :--- | :---: | :---: | :--- |
| `test_ai.py` | AI Orchestrator, GeminiClient | 5 | **PARTIAL** | Only uses `FakeProvider`; `NvidiaProvider` is never tested; identical vendor name collision is untested. |
| `test_analysis.py` | Indicators & Market Structure | 7 | **PASS** | Validates causality and monotonicity; does not test asymmetric swing window parameter variations. |
| `test_backtesting.py` | BacktestEngine & Splits | 5 | **PARTIAL** | Does not test multi-instrument runs, simultaneous trade caps, or gap-down slippage. |
| `test_config.py` | Settings & Environment | 4 | **PASS** | Validates log level, symbol pairs, environment parsing. |
| `test_consensus.py` | ConsensusEngine & Persistence | 5 | **PARTIAL** | Only tests disparate provider names (`anthropic` vs `openai`); untested with dual NVIDIA models. |
| `test_dashboard_api.py` | Dashboard FastAPI Endpoints | 2 | **INCOMPLETE** | Only tests 401 Unauthorized; 200 OK signal pagination is completely untested. |
| `test_database.py` | SQLAlchemy Models & Repositories | 6 | **PASS (SQLite)** | Tests execute on in-memory SQLite; Supabase/PostgreSQL dialect and RLS are untested. |
| `test_deterministic_pipeline.py` | Pipeline ordering | 2 | **PASS** | Tests synthetic pipeline flow; pipeline is never wired in production. |
| `test_health.py` | Readiness checks | 4 | **PASS** | Mocks DB check; verifies disposal. |
| `test_learning.py` | Datasets & Model Registry | 6 | **PASS** | Tests sorting, labeling, drift, approval gates. |
| `test_lifecycle.py` | Signal State Transitions | 7 | **PASS** | Tests state machine validity and actor authorizations. |
| `test_market_data.py` | CandleCollector & Validator | 6 | **PARTIAL** | Tests simple gaps; does not test weekend gaps or MT5 broker timezone offsets. |
| `test_market_data_runner.py` | MarketDataProcess execution | 3 | **PASS (Mock)** | Mocks gateway and repository. |
| `test_market_data_scheduler.py` | Scheduler boundary polling | 3 | **PASS** | Tests exact boundary; does not test clock jitter or missed boundaries. |
| `test_mcp.py` | Read-only MCP tools | 6 | **PASS** | Verifies tool schemas and read-only delegation. |
| `test_monitoring.py` | Metrics & Alerts | 4 | **PASS** | Verifies Prometheus counter/gauge updates. |
| `test_risk.py` | RiskEngine & Position Sizing | 6 | **PASS** | Tests limits, direction, lot bounds. Does not test spread/commission inclusion. |
| `test_signal_lifecycle_repository.py` | DB Lifecycle persistence | 3 | **PASS** | Verifies atomic status persistence. |
| `test_strategy.py` | TrendPullbackStrategy | 6 | **PASS** | Tests setup conditions. Does not test execution entry at Ask or spread impact. |
| `test_telegram.py` | Telegram Bot & Callbacks | 8 | **PASS (Mock)** | Tests message formatting, button authorization, and callback handling. |

---

## 2. Identified Test Gaps & Missing Test Categories

### Gap 1: MT5 Integration Tests (Mocked)
- **Status:** **MISSING**
- **Deficiency:** `MetaTrader5Connector` in `app/market_data/mt5_connector.py` has zero automated tests. None of its methods (`ensure_connected`, `get_rates`, `get_ticks`, `get_tick`, `get_symbol_specification`, `get_account_snapshot`, `shutdown`) are tested against a mocked `MetaTrader5` vendor module.
- **Required Tests:**
  - Mock `MetaTrader5.initialize()` returning `False` and verify `MT5ConnectionError`.
  - Mock `MetaTrader5.copy_rates_range` returning empty / `None`.
  - Verify broker symbol suffix resolution (`XAUUSDm`, `GOLD`, `EURUSDm`).
  - Verify symbol selection via `MetaTrader5.symbol_select`.

### Gap 2: AI Provider & Dual-Model Collision Tests
- **Status:** **MISSING**
- **Deficiency:** `test_ai.py` and `test_consensus.py` test providers with names `"anthropic"` and `"openai"`. Neither test exercises two providers with the name `"nvidia"` (Mistral Large 4 and Nemotron 3.5 Super VL).
- **Required Tests:**
  - Test `AIOrchestrator` with two providers where `provider.name == "nvidia"`. Verify both execute and return independent results without dictionary key overwriting.
  - Test `NvidiaProvider` network timeout, rate-limiting (429), and malformed JSON handling using mocked HTTP responses.
  - Test `PromptManager` output contains complete JSON schema definitions.

### Gap 3: Market Data Gap Validation & Weekend Handling Tests
- **Status:** **MISSING**
- **Deficiency:** `test_market_data.py` only tests artificial 15-minute gaps. There is no test providing realistic Friday 21:00 to Sunday 22:00 candle sequences.
- **Required Tests:**
  - Provide a 200-candle sequence crossing Friday market close to Sunday open. Verify `validate_gaps` passes without raising `MarketDataGapError`.
  - Provide daily 1-hour rollover breaks for Gold. Verify `validate_gaps` recognizes standard maintenance windows.

### Gap 4: Database Connection Leak & PostgreSQL Tests
- **Status:** **MISSING**
- **Deficiency:** All tests run on SQLite. SQLite in-memory connections do not simulate PostgreSQL connection slot limits.
- **Required Tests:**
  - Assert that calling `session_scope()` multiple times reuses the same underlying `Engine` instance and does not create new connection pools.
  - Test PostgreSQL `JSONB` operations and Row-Level Security (RLS) policies against a real or containerized PostgreSQL instance.

### Gap 5: End-to-End Orchestration & Signal Dispatch Tests
- **Status:** **MISSING**
- **Deficiency:** No test verifies the end-to-end path from completed candle arrival to Telegram message delivery.
- **Required Tests:**
  - Test a full closed-candle trigger producing an H1 + M15 setup, feeding the AI orchestrator, passing the risk engine, persisting to DB, and asserting that `TelegramSender.send_message` was called with the validated signal and action buttons.

---

## 3. Blocked & Untested Components

Under Critical Rule 13 ("If a component cannot be tested because credentials, market data or external services are unavailable, explicitly mark it BLOCKED or NOT TESTED"):

| Component | Status | Blocker Description |
| :--- | :---: | :--- |
| **Live MT5 Terminal Connectivity** | **BLOCKED** | Requires a running Windows MT5 terminal with an active broker account. |
| **Live NVIDIA NIM API Integration** | **BLOCKED** | Requires a valid `NVIDIA_API_KEY` with NIM credit quota for Mistral Large 4 & Nemotron. |
| **Live OpenAI Fallback Integration** | **BLOCKED** | Requires a valid `OPENAI_API_KEY`. |
| **Live Telegram Bot Delivery** | **BLOCKED** | Requires a real `BOT_TELEGRAM_BOT_TOKEN` and configured `TELEGRAM_ALLOWED_USER_IDS`. |
| **Live Supabase PostgreSQL Database** | **BLOCKED** | Requires network access and valid `BOT_DATABASE_URL` with active Supabase credentials. |
| **Real Broker Suffix Autodiscovery** | **NOT TESTED** | Symbol mapper requires explicit config; cannot dynamically probe live broker symbol tree without active MT5 terminal. |
| **Live Economic News Calendar** | **NOT TESTED** | No news provider is integrated in code; news checks remain stubbed. |

---

## 4. Test Execution Strategy & Recommendations

1. **Deterministic Mocking:** Implement unified mock fixtures for:
   - `MockMT5Gateway`: Returns synthetic closed candles, ticks, and broker specifications without requiring the `MetaTrader5` package or terminal.
   - `MockAIProvider`: Simulates prompt reception, latency, schema-validated responses, rate-limiting, and error codes.
   - `MockTelegramSender`: Records delivered signals, text formatting, and inline keyboard buttons.
2. **Pytest Coverage Target:** Achieve >90% branch coverage across `app/risk/`, `app/strategies/`, `app/ai/`, and `app/market_data/`.
3. **CI Pipeline Integration:** Update `.github/workflows/ci.yml` to run the full test suite with all optional dependencies mocked and strict mypy verification.
