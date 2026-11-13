# AI Forex & Gold Trading Bot Architecture

## Status

Phase 0 design baseline. This document describes the intended architecture before
application implementation begins. The authoritative business and technical
requirements remain in
[`docs/TECHNICAL_SPECIFICATION.md`](docs/TECHNICAL_SPECIFICATION.md).

## Existing workspace

The workspace currently contains:

- The technical specification.
- Reference architecture and learning diagrams under `docs/`.

It does not currently contain application source code, tests, dependency
manifests, migrations, deployment configuration, or environment templates.
Consequently, all implementation components described below are planned, not
implemented.

## Architectural principles

1. **Fail closed:** missing, stale, contradictory, or invalid data produces no
   validated signal.
2. **Deterministic authority:** Python validation and the Risk Engine are
   authoritative; AI output is advisory and cannot bypass them.
3. **Manual execution only in V1:** MT5 is used for connectivity, market data,
   and broker specifications. `order_send()` is out of scope.
4. **Single source of truth:** Supabase PostgreSQL stores the auditable business
   record. Redis is a cache and job coordination mechanism, never the source of
   truth.
5. **Completed-candle decisions:** strategy decisions use only completed M15 and
   H1 candles, with UTC timestamps internally.
6. **Explicit boundaries:** external systems are isolated behind adapters and
   repositories so core calculations can be tested without live services.
7. **Reproducibility:** strategy versions, configuration snapshots, model runs,
   prompts, inputs, outputs, and outcomes are recorded sufficiently to reproduce
   decisions.

## Logical architecture

```text
                         +----------------------+
                         |  Scheduler / Jobs    |
                         |  Celery + Redis      |
                         +----------+-----------+
                                    |
                                    v
+----------------+       +---------+----------+       +----------------------+
| MT5 Adapter    |------>| Market Data Service |------>| PostgreSQL/Supabase  |
| connector      |       | validation/cache   |       | candles, symbols     |
+----------------+       +---------+----------+       +----------------------+
                                    |
                                    v
                         +----------+-----------+
                         | Technical Analysis  |
                         | + market structure  |
                         +----------+-----------+
                                    |
                                    v
                         +----------+-----------+
                         | Strategy Engine     |
                         | deterministic setup|
                         +----------+-----------+
                                    |
                                    v
                         +----------+-----------+
                         | AI Orchestrator     |
                         | Claude + GPT        |
                         +----------+-----------+
                                    |
                                    v
                         +----------+-----------+
                         | Consensus Engine    |
                         +----------+-----------+
                                    |
                                    v
                         +----------+-----------+
                         | Risk Engine         |
                         | deterministic gate |
                         +----------+-----------+
                                    |
                         +----------+-----------+
                         | Signal lifecycle    |
                         +-----+-----------+---+
                               |           |
                               v           v
                    +----------+--+   +----+-------------+
                    | Telegram    |   | PostgreSQL audit |
                    | notification|   | signal/outcome   |
                    +------+------+   +------------------+
                           |
                           v
                    Human confirms execution
                           |
                           v
                    Manual execution in MT5

 MCP server (read-only) accesses authorized service methods and repositories;
 it never receives unrestricted SQL access and never executes trades.
```

## Component responsibilities and boundaries

### Application/API boundary

FastAPI exposes health, operational, signal, execution-confirmation, and
performance endpoints as required by later phases. Routes should contain
transport validation and dependency wiring only. Domain services own business
rules. Authentication and authorization must be established before exposing
non-health endpoints.

### Market data boundary

`MT5Connector` owns terminal/session operations and broker API calls.
`SymbolMapper` resolves canonical instruments to broker symbols using explicit
configuration. Collectors retrieve ticks and completed M15/H1 candles.
`DataValidator` rejects missing, duplicate, stale, or inconsistent data.
`MarketDataRepository` persists validated records and provides query methods.

No downstream component should import the MetaTrader5 package directly.
Connection failures and unavailable data must be observable and must prevent
signal validation.

### Analysis and strategy boundary

The analysis layer computes indicators and market structure from immutable,
validated candle data. It must not read future rows or mutate source data.
The strategy interface returns a setup candidate or an explicit no-trade
reason. Strategy implementations do not call AI providers or Telegram.

### AI boundary

`AIOrchestrator` builds one normalized market-context payload and sends
equivalent information to isolated Claude and GPT clients. Pydantic schemas
validate responses. Timeouts, retry limits, provider errors, invalid JSON, and
invalid levels resolve to no trade. API keys, account credentials, and
unnecessary personal data are excluded from prompts.

`ConsensusEngine` compares normalized decisions only. It does not calculate
risk or approve levels.

### Risk boundary

The Risk Engine consumes broker specifications, current validated prices,
strategy output, consensus output, account state, exposure, and configured
limits. It calculates position size using broker-specific tick size/value,
contract size, account currency, volume bounds, and volume step. It returns a
structured assessment with explicit rejection reasons.

This boundary is independent of AI providers and is the final gate before a
signal becomes valid.

### Signal and human-execution boundary

Signal lifecycle must distinguish at least:

`CANDIDATE -> VALIDATED -> SENT -> ACCEPTED/REJECTED -> EXECUTION_CONFIRMED
-> CLOSED/EXPIRED`

An accepted signal is not an executed trade. Telegram callback authorization,
idempotency, expiration, and actor/audit metadata are required. Manual MT5
execution remains outside the bot's order-placement responsibility.

### Persistence boundary

SQLAlchemy models and repositories map to the specified tables. Alembic owns
schema changes. Financial values use exact decimal-compatible database types;
structured provider metadata uses JSONB where appropriate. Database writes
occur in trusted backend services, with transactions around lifecycle changes
and audit records.

Supabase is PostgreSQL and the system of record. The Phase 15 dashboard uses a
server-side Next.js call to a bearer-protected, read-only FastAPI API. The
browser receives neither database credentials nor the backend token; service
role credentials stay server-side. Future direct browser access must remain
least-privilege and RLS-aligned.

### MCP boundary

The MCP server exposes only the specified read-only tools. Each tool validates
inputs and delegates to an authorized application service. It must not expose
raw SQL, credentials, unrestricted tables, or execution operations. Transport,
client authentication, and authorization policy remain a Phase 9 decision.

### Notifications and jobs

Celery workers perform scheduled collection, analysis, signal generation,
notification, reconciliation, and later learning tasks. Redis provides broker
and cache functions. Jobs must be idempotent and persist durable state before
acknowledgement. The exact scheduler, cadence, retry policy, and deployment
topology must be decided before Phase 3.

### Learning and backtesting boundary

Backtesting uses historical data and realistic spread, commission, slippage,
SL/TP, and chronological validation. Learning consumes closed, validated
outcomes only. Candidate models are evaluated separately from training data,
registered with versioned metadata, and require human approval before staging
or production use. No individual loss can automatically change production
strategy behavior.

## Data flow and consistency rules

1. Canonical instrument configuration resolves a broker symbol.
2. MT5 data is collected and normalized to UTC.
3. Validation rejects incomplete candles, stale prices, duplicates, gaps, and
   invalid OHLC relationships.
4. Validated data is persisted before downstream calculations use it.
5. Analysis and strategy outputs include the source candle boundary and
   strategy/configuration version.
6. AI requests use a persisted or reproducibly reconstructable context.
7. Consensus and risk assessments are persisted with their inputs and reasons.
8. A signal is sent only after the risk assessment passes.
9. Telegram actions update the lifecycle transactionally and record the actor.
10. Execution confirmation and closure are separate records/events from
    acceptance.

Idempotency keys should be based on instrument, timeframe, completed-candle
timestamp, strategy version, and signal-generation run. Duplicate setup
protection must be enforced in the database and service layer.

## Security and safety controls

- Secrets come from environment/configuration management; `.env` is ignored
  and `.env.example` contains names and safe placeholders only.
- API, Telegram, MCP, and future dashboard access require explicit
  authentication and authorization policies.
- Telegram actions are restricted to configured user/chat identities.
- Structured logs redact secrets, provider prompts where necessary, and account
  credentials.
- Provider calls have bounded timeouts, retries, and circuit/failure behavior.
- External payloads are validated at every boundary.
- Database permissions separate browser-readable data from privileged writes.
- Automatic order execution is prohibited in V1, including accidental exposure
  of an order-placement abstraction.
- Monitoring alerts on stale data, connection failures, provider failures,
  rejected risk assessments, job failures, and Telegram delivery failures.

## Identified gaps and architectural inconsistencies

These are not silently resolved by this document:

1. **News blocking has no provider or data contract.** The strategy requires
   blocking around scheduled news, but the stack names no news source,
   calendar schema, freshness rule, or fallback. A provider and fail-closed
   policy are required before the strategy is considered complete.
2. **Scheduling and process topology are underspecified.** Celery and Redis are
   listed, but collection cadence, worker/beat processes, deployment
   environments, locking, retries, and idempotency are not defined.
3. **Authentication is incomplete.** FastAPI, Telegram, MCP, and the future
   dashboard each need distinct authentication/authorization rules and an
   operator identity model.
4. **MCP transport and trust model are unspecified.** The tool list is defined,
   but transport, client authentication, authorization scopes, rate limits, and
   deployment location are not.
5. **Signal lifecycle persistence is incomplete.** The required tables do not
   explicitly define lifecycle transitions, callback idempotency, actors,
   expiration, or the relationship between accepted signals and executions.
6. **Account state and broker metadata ownership are unclear.** The Risk Engine
   needs balances, equity, open exposure, symbol specifications, and account
   currency, but refresh cadence, persistence, and source-of-truth rules are
   not specified.
7. **Floating-point boundaries are not explicit.** Python analysis libraries
   use NumPy/Pandas floats while financial persistence and risk calculations
   require exact decimals. Conversion and rounding rules must be defined.
8. **Operational configuration is not versioned in the specification.**
   Risk limits, symbol mappings, strategy parameters, AI model settings, and
   prompt versions need auditable snapshots.
9. **Dashboard scope conflicts with present scope only mildly but materially.**
   Next.js is a future dashboard, while browser-accessible RLS is already
   required. The initial browser-facing surface and timing should be decided.
10. **AI model versions and structured-output guarantees are not fixed.** Provider
    model identifiers, token limits, temperature/other determinism settings,
    and compatibility policy need configuration and auditability.
11. **Retention and privacy are absent.** Data retention, deletion/export
    policy, prompt/response retention, and access to financial records need
    explicit decisions.
12. **Acceptance thresholds are incomplete.** The specification names tests and
    metrics but does not define minimum coverage, latency/freshness limits,
    statistical significance, or go/no-go thresholds.

## Decisions required before affected implementation phases

The following decisions should be approved before the corresponding phase:

- News provider and no-news-data behavior: before Phase 5.
- Broker symbol mapping source, account refresh, and supported broker
  assumptions: before Phase 3.
- Database migration, RLS, auth, and retention policy: before Phase 2.
- Worker cadence, locking, retry policy, and deployment topology: before
  Phase 3.
- AI provider model IDs, output mode, timeout/retry budgets, and prompt
  retention: before Phase 7.
- MCP transport/authentication and allowed consumers: before Phase 9.
- Telegram framework, webhook vs polling, identity model, and callback
  idempotency: before Phase 10.
- Signal state machine and execution/outcome schema: before Phase 11.
- Statistical and operational release gates: before Phases 12–14.

## Architecture acceptance criteria for Phase 0

- The workspace baseline is recorded.
- The source-of-truth specification has been read in full.
- All mandated major boundaries are represented: MT5, Supabase, Claude, GPT,
  MCP, Telegram, Risk Engine, and supervised learning.
- V1 automatic execution is explicitly excluded.
- Missing requirements and contradictions are visible and assigned to decision
  gates.
- No application code has been implemented.
