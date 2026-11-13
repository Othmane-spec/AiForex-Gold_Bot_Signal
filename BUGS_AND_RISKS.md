# Confirmed Bugs, Functional Defects & Technical Risks

**Project:** AI-Powered Forex & Gold Trading Signal Bot  
**Audit Date:** November 2026  
**Auditor:** Senior Quantitative Systems Auditor & QA Specialist  

---

## Part 1: Confirmed Bugs (Defects in Implementation)

### DEFECT-01: AI Provider Name Collision in Orchestrator & Provider Manager
- **Severity:** **CRITICAL**
- **Status:** **FIXED** (Verified by `test_multiple_providers_with_same_name_do_not_collide`)
- **Resolution:** `AIOrchestrator` uses indexed `(provider, future)` tuples; `ProviderManager` uses composite keys `(name, model, name:model)`.
- **Affected Files:**
  - `app/ai/orchestrator.py` (`AIOrchestrator.analyze`)
  - `app/ai/provider_manager.py` (`ProviderManager.__init__`)
- **Evidence:**
  `app/ai/orchestrator.py`, lines 73–84:
  ```python
  prompt = self._prompt_manager.build(context)
  executor = ThreadPoolExecutor(max_workers=len(self._providers))
  futures = {
      provider.name: (
          provider,
          executor.submit(self._call_provider, provider, prompt),
      )
      for provider in self._providers
  }
  results: list[ProviderResult] = []
  try:
      for provider in self._providers:
          _, future = futures[provider.name]
          results.append(self._resolve(provider, future, prompt))
  ```
  `app/ai/provider_manager.py`, line 12:
  ```python
  self._providers = {provider.name: provider for provider in providers}
  ```
- **Reproduction Steps:**
  1. Instantiate Analyst A as `NvidiaProvider(model="mistralai/mistral-large-4-1t-a52b")` (`provider.name == "nvidia"`).
  2. Instantiate Analyst B as `NvidiaProvider(model="nvidia/nemotron-3.5-super-vl-120b-a12b")` (`provider.name == "nvidia"`).
  3. Run `AIOrchestrator((analyst_a, analyst_b)).analyze(context)`.
  4. The dictionary `{provider.name: ...}` overwrites key `"nvidia"` with Analyst B's future.
  5. The loop resolves `futures["nvidia"]` twice. Analyst B's result is duplicated, and Analyst A is never checked.
  6. In `ProviderManager`, `self._providers["nvidia"]` retains only Analyst B.
- **Impact:** The system completely loses dual independent AI analysis whenever both primary models run on NVIDIA NIM.
- **Recommended Correction:** Key tasks and futures by a unique role or instance identifier (e.g. `(provider.name, provider.model)` or `role_id: "analyst_a" | "analyst_b"`), not bare `provider.name`.

---

### DEFECT-02: SQLAlchemy Engine Connection Pool Leak on Every Transaction
- **Severity:** **CRITICAL**
- **Status:** **FIXED** (Verified by `test_database_engine_is_reused_and_not_leaked`)
- **Resolution:** `app/database/session.py` implements a thread-safe singleton cache with `threading.RLock` and `dispose_engines()`.
- **Affected Files:**
  - `app/database/session.py` (`create_session_factory`, `session_scope`)
  - `app/api/dashboard.py` (`_dashboard_session`)
- **Evidence:**
  `app/database/session.py`, lines 19–35:
  ```python
  def create_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
      """Create a session factory bound to a new engine."""
      return sessionmaker(
          bind=create_database_engine(database_url),
          autoflush=False,
          expire_on_commit=False,
      )

  @contextmanager
  def session_scope(database_url: str | None = None) -> Iterator[Session]:
      session = create_session_factory(database_url)()
  ```
- **Reproduction Steps:**
  1. Call `session_scope()` 100 times in a loop.
  2. Each call invokes `create_database_engine(database_url)`, creating a new `Engine` instance with a new `QueuePool`.
  3. `session.close()` closes only the individual connection, leaving the engine and remaining pool undisposed.
  4. In PostgreSQL (Supabase), the pool limit (typically 15–60 connections) is quickly reached, causing `FATAL: remaining connection slots are reserved for non-replication superuser connections`.
- **Impact:** Application will crash in production after a short period of market data collection or Telegram activity.
- **Recommended Correction:** Maintain a single singleton or cached `Engine` instance per database URL (using `functools.lru_cache` or a module-level engine manager), disposing only on application shutdown.

---

### DEFECT-03: Gap Validation Rejects Normal Weekend & Daily Rollover Market Closes
- **Severity:** **HIGH**
- **Status:** **FIXED** (Verified by `test_validator_allows_weekend_closure_gap` and `test_validator_allows_daily_rollover_break`)
- **Resolution:** Added `is_market_closure` to accept weekend breaks (Friday 20h UTC to Sunday/Monday) and daily rollover breaks (20h-23h UTC).
- **Affected Files:**
  - `app/market_data/data_validator.py` (`DataValidator.validate_gaps`)
  - `app/market_data/collection_service.py` (line 126)
  - `app/backtesting/historical.py` (line 19)
- **Evidence:**
  `app/market_data/data_validator.py`, lines 62–69:
  ```python
  for previous, current in zip(validated, validated[1:], strict=False):
      if previous.timeframe != current.timeframe:
          raise DataValidationError("gap validation requires one timeframe")
      expected = previous.open_time + timeframe_interval(previous.timeframe)
      if current.open_time != expected:
          raise MarketDataGapError(
              f"candle gap between {previous.open_time} and {current.open_time}"
          )
  ```
- **Reproduction Steps:**
  1. Fetch 200 M15 candles for XAUUSD on a Monday morning at 08:00 UTC.
  2. The candle series includes Friday 21:00 UTC followed by Sunday 22:00 UTC (a 49-hour weekend close).
  3. `collection_service.py` runs `self._validator.validate_gaps(candles)`.
  4. `current.open_time != expected` fails at the Friday-to-Sunday boundary.
  5. `MarketDataGapError` is raised, aborting data collection and alerting as a system failure.
- **Impact:** System fails to collect data and halts every Monday morning across all Forex and Gold symbols.
- **Recommended Correction:** Make `validate_gaps` trading-session aware: exclude known non-trading periods (Friday close to Sunday open, and symbol-specific daily maintenance breaks such as 21:00–22:00 UTC on XAUUSD).

---

### DEFECT-04: Confirmed Swings Window Calculation Bug
- **Severity:** **HIGH**
- **Status:** **FIXED** (Verified by `test_confirmed_swing_keeps_original_swing_price`)
- **Resolution:** Rewrote `confirmed_swings` using separate left and right causal rolling window comparisons.
- **Affected File:**
  - `app/analysis/market_structure.py` (`confirmed_swings`)
- **Evidence:**
  `app/analysis/market_structure.py`, lines 22–39:
  ```python
  def confirmed_swings(
      data: pd.DataFrame, left: int = 2, right: int = 2
  ) -> pd.DataFrame:
      ...
      high_window = 2 * right + 1
      low_window = 2 * left + 1
      result["swing_high"] = result["high"].eq(
          result["high"].rolling(high_window, center=True, min_periods=high_window).max()
      )
      result["swing_low"] = result["low"].eq(
          result["low"].rolling(low_window, center=True, min_periods=low_window).min()
      )
  ```
- **Reproduction Steps:**
  1. Call `confirmed_swings(data, left=4, right=2)`.
  2. `high_window` evaluates to `2 * 2 + 1 = 5`, completely ignoring `left=4`.
  3. `low_window` evaluates to `2 * 4 + 1 = 9`, completely ignoring `right=2`.
  4. Furthermore, centering a window of size `2*left+1` requires shifting by `left`, but line 46 shifts both by `right`.
- **Impact:** Asymmetric swing definitions cannot be configured without distorting high vs low swing confirmation.
- **Recommended Correction:** Calculate swing highs/lows using causal rolling comparisons: a swing high at bar `t - right` is valid if `high[t - right]` exceeds `high[t - right - left : t - right]` and `high[t - right + 1 : t + 1]`.

---

### DEFECT-05: Redundant Ternary Logic & Mid-Price Entry Skewing Risk/Reward
- **Severity:** **HIGH**
- **Status:** **FIXED** (Verified by `test_bullish_pullback_produces_buy_candidate` and `test_bearish_pullback_produces_sell_candidate`)
- **Resolution:** Removed redundant ternary; BUY evaluates at Ask, SELL evaluates at Bid, ensuring realistic 1:2 R:R.
- **Affected File:**
  - `app/strategies/trend_pullback.py` (`TrendPullbackStrategy._build_decision`)
- **Evidence:**
  `app/strategies/trend_pullback.py`, lines 82–86:
  ```python
  entry_min = context.bid if direction == "BUY" else context.bid
  entry_max = context.ask if direction == "BUY" else context.ask
  entry = (entry_min + entry_max) / Decimal("2")
  stop_loss = Decimal(str(structure_level))
  risk = abs(entry - stop_loss)
  ```
- **Reproduction Steps:**
  1. Lines 82 and 83 use `if direction == "BUY" else context.bid` and `if direction == "BUY" else context.ask`. The `if` and `else` branches are identical!
  2. `entry` is calculated as the mid-price `(bid + ask) / 2`.
  3. In real trading, a BUY order enters at Ask, not the mid-market price.
  4. Entering at Ask increases the actual risk distance to stop loss by `spread / 2` and decreases the reward distance by `spread / 2`.
  5. For Gold with a 50-cent spread and a 200-cent stop loss, calculating risk from mid-price understates risk by 12.5% and causes the executed Risk/Reward ratio to fall below the required 1:2.
- **Impact:** Strategy generates signals that appear to meet 1:2 R:R mathematically, but fall below 1:2 upon realistic market execution.
- **Recommended Correction:** Clean up redundant ternary statements. Base BUY entry calculations strictly on `Ask` (with SL distance = `Ask - stop_loss` and TP distance from `Ask`), and SELL entry on `Bid`.

---

### DEFECT-06: Prompt Manager Lacks Required Output Schema Specification
- **Severity:** **HIGH**
- **Status:** **FIXED** (Verified by `test_prompt_contains_no_credentials` schema assertions)
- **Resolution:** Embedded full Pydantic JSON schema from `AIResponseSchema` into prompt instructions.
- **Affected File:**
  - `app/ai/prompt_manager.py` (`PromptManager.build`)
- **Evidence:**
  `app/ai/prompt_manager.py`, lines 11–18:
  ```python
  def build(self, context: MarketContext) -> str:
      return (
          "Return JSON matching the required trading-analysis schema. "
          "Do not invent missing data and do not assume profitability.\n"
          f"PROMPT_VERSION={self.version}\n"
          f"MARKET_CONTEXT={context.model_dump_json()}"
      )
  ```
- **Reproduction Steps:**
  1. Call NVIDIA NIM (`mistralai/mistral-large-4-1t-a52b` or `nemotron-3.5-super-vl-120b-a12b`) via `OpenAICompatibleProvider`.
  2. The provider requests `response_format={"type": "json_object"}`.
  3. The prompt only says "Return JSON matching the required trading-analysis schema" without listing the 13 required fields: `symbol`, `timeframe`, `direction`, `market_bias`, `trend_confirmation`, `structure_confirmation`, `entry_zone`, `stop_loss`, `take_profit`, `confidence`, `reasoning`, `invalidation_conditions`, `decision`.
  4. The model returns standard JSON with arbitrary keys.
  5. `AIResponseSchema.model_validate_json(content)` fails with `ValidationError`.
- **Impact:** 100% of live AI calls fail schema validation, resulting in perpetual `NO_TRADE`.
- **Recommended Correction:** Inject the JSON Schema generated by `AIResponseSchema.model_json_schema()` directly into the system or user prompt.

---

### DEFECT-07: Fallback Manager Violates Dual Independent Analyst Requirement
- **Severity:** **MEDIUM**
- **Status:** **FIXED** (Verified by `tests/unit/test_fallback_manager.py` with 8 dedicated tests)
- **Resolution:** Added turn-tracking `_assigned_fallbacks` and `fallback_provider_b` so no fallback model is assigned twice in one turn.
- **Affected File:**
  - `app/ai/fallback_manager.py` (`FallbackManager.resolve`)
- **Evidence:**
  `app/ai/fallback_manager.py`, lines 17–27:
  ```python
  def resolve(
      self,
      primary: BaseAIProvider,
      primary_failed: bool,
  ) -> BaseAIProvider | None:
      if not primary_failed:
          return primary
      if not self._enabled or self._fallback_provider is None:
          return None
      return self._fallback_provider
  ```
- **Reproduction Steps:**
  1. Both Analyst A and Analyst B experience a network outage or API error on NVIDIA NIM.
  2. `resolve(analyst_a, True)` returns `self._fallback_provider` (e.g. OpenAI GPT-4o).
  3. `resolve(analyst_b, True)` returns the exact same `self._fallback_provider`.
  4. The orchestrator queries OpenAI twice with the identical prompt.
  5. Both responses agree because they come from the identical model/provider.
  6. `ConsensusEngine` accepts this as consensus between two independent analysts.
- **Impact:** Violates Scenario E: "NO TRADE unless the fallback provides two genuinely independent valid analyses."
- **Recommended Correction:** Support two distinct fallback providers (e.g. Fallback A: OpenAI, Fallback B: Claude/Gemini), or fail closed with `NO_TRADE` if both primary analysts are down and two distinct fallbacks are unavailable.

---

### DEFECT-08: Market Data Scheduler Jitter Vulnerability
- **Severity:** **MEDIUM**
- **Status:** **FIXED** (Verified by `tests/unit/test_market_data_scheduler.py` with 8 tests)
- **Resolution:** Stateful tracking of `_last_executed` boundary per timeframe eliminated the fragile `now.second < 2` window.
- **Affected File:**
  - `app/market_data/scheduler.py` (`MarketDataScheduler.due_timeframes`)
- **Evidence:**
  `app/market_data/scheduler.py`, lines 39–44:
  ```python
  due: list[str] = []
  if now.minute % 15 == 0 and now.second < 2:
      due.append("M15")
  if now.minute == 0 and now.second < 2:
      due.append("H1")
  ```
- **Reproduction Steps:**
  1. The scheduler loop sleeps for `poll_seconds = 1.0` seconds.
  2. If the OS experiences thread scheduling latency, high CPU load, or GC pause taking 1.1 seconds between second 0.95 and second 2.05, `now.second < 2` evaluates to `False`.
  3. The candle boundary is missed entirely.
  4. The scheduler does not run collection for that 15-minute interval.
- **Impact:** Silent skip of M15 collection cycles during normal background operations.
- **Recommended Correction:** Track `last_executed_boundary` timestamp (e.g., `current_candle_boundary = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)`). If `now >= current_candle_boundary` and `last_executed_boundary < current_candle_boundary`, trigger collection regardless of seconds elapsed.

---

## Part 2: Architectural & Functional Risks

### RISK-01: Disconnected Architecture (No End-to-End Signal Pipeline)
- **Classification:** **HIGH ARCHITECTURAL RISK**
- **Details:** The project has isolated components (`MarketDataProcess`, `DeterministicSignalPipeline`, `AIOrchestrator`, `ConsensusEngine`, `RiskEngine`, `SignalNotificationService`), but no worker orchestrates them sequentially upon candle completion.
- **Consequence:** Running the application does nothing except write candles to the database. No trading signal is ever generated or dispatched to Telegram.

### RISK-02: MT5 Broker Timezone vs UTC Desynchronization
- **Classification:** **HIGH QUANTITATIVE RISK**
- **Details:** MT5 `copy_rates_range` returns timestamps in broker server time (typically EET / GMT+2 or GMT+3). `CandleCollector._timestamp` treats these raw epoch seconds as UTC (`datetime.fromtimestamp(float(value), tz=UTC)`).
- **Consequence:** Candles will have timestamps shifted by 2 or 3 hours from true UTC. When comparing `open_time + interval <= datetime.now(UTC)` to determine `is_complete`, closed candles can be flagged as incomplete (in the future) or stale, breaking all downstream analysis.

### RISK-03: MT5 Symbol Selection Dependency
- **Classification:** **MEDIUM OPERATIONAL RISK**
- **Details:** `MetaTrader5Connector` retrieves rates and ticks without first calling `mt5.symbol_select(symbol, True)`.
- **Consequence:** If an instrument is not actively displayed in the MT5 Market Watch window, `mt5.symbol_info` or `mt5.copy_rates_range` returns `None`, causing spurious `MT5ConnectionError`.

### RISK-04: Omission of Spread, Commission, and Slippage from Position Sizing
- **Classification:** **MEDIUM FINANCIAL RISK**
- **Details:** `app/risk/position_sizing.py` sizes lots using only `abs(entry_price - stop_loss)`. It does not factor in entry spread, broker round-turn commission (e.g. \$7/lot on Gold), or adverse slippage buffers.
- **Consequence:** On stopped trades, realized losses will systematically exceed the configured `risk_per_trade` target (0.5% – 1.0%).

### RISK-05: Missing Celery, Redis, and VectorBT Implementations
- **Classification:** **MEDIUM SPECIFICATION DRIFT**
- **Details:** The project requirements explicitly mandate Celery, Redis, and VectorBT. The codebase contains none of these packages, substituting in-memory threading loops and a custom naive backtest script.
- **Consequence:** Non-compliance with architectural specification; inability to scale background tasks across multiple workers.
