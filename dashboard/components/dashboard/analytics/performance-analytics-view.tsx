"use client";

import * as React from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { StrategyBenchmarkPanel } from "@/components/dashboard/strategy-benchmark-panel";
import { TpAnalyticsPanel } from "@/components/dashboard/tp-analytics-panel";
import { useTheme } from "@/components/theme-provider";
import {
  DashboardStrategyBenchmark,
  DashboardTpAnalyticsSummary,
  DashboardTrade,
} from "@/lib/types";
import {
  calculateTradePips,
  computeTradeAnalytics,
  formatDurationMinutes,
} from "@/lib/trading-utils";

interface PerformanceAnalyticsViewProps {
  trades: DashboardTrade[];
  strategyBenchmarks: DashboardStrategyBenchmark[];
  tpAnalytics: DashboardTpAnalyticsSummary;
}

export function PerformanceAnalyticsView({
  trades,
  strategyBenchmarks,
  tpAnalytics,
}: PerformanceAnalyticsViewProps) {
  const { resolvedTheme } = useTheme();
  const isDark = resolvedTheme === "dark";
  const gridColor = isDark ? "#27272a" : "#e4e4e7";
  const axisColor = "#71717a";

  const metrics = React.useMemo(() => computeTradeAnalytics(trades), [trades]);

  const series = React.useMemo(() => {
    const closed = trades
      .filter((t) => t.status === "CLOSED")
      .sort(
        (a, b) =>
          new Date(a.closed_at ?? a.opened_at ?? 0).getTime() -
          new Date(b.closed_at ?? b.opened_at ?? 0).getTime()
      );

    const dailyMap = new Map<string, number>();
    const equityPoints: { date: string; cumPips: number; drawdown: number }[] =
      [];
    let cum = 0;
    let peak = 0;

    for (const t of closed) {
      const pips = calculateTradePips(t);
      const day = (t.closed_at ?? t.opened_at ?? "").slice(0, 10) || "N/A";
      dailyMap.set(day, (dailyMap.get(day) ?? 0) + pips);
      cum = Number((cum + pips).toFixed(1));
      if (cum > peak) peak = cum;
      const dd = Number((cum - peak).toFixed(1));
      equityPoints.push({ date: day, cumPips: cum, drawdown: dd });
    }

    const dailyBars = Array.from(dailyMap.entries()).map(([date, pips]) => ({
      date,
      pips: Number(pips.toFixed(1)),
    }));

    return { equityPoints, dailyBars };
  }, [trades]);

  const metricGrid = [
    { label: "Win Rate", value: `${metrics.winRate.toFixed(2)}%` },
    {
      label: "Net Pips",
      value: `${metrics.netPips >= 0 ? "+" : ""}${metrics.netPips.toFixed(1)}`,
    },
    {
      label: "Gross Profit",
      value: `+${metrics.grossProfitPips.toFixed(1)} pips`,
    },
    {
      label: "Gross Loss",
      value: `-${metrics.grossLossPips.toFixed(1)} pips`,
    },
    { label: "Profit Factor", value: metrics.profitFactor.toFixed(2) },
    {
      label: "Average Win",
      value: `+${metrics.averageWinPips.toFixed(1)} pips`,
    },
    {
      label: "Average Loss",
      value: `${metrics.averageLossPips.toFixed(1)} pips`,
    },
    { label: "Avg Risk/Reward", value: `${metrics.averageRR.toFixed(2)}R` },
    {
      label: "Max Drawdown",
      value: `-${metrics.maxDrawdownPips.toFixed(1)} pips`,
    },
    {
      label: "Avg Trade Duration",
      value: formatDurationMinutes(metrics.averageDurationMin),
    },
    {
      label: "Best Trade",
      value: `+${metrics.bestTradePips.toFixed(1)} pips`,
    },
    {
      label: "Worst Trade",
      value: `${metrics.worstTradePips.toFixed(1)} pips`,
    },
  ];

  const winLossData = [
    { name: "Wins", count: metrics.winningTrades, fill: "#10b981" },
    { name: "Losses", count: metrics.losingTrades, fill: "#ef4444" },
    { name: "Break-Even", count: metrics.breakEvenTrades, fill: "#64748b" },
  ];

  return (
    <div className="space-y-6">
      {/* 12 Core Metrics */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6 gap-3.5">
        {metricGrid.map((m) => (
          <Card key={m.label}>
            <CardContent className="p-4">
              <p className="text-xs text-muted-foreground">{m.label}</p>
              <p className="text-lg font-semibold mt-1 font-mono">{m.value}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Charts Row 1: Cumulative Pips + Daily Performance */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Cumulative Pips Curve</CardTitle>
          </CardHeader>
          <CardContent className="h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={series.equityPoints}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                <XAxis
                  dataKey="date"
                  tick={{ fill: axisColor, fontSize: 11 }}
                />
                <YAxis tick={{ fill: axisColor, fontSize: 11 }} />
                <Tooltip />
                <Area
                  type="monotone"
                  dataKey="cumPips"
                  stroke="#10b981"
                  fill="#10b981"
                  fillOpacity={0.18}
                />
              </AreaChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Daily Performance (Pips)</CardTitle>
          </CardHeader>
          <CardContent className="h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={series.dailyBars}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                <XAxis
                  dataKey="date"
                  tick={{ fill: axisColor, fontSize: 11 }}
                />
                <YAxis tick={{ fill: axisColor, fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="pips" radius={[4, 4, 0, 0]}>
                  {series.dailyBars.map((entry, idx) => (
                    <Cell
                      key={idx}
                      fill={entry.pips >= 0 ? "#10b981" : "#ef4444"}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      {/* Charts Row 2: Drawdown Evolution + Win vs Loss */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Drawdown Evolution (Pips)</CardTitle>
          </CardHeader>
          <CardContent className="h-[240px]">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={series.equityPoints}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                <XAxis
                  dataKey="date"
                  tick={{ fill: axisColor, fontSize: 11 }}
                />
                <YAxis tick={{ fill: axisColor, fontSize: 11 }} />
                <Tooltip />
                <Area
                  type="monotone"
                  dataKey="drawdown"
                  stroke="#ef4444"
                  fill="#ef4444"
                  fillOpacity={0.2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              Winning vs Losing Distribution
            </CardTitle>
          </CardHeader>
          <CardContent className="h-[240px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={winLossData}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                <XAxis
                  dataKey="name"
                  tick={{ fill: axisColor, fontSize: 12 }}
                />
                <YAxis tick={{ fill: axisColor, fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                  {winLossData.map((entry, idx) => (
                    <Cell key={idx} fill={entry.fill} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      {/* Existing Optimization Panels */}
      <StrategyBenchmarkPanel benchmarks={strategyBenchmarks} />
      <TpAnalyticsPanel analytics={tpAnalytics} />
    </div>
  );
}
