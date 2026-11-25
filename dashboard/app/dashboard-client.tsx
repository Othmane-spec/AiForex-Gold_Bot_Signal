"use client";

import * as React from "react";
import {
  DashboardBreakdown,
  DashboardLossReport,
  DashboardNewsSummary,
  DashboardPattern,
  DashboardPerformance,
  DashboardRecommendation,
  DashboardSignalPage,
  DashboardSignalQualityReport,
  DashboardStrategyBenchmark,
  DashboardTpAnalyticsSummary,
  DashboardTpSlScenario,
  DashboardTrade,
} from "@/lib/types";
import { exportToCSV } from "@/lib/export-csv";
import { DashboardStoreProvider, useDashboardStore } from "@/store/dashboard-store";
import { DashboardSidebar } from "@/components/layout/sidebar";
import { DashboardHeader } from "@/components/layout/header";
import { AlertBanner } from "@/components/dashboard/overview/alert-banner";
import { StatsCards } from "@/components/dashboard/overview/stats-cards";
import { TradingPerformanceChart } from "@/components/dashboard/overview/trading-performance-chart";
import { RecentTradesTable } from "@/components/dashboard/overview/recent-trades-table";
import { LiveTradingView } from "@/components/dashboard/trading/live-trading-view";
import { TradingSignalsView } from "@/components/dashboard/signals/trading-signals-view";
import { AiConsensusView } from "@/components/dashboard/consensus/ai-consensus-view";
import { PerformanceAnalyticsView } from "@/components/dashboard/analytics/performance-analytics-view";
import { ReportsView } from "@/components/dashboard/reports/reports-view";
import { SettingsView } from "@/components/dashboard/settings/settings-view";
import { LossAnalyticsTable } from "@/components/dashboard/loss-analytics-table";
import { LearningEngineDashboard } from "@/components/dashboard/learning-engine-dashboard";
import { StrategyBenchmarkPanel } from "@/components/dashboard/strategy-benchmark-panel";
import { EconomicNewsPanel } from "@/components/dashboard/economic-news-panel";
import { NotificationsPanel } from "@/components/dashboard/notifications-panel";
import { BotLogPanel } from "@/components/dashboard/bot-log-panel";
import { TradeDetailSheet } from "@/components/dashboard/trade-detail-sheet";
import { cn } from "@/lib/utils";

interface DashboardClientPageProps {
  performance: DashboardPerformance;
  trades: DashboardTrade[];
  lossReports: DashboardLossReport[];
  patterns: DashboardPattern[];
  recommendations: DashboardRecommendation[];
  backtestScenarios: DashboardTpSlScenario[];
  signals: DashboardSignalPage;
  byStrategy: DashboardBreakdown[];
  bySession: DashboardBreakdown[];
  tpAnalytics: DashboardTpAnalyticsSummary;
  strategyBenchmarks: DashboardStrategyBenchmark[];
  signalQuality: DashboardSignalQualityReport;
  newsSummary: DashboardNewsSummary;
}

function DashboardShell(props: DashboardClientPageProps) {
  const {
    activeSection,
    layoutDensity,
    showAlertBanner,
    showStatsCards,
    showChart,
    showTable,
    refreshIntervalSec,
  } = useDashboardStore();

  const [performance, setPerformance] = React.useState(props.performance);
  const [trades, setTrades] = React.useState(props.trades);
  const [signals, setSignals] = React.useState(props.signals);
  const [newsSummary, setNewsSummary] = React.useState(props.newsSummary);
  const [isRefreshing, setIsRefreshing] = React.useState(false);
  const [lastUpdated, setLastUpdated] = React.useState<string>(() =>
    new Date().toLocaleTimeString("en-GB", {
      hour: "2-digit",
      minute: "2-digit",
    })
  );
  const [selectedTrade, setSelectedTrade] =
    React.useState<DashboardTrade | null>(null);

  const refreshLiveData = React.useCallback(async () => {
    setIsRefreshing(true);
    try {
      const [perfRes, tradesRes, signalsRes, newsRes] = await Promise.all([
        fetch("/api/dashboard/performance?days=30&source=ALL", {
          cache: "no-store",
        }),
        fetch("/api/dashboard/performance/trades?limit=200&source=ALL", {
          cache: "no-store",
        }),
        fetch("/api/dashboard/signals?limit=80&offset=0&deduplicate=true", {
          cache: "no-store",
        }),
        fetch("/api/dashboard/news/summary", { cache: "no-store" }),
      ]);

      if (perfRes.ok) setPerformance(await perfRes.json());
      if (tradesRes.ok) setTrades(await tradesRes.json());
      if (signalsRes.ok) setSignals(await signalsRes.json());
      if (newsRes.ok) setNewsSummary(await newsRes.json());

      setLastUpdated(
        new Date().toLocaleTimeString("en-GB", {
          hour: "2-digit",
          minute: "2-digit",
        })
      );
    } catch {
      // Keep existing state on transient refresh error
    } finally {
      setIsRefreshing(false);
    }
  }, []);

  React.useEffect(() => {
    if (refreshIntervalSec <= 0) return;
    const timer = setInterval(() => {
      refreshLiveData();
    }, refreshIntervalSec * 1000);
    return () => clearInterval(timer);
  }, [refreshIntervalSec, refreshLiveData]);

  const openTradesCount = React.useMemo(
    () => trades.filter((t) => t.status === "OPEN").length,
    [trades]
  );

  const activeSignalsCount = React.useMemo(() => {
    const now = Date.now();
    return signals.items.filter(
      (s) =>
        (s.status === "SENT" || s.status === "ACCEPTED" || s.status === "EXECUTED") &&
        new Date(s.expires_at).getTime() > now
    ).length;
  }, [signals.items]);

  const handleExportCsv = React.useCallback(() => {
    exportToCSV(trades, "printforex_xauusd_trades");
  }, [trades]);

  return (
    <div className="flex h-svh w-full overflow-hidden bg-sidebar">
      <DashboardSidebar
        openTradesCount={openTradesCount}
        activeSignalsCount={activeSignalsCount}
      />

      <div className="flex-1 h-svh overflow-hidden lg:p-2 min-w-0">
        <div className="h-full w-full flex flex-col overflow-hidden bg-background lg:border lg:rounded-lg">
          <DashboardHeader
            lastUpdated={lastUpdated}
            isRefreshing={isRefreshing}
            onRefresh={refreshLiveData}
            isTradingBlocked={newsSummary.is_trading_blocked}
          />

          <main
            className={cn(
              "flex-1 overflow-y-auto table-scrollbar",
              layoutDensity === "compact" && "p-3 sm:p-4 space-y-4",
              layoutDensity === "default" && "p-4 sm:p-6 space-y-6",
              layoutDensity === "comfortable" && "p-6 sm:p-8 space-y-8"
            )}
          >
            {activeSection === "overview" && (
              <>
                {showAlertBanner && (
                  <AlertBanner
                    trades={trades}
                    activeSignalsCount={activeSignalsCount}
                    newsSummary={newsSummary}
                    onExportCsv={handleExportCsv}
                  />
                )}
                {showStatsCards && (
                  <StatsCards trades={trades} performance={performance} />
                )}
                {showChart && <TradingPerformanceChart trades={trades} />}
                {showTable && (
                  <RecentTradesTable
                    trades={trades}
                    onSelectTrade={setSelectedTrade}
                  />
                )}
              </>
            )}

            {activeSection === "live-trading" && (
              <LiveTradingView
                trades={trades}
                signals={signals.items}
                onSelectTrade={setSelectedTrade}
              />
            )}

            {activeSection === "signals" && (
              <TradingSignalsView
                signals={signals.items}
                trades={trades}
                onSelectTrade={setSelectedTrade}
              />
            )}

            {activeSection === "trades" && (
              <RecentTradesTable
                trades={trades}
                onSelectTrade={setSelectedTrade}
                title="Complete XAUUSD Trade History"
              />
            )}

            {activeSection === "ai-consensus" && (
              <AiConsensusView
                signals={signals.items}
                signalQuality={props.signalQuality}
              />
            )}

            {activeSection === "performance" && (
              <PerformanceAnalyticsView
                trades={trades}
                strategyBenchmarks={props.strategyBenchmarks}
                tpAnalytics={props.tpAnalytics}
              />
            )}

            {activeSection === "daily-reports" && (
              <ReportsView period="daily" />
            )}

            {activeSection === "weekly-reports" && (
              <ReportsView period="weekly" />
            )}

            {activeSection === "risk-management" && (
              <div className="space-y-6">
                <LossAnalyticsTable reports={props.lossReports} />
                <LearningEngineDashboard
                  patterns={props.patterns}
                  recommendations={props.recommendations}
                  backtestScenarios={props.backtestScenarios}
                />
              </div>
            )}

            {activeSection === "ai-config" && (
              <div className="space-y-6">
                <LearningEngineDashboard
                  patterns={props.patterns}
                  recommendations={props.recommendations}
                  backtestScenarios={props.backtestScenarios}
                />
                <StrategyBenchmarkPanel benchmarks={props.strategyBenchmarks} />
              </div>
            )}

            {activeSection === "news" && (
              <EconomicNewsPanel summary={newsSummary} />
            )}

            {activeSection === "notifications" && <NotificationsPanel />}

            {activeSection === "monitoring" && <BotLogPanel />}

            {activeSection === "settings" && <SettingsView />}
          </main>
        </div>
      </div>

      <TradeDetailSheet
        trade={selectedTrade}
        isOpen={selectedTrade !== null}
        onClose={() => setSelectedTrade(null)}
      />
    </div>
  );
}

export function DashboardClientPage(props: DashboardClientPageProps) {
  return (
    <DashboardStoreProvider>
      <DashboardShell {...props} />
    </DashboardStoreProvider>
  );
}
