export interface DashboardSignal {
  id: string;
  symbol: string;
  timeframe: string;
  direction: "BUY" | "SELL" | string;
  status: string;
  entry_min: number;
  entry_max: number;
  stop_loss: number;
  take_profit: number;
  risk_reward: number;
  weighted_net_rr?: number | string | null;
  gross_weighted_r?: number | string | null;
  rr_basis?: string | null;
  confidence?: number | null;
  risk_decision?: string | null;
  generated_at: string;
  expires_at: string;
}

export interface DashboardSignalPage {
  items: DashboardSignal[];
  total: number;
  limit: number;
  offset: number;
}

export interface DashboardPerformancePoint {
  date: string;
  pnl: number;
  wins: number;
  losses: number;
}

export interface DashboardPerformance {
  days: number;
  total_closed: number;
  wins: number;
  losses: number;
  win_rate: number;
  total_pnl: number;
  average_r_multiple: number;
  daily: DashboardPerformancePoint[];
  profit_factor: number;
  maximum_drawdown_r: number;
  break_even: number;
  partial_wins: number;
  open_trades: number;
  unmatched_trades?: number;
  expired_signals: number;
  cancelled_trades: number;
  source: string;
  tp1_hit_rate: number;
  tp2_hit_rate: number;
  tp3_hit_rate: number;
  sl_hit_rate: number;
  total_entered: number;
  unique_setups_count: number;
  unique_win_rate: number;
  unique_net_r: number;
}

export interface DashboardTrade {
  id: string;
  signal_id: string;
  source: string;
  simulation_version?: string | null;
  reconciliation_status?: string | null;
  legacy_status?: string | null;
  pnl_currency?: string | null;
  broker_deal_count?: number | null;
  broker_net_pnl?: number | string | null;
  pnl_source?: string | null;
  partial_tp_allocations?: Array<string | number> | null;
  status: string;
  outcome: "WIN" | "LOSS" | "PARTIAL WIN" | "BREAK EVEN" | "OPEN" | string;
  strategy?: string | null;
  session?: string | null;
  direction: "BUY" | "SELL" | string;
  entry_price?: number | null;
  stop_loss?: number | null;
  take_profit_1?: number | null;
  take_profit_2?: number | null;
  take_profit_3?: number | null;
  tp1_hit: "HIT" | "NOT HIT" | string;
  tp2_hit: "HIT" | "NOT HIT" | string;
  tp3_hit: "HIT" | "NOT HIT" | string;
  sl_hit: "HIT" | "NOT HIT" | string;
  realized_pnl?: number | null;
  realized_r?: number | null;
  opened_at?: string | null;
  closed_at?: string | null;
}

export interface DashboardLossReport {
  trade_id: string;
  signal_id: string;
  symbol: string;
  direction: string;
  strategy_name: string;
  session_name: string;
  opened_at: string;
  closed_at: string;
  entry_price: number;
  stop_loss: number;
  mfe: number;
  mae: number;
  realized_r: number;
  sl_distance_points: number;
  atr_at_entry: number;
  sl_to_atr_ratio: number;
  primary_failure_factor: string;
  contributing_factors: string[];
  evidence: Record<string, any>;
}

export interface DashboardPattern {
  pattern_id: string;
  name: string;
  description: string;
  sample_support: number;
  correlation_pct: number;
  is_statistically_significant: boolean;
  affected_strategies: string[];
  affected_sessions: string[];
  recommendation_summary: string;
}

export interface DashboardRecommendation {
  recommendation_id: string;
  strategy_name: string;
  parameter_name: string;
  current_value: string;
  recommended_value: string;
  reasoning: string;
  in_sample_win_rate: number;
  out_of_sample_win_rate: number;
  in_sample_profit_factor: number;
  out_of_sample_profit_factor: number;
  requires_human_approval: boolean;
  approved: boolean;
}

export interface DashboardTpSlScenario {
  scenario_name: string;
  allocations: number[];
  sl_management_mode: string;
  total_trades: number;
  wins: number;
  losses: number;
  tp1_hit_rate: number;
  tp2_hit_rate: number;
  tp3_hit_rate: number;
  sl_hit_rate: number;
  win_rate: number;
  net_r: number;
  profit_factor: number;
  average_r: number;
}

export interface DashboardBreakdown {
  group: string;
  total_trades: number;
  wins: number;
  losses: number;
  win_rate: number;
  profit_factor: number;
  average_r: number;
}

export interface DashboardLogEntry {
  timestamp: string;
  level: string;
  logger: string;
  message: string;
}

export interface DashboardTpAnalyticsSummary {
  total_trades: number;
  tp1_hit_rate: number;
  tp2_hit_rate: number;
  tp3_hit_rate: number;
  sl_hit_rate: number;
  reversal_rate_after_tp1: number;
  average_mfe_r: number;
  average_mae_r: number;
  mfe_distribution: Record<string, number>;
  by_strategy: Array<{
    strategy_name: string;
    total_trades: number;
    tp1_hit_rate: number;
    tp2_hit_rate: number;
    sl_hit_rate: number;
    win_rate: number;
    net_r: number;
  }>;
  by_session: Array<{
    session_name: string;
    total_trades: number;
    tp1_hit_rate: number;
    tp2_hit_rate: number;
    sl_hit_rate: number;
    win_rate: number;
    net_r: number;
  }>;
  reversal_insights: string[];
}

export interface DashboardStrategyBenchmark {
  strategy_name: string;
  total_trades: number;
  wins: number;
  losses: number;
  win_rate: number;
  realized_r: number;
  average_r: number;
  profit_factor: number;
  tp1_hit_rate: number;
  tp2_hit_rate: number;
  best_session: string;
  worst_session: string;
  optimal_regime: string;
  recurrent_weakness: string;
}

export interface DashboardScoreCalibrationBucket {
  score_range: string;
  total_signals: number;
  win_rate: number;
  average_r: number;
  profit_factor: number;
}

export interface DashboardSignalQualityReport {
  buckets: DashboardScoreCalibrationBucket[];
  correlation_coefficient: number;
  total_evaluated: number;
  rejections_by_reason: Record<string, number>;
  recommendation: string;
}

export interface DashboardEconomicEvent {
  id: string;
  event_key: string;
  title: string;
  country: string;
  currency: string;
  scheduled_at: string;
  impact_level: "HIGH" | "MEDIUM" | "LOW" | "NON_ECONOMIC";
  previous_raw: string | null;
  forecast_raw: string | null;
  actual_raw: string | null;
  status: string;
  gold_bias?: string | null;
  fundamental_score?: number | null;
  narrative?: string | null;
}

export interface DashboardFundamentalSentiment {
  calculated_at: string;
  current_bias: string;
  net_score: number;
  regime: string;
  active_analyses_count: number;
  real_yield_factor?: number | null;
  dxy_momentum_factor?: number | null;
}

export interface DashboardNewsRestriction {
  id: string;
  event_title: string | null;
  blackout_start: string;
  blackout_end: string;
  actual_resumed_at: string | null;
  restriction_status: string;
  extended_for_stability: boolean;
  exit_spread: number | null;
  reason: string;
}

export interface DashboardNewsCorrelation {
  id: string;
  signal_id: string;
  technical_score: number;
  fundamental_score: number;
  news_risk_score: number;
  alignment_status: string;
  decision_override: string;
  created_at: string;
  notes?: string | null;
}

export interface DashboardNewsSummary {
  current_sentiment: DashboardFundamentalSentiment;
  active_restrictions: DashboardNewsRestriction[];
  upcoming_events: DashboardEconomicEvent[];
  recent_events: DashboardEconomicEvent[];
  is_trading_blocked: boolean;
  blocked_reason: string | null;
  alignment_stats: {
    total_correlated_signals: number;
    aligned_count: number;
    divergent_count: number;
    blocked_count: number;
    neutral_count: number;
    aligned_ratio_pct: number;
    blocked_ratio_pct: number;
  };
}

export interface NotificationSettings {
  enable_new_signal: boolean;
  enable_trade_live: boolean;
  enable_trade_progress: boolean;
  enable_trade_completed: boolean;
  enable_daily_report: boolean;
  enable_weekly_report: boolean;
  daily_report_time: string;
  weekly_report_day: string;
  weekly_report_time: string;
  timezone: string;
  language: string;
  logo_path: string | null;
  brand_name: string;
  telegram_configured: boolean;
  chat_ids_count: number;
  logo_available: boolean;
}

export interface NotificationDeliveryItem {
  id: string;
  event_key: string;
  event_type: string;
  signal_id: string | null;
  chat_id: string;
  status: string;
  attempts: number;
  last_error: string | null;
  payload_preview: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface NotificationHistoryResponse {
  items: NotificationDeliveryItem[];
  total: number;
  failed_count: number;
}

export interface NotificationReportPreview {
  kind: "daily" | "weekly";
  html: string;
  metrics: Record<string, string | number>;
}

export interface NotificationTestResult {
  sent: number;
  failed: number;
  preview_html: string;
}

