# Development Roadmap — document historique

> **Obsolète depuis le 26 novembre 2026.** Ce document décrit l'état initial du
> projet et ne reflète plus l'implémentation actuelle. Pour le plan d'action
> maintenu, consulter [`docs/PLAN_AMELIORATION_PROJET.md`](docs/PLAN_AMELIORATION_PROJET.md).
> Les phases ci-dessous sont conservées uniquement comme historique.

## Status and source of truth

This roadmap is the Phase 0 delivery plan for the system specified in
[`docs/TECHNICAL_SPECIFICATION.md`](docs/TECHNICAL_SPECIFICATION.md). It is
sequenced to keep deterministic safety controls ahead of AI, notifications,
learning, and production concerns.

The current workspace contains only the specification and reference diagrams.
No phase below should be treated as implemented until its acceptance criteria
are demonstrated by code, tests, and documented verification.

## Phase 0 — Inspection and architecture (current)

### Scope

- Inspect the workspace.
- Read the complete technical specification.
- Establish boundaries, data flow, safety rules, and decision gates.
- Produce `ARCHITECTURE.md` and this roadmap.

### Acceptance criteria

- Workspace contents and missing implementation surfaces are recorded.
- Architecture includes MT5, market data validation, analysis, strategy,
  independent Claude/GPT analysis, consensus, deterministic risk, Supabase,
  Telegram, MCP, manual execution tracking, backtesting, and learning.
- V1 order execution is excluded.
- Gaps are explicitly documented rather than guessed.
- No application code is added.

### Gate

User approval of the architecture, roadmap, and unresolved decisions before
Phase 1.

## Phase 1 — Project setup and configuration

### Deliverables

- Python package layout and import boundaries.
- `pyproject.toml` with pinned/compatible dependency policy.
- Configuration models and safe environment loading.
- `.env.example` and `.gitignore`.
- FastAPI application skeleton and health endpoint.
- Structured logging, error model, and test harness.
- Initial CI checks for formatting, linting, typing, and pytest.

### Safety and tests

- Missing required configuration fails clearly at startup or feature boundary.
- Secrets never appear in logs or source.
- Configuration validation tests and application health tests pass.

### Gate

Reproducible local setup and a green baseline test/lint/type-check command.

## Phase 2 — Supabase and database models

### Deliverables

- SQLAlchemy models for all specified tables.
- Alembic migration baseline and migration workflow.
- Session/transaction management and repositories.
- UUID, foreign-key, unique-index, timestamp, decimal, and JSONB decisions.
- Initial RLS and privileged-write policy.
- Audit/event persistence conventions.

### Safety and tests

- Migration up/down or rollback strategy is verified.
- Financial values preserve required precision.
- Repository tests cover transaction boundaries, uniqueness, and UTC handling.
- Browser credentials cannot perform privileged writes.

### Gate

Schema and repository acceptance tests pass against a disposable or approved
PostgreSQL/Supabase environment.

## Phase 3 — MT5 integration and market data

### Deliverables

- MT5 adapter and connection lifecycle.
- Broker symbol mapping configuration.
- Candle/tick collectors for M15 and H1.
- Account and symbol-specification snapshots.
- Data validation and repository integration.
- Job scheduling, locks, retries, and freshness monitoring.

### Safety and tests

- Unit tests use explicit MT5 adapter fakes; no fake data is presented as live.
- Incomplete candles are excluded.
- Gaps, duplicates, stale data, invalid OHLC, and connection failures fail
  closed and are observable.
- Broker-specific volume/tick metadata is captured for downstream risk.

### Gate

Recorded validated market data from a connected terminal, plus deterministic
failure tests when the terminal or data is unavailable.

## Phase 4 — Technical indicators and market structure

### Deliverables

- EMA, RSI, MACD, ATR, ADX, and Bollinger Bands.
- Swing points, BOS, CHoCH, support/resistance, and liquidity sweeps.
- H1/M15 multi-timeframe analysis.
- Versioned calculation configuration.

### Safety and tests

- Known-dataset indicator tests with independently calculated expected values.
- Boundary, insufficient-history, missing-row, and timezone tests.
- Explicit proof that calculations do not use future candles.

### Gate

Deterministic analysis outputs are reproducible from the same validated input.

## Phase 5 — Strategy engine

### Deliverables

- Strategy interface and registry.
- Trend-following/market-structure/pullback strategy.
- BUY, SELL, and explicit NO TRADE reasons.
- Spread, volatility, ATR, duplicate, risk/reward, and news-block checks.
- Setup version and idempotency key.

### Decisions required

- News provider, event schema, freshness, and fail-closed behavior.
- Exact session definitions and unusual-volatility thresholds.

### Safety and tests

- Each required condition has positive and negative tests.
- Conflicting timeframes and unavailable inputs produce no trade.
- Historical evaluation includes transaction costs and avoids look-ahead bias.

### Gate

Strategy fixtures and historical replay demonstrate correct decisions and
reasons without claiming profitability.

## Phase 6 — Risk Management Engine

### Deliverables

- Position sizing and broker-aware risk calculation.
- Exposure and simultaneous-trade management.
- Daily drawdown tracking.
- Spread, SL, TP, stale-price, and risk/reward validators.
- Structured `RiskAssessment` and rejection reasons.

### Safety and tests

- Tests cover lot calculation, volume bounds/steps, missing SL/TP, spread,
  drawdown, exposure, invalid RR, stale prices, and rounding.
- Risk behavior is independent of AI imports and provider availability.
- Monetary risk is validated using broker specifications and MT5 profit
  calculation where available.

### Gate

Risk tests pass with independently computed expected monetary risk and all
invalid cases reject.

## Phase 7 — Claude and GPT integration

### Deliverables

- Provider clients and AI orchestrator.
- Shared normalized market-context schema.
- Prompt manager and versioning.
- Pydantic response schema.
- Timeout, retry, provider error, and invalid-output handling.
- Redacted AI run persistence.

### Decisions required

- Provider model identifiers, structured-output mode, deterministic settings,
  token budgets, and prompt/response retention.

### Safety and tests

- Contract tests use provider fakes.
- Equivalent inputs are sent to both providers.
- Credentials and account secrets are excluded.
- Provider failure always resolves to no validated signal.

### Gate

Schema and failure-mode tests pass for valid, malformed, contradictory, and
timed-out responses.

## Phase 8 — Consensus engine

### Deliverables

- Normalization of provider decisions.
- Explicit consensus matrix from the specification.
- Contradiction and invalid-level handling.
- Persisted consensus rationale.

### Gate

Every BUY/SELL/NEUTRAL and provider-failure combination has a test, and no
consensus result can bypass the Risk Engine.

## Phase 9 — MCP server

### Deliverables

- Official Python SDK server.
- Read-only market, indicator, structure, history, performance, risk, and
  strategy-stat tools.
- Input/output schemas and service-layer authorization.
- Rate limiting and structured error responses.

### Decisions required

- MCP transport, deployment location, client authentication, scopes, and
  allowed consumers.

### Gate

Tool contract tests prove structured output, authorization, no raw SQL access,
no secrets, and no execution tools.

## Phase 10 — Telegram bot

### Deliverables

- Signal formatting and notification service.
- Authorized callback handling.
- Accept/reject, execution confirmation, and close-report actions.
- Delivery/retry/idempotency records.

### Decisions required

- Telegram library, webhook versus polling, identity model, and deployment
  network requirements.

### Gate

End-to-end tests prove that acceptance, execution, and closure are distinct
states and unauthorized users cannot act.

## Phase 11 — Signal lifecycle and manual execution tracking

### Deliverables

- Durable state machine and transition rules.
- Expiration handling.
- User execution records and trade outcomes.
- Reconciliation and audit trail.
- API endpoints for authorized lifecycle operations.

### Gate

Repeated callbacks, expired signals, partial/inconsistent confirmations, and
duplicate reports are handled safely and transactionally.

## Phase 12 — Backtesting

### Deliverables

- Separate vectorized/backtesting module.
- Spread, commission, slippage, and SL/TP simulation.
- Chronological train/test and walk-forward validation.
- Required performance metrics and breakdowns.

### Gate

Backtests show reproducible results, no future-data leakage, and no final-test
parameter optimization. Release thresholds must be approved before use.

## Phase 13 — Supervised learning

### Deliverables

- Trade ledger and validated historical outcome repository.
- Dataset builder, WIN/LOSS/BREAK EVEN labels, and R-multiples.
- Candidate model training and chronological evaluation.
- Model registry and reproducible artifacts.
- Human approval workflow for staging and paper trading.

### Gate

Training/evaluation separation, leakage checks, model versioning, and approval
records are demonstrated. No automatic production promotion exists.

## Phase 14 — Monitoring and production preparation

### Deliverables

- Prometheus metrics and Grafana dashboards.
- Alerts for data, MT5, jobs, providers, risk, Telegram, and database.
- Operational runbooks, backup/restore, retention, and incident handling.
- Deployment topology and secret management.
- Security and failure-injection review.

### Gate

Operational readiness review passes with tested alerts, recovery procedures,
and explicit V1 exclusion of automatic orders.

## Phase 15 — Next.js dashboard (implemented)

### Deliverables

- Authenticated read-only operational dashboard first.
- Signals, risk status, market context, performance, and audit views.
- Controlled backend API access and RLS-aligned data policy.

### Gate

Browser access cannot expose service-role credentials or perform unauthorized
privileged writes; dashboard behavior is covered by targeted tests.

### Delivered

- Read-only FastAPI dashboard endpoint with bearer authentication,
  pagination, sanitized signal/risk fields, and no privileged write routes.
- Next.js/TypeScript server-rendered dashboard. The backend token is only read
  by the Next.js server and is never sent to browser JavaScript.
- Targeted authorization tests, full Python test/lint/type validation, and a
  successful production Next.js build.
- Known limitation: `npm audit` reports a transitive PostCSS advisory in the
  current Next.js 15 dependency tree; the available automatic fix requires a
  breaking Next.js 16 upgrade and is deferred for a separately validated
  dependency-update task.

## Cross-phase engineering rules

- Implement one phase at a time; do not begin the next phase before its gate.
- Every phase starts with inspection and ends with tests, security review,
  documentation, and a list of modified files.
- Prefer adapters, repositories, typed schemas, and dependency injection.
- Keep live integrations behind explicit interfaces and test doubles.
- Use UTC internally and exact decimal handling for persisted financial values.
- Do not add technologies beyond the specification without documenting the
  necessity and operational cost.
- Never describe mock, paper, or backtest data as live market data.

## Immediate approval request

Approve this architecture and roadmap, or identify changes to the decision
gates above. Phase 1 should not begin until the architecture and the unresolved
decisions that affect setup, persistence, and security are accepted.
