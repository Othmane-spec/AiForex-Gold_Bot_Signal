"use client";

import React from "react";
import {
  DashboardPerformance,
  DashboardTrade,
  DashboardLossReport,
  DashboardPattern,
  DashboardRecommendation,
  DashboardTpSlScenario,
  DashboardSignalPage,
  DashboardBreakdown,
  DashboardTpAnalyticsSummary,
  DashboardStrategyBenchmark,
  DashboardSignalQualityReport,
  DashboardNewsSummary,
} from "@/lib/types";
import { DashboardHeader } from "@/components/dashboard/header";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PerformanceMetricsCards } from "@/components/dashboard/performance-metrics-cards";
import { PerformanceCharts } from "@/components/dashboard/performance-charts";
import { TradingHistoryTable } from "@/components/dashboard/trading-history-table";
import { LossAnalyticsTable } from "@/components/dashboard/loss-analytics-table";
import { LearningEngineDashboard } from "@/components/dashboard/learning-engine-dashboard";
import { TpAnalyticsPanel } from "@/components/dashboard/tp-analytics-panel";
import { StrategyBenchmarkPanel } from "@/components/dashboard/strategy-benchmark-panel";
import { SignalQualityPanel } from "@/components/dashboard/signal-quality-panel";
import { BotLogPanel } from "@/components/dashboard/bot-log-panel";
import { LiveSignalsGrid } from "@/components/dashboard/live-signals-grid";
import { EconomicNewsPanel } from "@/components/dashboard/economic-news-panel";
import { NotificationsPanel } from "@/components/dashboard/notifications-panel";

import {
  BarChart3,
  History,
  Microscope,
  BrainCircuit,
  Radio,
  Target,
  Compass,
  Sliders,
  Newspaper,
  Bell,
} from "lucide-react";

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

export function DashboardClientPage({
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
}: DashboardClientPageProps) {
  return (
    <div className="min-h-screen flex flex-col">
      <DashboardHeader botStatus="online" />

      <main className="flex-1 container mx-auto px-4 py-5 max-w-[1360px]">
        <Tabs defaultValue="overview" className="space-y-4">
          <TabsList className="flex flex-wrap h-auto gap-1 p-1">
            <TabsTrigger value="overview" className="gap-1.5">
              <BarChart3 className="h-3.5 w-3.5" />
              Vue d&apos;Ensemble
            </TabsTrigger>
            <TabsTrigger value="trades" className="gap-1.5">
              <History className="h-3.5 w-3.5" />
              Historique des Trades
            </TabsTrigger>
            <TabsTrigger value="tp-analytics" className="gap-1.5">
              <Target className="h-3.5 w-3.5 text-blue-500" />
              Take Profit Optimizer
            </TabsTrigger>
            <TabsTrigger value="forensic" className="gap-1.5">
              <Microscope className="h-3.5 w-3.5" />
              Forensic Loss Analytics
            </TabsTrigger>
            <TabsTrigger value="learning" className="gap-1.5">
              <BrainCircuit className="h-3.5 w-3.5" />
              Learning Engine
            </TabsTrigger>
            <TabsTrigger value="strategies" className="gap-1.5">
              <Compass className="h-3.5 w-3.5 text-purple-500" />
              Benchmark Stratégies
            </TabsTrigger>
            <TabsTrigger value="calibration" className="gap-1.5">
              <Sliders className="h-3.5 w-3.5 text-emerald-500" />
              Qualité des Signaux
            </TabsTrigger>
            <TabsTrigger value="news" className="gap-1.5">
              <Newspaper className="h-3.5 w-3.5 text-amber-500" />
              Actualités & Fondamentaux
            </TabsTrigger>
            <TabsTrigger value="signals" className="gap-1.5">
              <Radio className="h-3.5 w-3.5" />
              Signaux & Logs
            </TabsTrigger>
            <TabsTrigger value="notifications" className="gap-1.5">
              <Bell className="h-3.5 w-3.5 text-amber-400" />
              Notifications
            </TabsTrigger>
          </TabsList>

          {/* ───── Tab 1: Performance Overview ───── */}
          <TabsContent value="overview" className="space-y-5">
            <PerformanceMetricsCards performance={performance} />
            <PerformanceCharts
              performance={performance}
              byStrategy={byStrategy}
              bySession={bySession}
            />
          </TabsContent>

          {/* ───── Tab 2: Trading History ───── */}
          <TabsContent value="trades">
            <TradingHistoryTable trades={trades} />
          </TabsContent>

          {/* ───── Tab 3: Take Profit Optimizer ───── */}
          <TabsContent value="tp-analytics">
            <TpAnalyticsPanel analytics={tpAnalytics} />
          </TabsContent>

          {/* ───── Tab 4: Forensic Loss Analytics ───── */}
          <TabsContent value="forensic">
            <LossAnalyticsTable reports={lossReports} />
          </TabsContent>

          {/* ───── Tab 5: Learning Engine & Shadow Mode ───── */}
          <TabsContent value="learning">
            <LearningEngineDashboard
              patterns={patterns}
              recommendations={recommendations}
              backtestScenarios={backtestScenarios}
            />
          </TabsContent>

          {/* ───── Tab 6: Strategy Benchmark & Regime Matrix ───── */}
          <TabsContent value="strategies">
            <StrategyBenchmarkPanel benchmarks={strategyBenchmarks} />
          </TabsContent>

          {/* ───── Tab 7: Signal Quality & Confidence Calibration ───── */}
          <TabsContent value="calibration">
            <SignalQualityPanel report={signalQuality} />
          </TabsContent>

          {/* ───── Tab 8: Live Signals & Bot Logs ───── */}
          <TabsContent value="signals" className="space-y-5">
            <LiveSignalsGrid signals={signals.items} total={signals.total} />
            <BotLogPanel />
          </TabsContent>

          {/* ───── Tab 9: Actualités & Fondamentaux XAU/USD ───── */}
          <TabsContent value="news">
            <EconomicNewsPanel summary={newsSummary} />
          </TabsContent>

          {/* ───── Tab 10: Notifications Telegram ───── */}
          <TabsContent value="notifications">
            <NotificationsPanel />
          </TabsContent>
        </Tabs>
      </main>
    </div>
  );
}
