import { DashboardClientPage } from "./dashboard-client";
import {
  DashboardPerformance,
  DashboardTpAnalyticsSummary,
  DashboardStrategyBenchmark,
  DashboardSignalQualityReport,
  DashboardNewsSummary,
} from "@/lib/types";

export const dynamic = "force-dynamic";

function getHeaders() {
  const token = process.env.DASHBOARD_READ_TOKEN;
  if (!token) {
    throw new Error("DASHBOARD_READ_TOKEN is not configured.");
  }
  return { Authorization: `Bearer ${token}` };
}

async function fetchWithRetry(
  url: string,
  headers: Record<string, string>,
  retries: number = 2
): Promise<Response | null> {
  for (let i = 0; i <= retries; i++) {
    try {
      const res = await fetch(url, {
        headers,
        cache: "no-store",
        signal: AbortSignal.timeout(8000),
      });
      if (res.ok) return res;
      if (res.status === 404 || res.status === 401) return res;
    } catch {
      // retry on transient network hiccup or timeout
    }
    if (i < retries) {
      await new Promise((resolve) => setTimeout(resolve, 300 * (i + 1)));
    }
  }
  return null;
}

async function fetchJSON<T>(path: string, fallback: T): Promise<T> {
  const backendUrl = process.env.BACKEND_API_URL ?? "http://127.0.0.1:8000";
  const response = await fetchWithRetry(`${backendUrl}${path}`, getHeaders());
  if (!response || !response.ok) return fallback;
  return (await response.json()) as T;
}

const PERF_FALLBACK: DashboardPerformance = {
  days: 30,
  total_closed: 0,
  wins: 0,
  losses: 0,
  win_rate: 0,
  total_pnl: 0,
  average_r_multiple: 0,
  daily: [],
  profit_factor: 0,
  maximum_drawdown_r: 0,
  break_even: 0,
  partial_wins: 0,
  open_trades: 0,
  expired_signals: 0,
  cancelled_trades: 0,
  source: "ALL",
  tp1_hit_rate: 0,
  tp2_hit_rate: 0,
  tp3_hit_rate: 0,
  sl_hit_rate: 0,
  total_entered: 0,
  unique_setups_count: 0,
  unique_win_rate: 0,
  unique_net_r: 0,
};

const TP_ANALYTICS_FALLBACK: DashboardTpAnalyticsSummary = {
  total_trades: 0,
  tp1_hit_rate: 0,
  tp2_hit_rate: 0,
  tp3_hit_rate: 0,
  sl_hit_rate: 0,
  reversal_rate_after_tp1: 0,
  average_mfe_r: 0,
  average_mae_r: 0,
  mfe_distribution: { "<1.0R": 0, "1.0-1.5R": 0, "1.5-2.0R": 0, ">=2.0R": 0 },
  by_strategy: [],
  by_session: [],
  reversal_insights: [],
};

const SIGNAL_QUALITY_FALLBACK: DashboardSignalQualityReport = {
  buckets: [],
  correlation_coefficient: 0,
  total_evaluated: 0,
  rejections_by_reason: {},
  recommendation: "",
};

const NEWS_SUMMARY_FALLBACK: DashboardNewsSummary = {
  current_sentiment: {
    calculated_at: new Date().toISOString(),
    current_bias: "NEUTRAL GOLD",
    net_score: 0,
    regime: "BALANCED_MACRO_REGIME",
    active_analyses_count: 0,
  },
  active_restrictions: [],
  upcoming_events: [],
  recent_events: [],
  is_trading_blocked: false,
  blocked_reason: null,
  alignment_stats: {
    total_correlated_signals: 0,
    aligned_count: 0,
    divergent_count: 0,
    blocked_count: 0,
    neutral_count: 0,
    aligned_ratio_pct: 0,
    blocked_ratio_pct: 0,
  },
};

export default async function DashboardPage() {
  const [
    performance,
    trades,
    lossReports,
    patterns,
    recommendations,
    backtestScenarios,
    signals,
    byStrategy,
    bySession,
    tpAnalytics,
    strategyBenchmarks,
    signalQuality,
    newsSummary,
  ] = await Promise.all([
    fetchJSON("/api/dashboard/performance?days=30&source=ALL", PERF_FALLBACK),
    fetchJSON("/api/dashboard/performance/trades?limit=100&source=ALL", []),
    fetchJSON("/api/dashboard/learning/loss-analysis", []),
    fetchJSON("/api/dashboard/learning/patterns", []),
    fetchJSON("/api/dashboard/learning/recommendations", []),
    fetchJSON("/api/dashboard/learning/backtest-scenarios", []),
    fetchJSON("/api/dashboard/signals?limit=50&offset=0&deduplicate=true", {
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    }),
    fetchJSON("/api/dashboard/performance/breakdown?by=strategy", []),
    fetchJSON("/api/dashboard/performance/breakdown?by=session", []),
    fetchJSON("/api/dashboard/optimization/tp-analytics", TP_ANALYTICS_FALLBACK),
    fetchJSON("/api/dashboard/optimization/strategy-benchmark", []),
    fetchJSON("/api/dashboard/optimization/score-calibration", SIGNAL_QUALITY_FALLBACK),
    fetchJSON("/api/dashboard/news/summary", NEWS_SUMMARY_FALLBACK),
  ]);

  return (
    <DashboardClientPage
      performance={performance}
      trades={trades}
      lossReports={lossReports}
      patterns={patterns}
      recommendations={recommendations}
      backtestScenarios={backtestScenarios}
      signals={signals}
      byStrategy={byStrategy}
      bySession={bySession}
      tpAnalytics={tpAnalytics}
      strategyBenchmarks={strategyBenchmarks}
      signalQuality={signalQuality}
      newsSummary={newsSummary}
    />
  );
}

