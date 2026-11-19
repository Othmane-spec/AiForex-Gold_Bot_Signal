"use client";

import React from "react";
import {
  DashboardBreakdown,
  DashboardPerformance,
} from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  AreaChart,
  Area,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from "recharts";

interface PerformanceChartsProps {
  performance: DashboardPerformance;
  byStrategy?: DashboardBreakdown[];
  bySession?: DashboardBreakdown[];
}

export function PerformanceCharts({
  performance,
  byStrategy = [],
  bySession = [],
}: PerformanceChartsProps) {
  const rawId = React.useId();
  const gradientId = `equityGradient_${rawId.replace(/[^a-zA-Z0-9]/g, "")}`;

  // Compute cumulative equity curve data from daily points
  let cumulative = 0;
  const equityData = (performance.daily || []).map((point) => {
    const pnl = Number(point.pnl) || 0;
    cumulative += pnl;
    return {
      date: point.date,
      dailyPnl: pnl,
      equity: cumulative,
      wins: point.wins,
      losses: point.losses,
    };
  });

  // Target Distribution Data
  const targetData = [
    {
      name: "TP1 Hit (40%)",
      value: Number(performance.tp1_hit_rate),
      fill: "#10b981",
    },
    {
      name: "TP2 Hit (35%)",
      value: Number(performance.tp2_hit_rate),
      fill: "#38bdf8",
    },
    {
      name: "TP3 Hit (25%)",
      value: Number(performance.tp3_hit_rate),
      fill: "#818cf8",
    },
    {
      name: "SL Hit",
      value: Number(performance.sl_hit_rate),
      fill: "#f87171",
    },
  ];

  // Strategy comparison data
  const strategyData = byStrategy.map((s) => ({
    name: s.group.replace(/_/g, " "),
    winRate: Number(s.win_rate),
    trades: s.total_trades,
    avgR: Number(s.average_r),
  }));

  // Session comparison data
  const sessionData = bySession.map((s) => ({
    name: s.group,
    winRate: Number(s.win_rate),
    trades: s.total_trades,
    avgR: Number(s.average_r),
  }));

  return (
    <div className="space-y-4">
      {/* Upper Charts Row: Cumulative Equity & Daily P/L */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Equity Curve (2 cols) */}
        <Card className="lg:col-span-2 border-border/80 bg-card/70">
          <CardHeader className="py-3 px-4 border-b border-border/40">
            <div className="flex items-center justify-between">
              <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Courbe d'Équité Cumulée ($ P/L)
              </CardTitle>
              <span className="text-xs font-mono text-muted-foreground">
                Historique sur {performance.days} jours
              </span>
            </div>
          </CardHeader>
          <CardContent className="p-4 pt-3">
            <div className="h-[220px] w-full">
              {equityData.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={equityData}>
                    <defs>
                      <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.4} />
                        <stop offset="95%" stopColor="#3b82f6" stopOpacity={0.0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis
                      dataKey="date"
                      stroke="#64748b"
                      fontSize={10}
                      tickLine={false}
                    />
                    <YAxis
                      stroke="#64748b"
                      fontSize={10}
                      tickLine={false}
                      tickFormatter={(val) => `$${val}`}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0f172a",
                        borderColor: "#334155",
                        borderRadius: "8px",
                        fontSize: "11px",
                      }}
                      formatter={(value: any) => [`$${Number(value).toFixed(2)}`, "Équité"]}
                      labelStyle={{ color: "#94a3b8" }}
                    />
                    <Area
                      type="monotone"
                      dataKey="equity"
                      stroke="#3b82f6"
                      strokeWidth={2}
                      fillOpacity={1}
                      fill={`url(#${gradientId})`}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full flex items-center justify-center text-xs text-muted-foreground">
                  Données d'équité indisponibles
                </div>
              )}
            </div>
          </CardContent>
        </Card>

        {/* TP / SL Target Distribution (1 col) */}
        <Card className="border-border/80 bg-card/70">
          <CardHeader className="py-3 px-4 border-b border-border/40">
            <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Distribution TP / SL (%)
            </CardTitle>
          </CardHeader>
          <CardContent className="p-4 pt-3 flex flex-col items-center justify-center">
            <div className="h-[200px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={targetData} layout="vertical" margin={{ left: 10, right: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
                  <XAxis
                    type="number"
                    stroke="#64748b"
                    fontSize={10}
                    tickFormatter={(v) => `${v}%`}
                    domain={[0, 100]}
                  />
                  <YAxis
                    type="category"
                    dataKey="name"
                    stroke="#94a3b8"
                    fontSize={10}
                    tickLine={false}
                    width={85}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      borderColor: "#334155",
                      borderRadius: "8px",
                      fontSize: "11px",
                    }}
                    formatter={(value: any) => [`${Number(value).toFixed(1)}%`, "Taux"]}
                  />
                  <Bar dataKey="value" radius={[0, 4, 4, 0]}>
                    {targetData.map((entry, index) => (
                      <Cell key={`cell-${index}`} fill={entry.fill} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Lower Charts Row: Breakdown by Strategy & Breakdown by Session */}
      {(strategyData.length > 0 || sessionData.length > 0) && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {/* By Strategy */}
          {strategyData.length > 0 && (
            <Card className="border-border/80 bg-card/70">
              <CardHeader className="py-3 px-4 border-b border-border/40">
                <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Performance par Stratégie (Win Rate %)
                </CardTitle>
              </CardHeader>
              <CardContent className="p-4 pt-3">
                <div className="h-[180px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={strategyData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="name" stroke="#64748b" fontSize={10} />
                      <YAxis stroke="#64748b" fontSize={10} tickFormatter={(v) => `${v}%`} domain={[0, 100]} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#0f172a",
                          borderColor: "#334155",
                          borderRadius: "8px",
                          fontSize: "11px",
                        }}
                        formatter={(val: any, name: any, item: any) => [
                          `${Number(val).toFixed(1)}% (${item.payload.trades} trades)`,
                          "Win Rate",
                        ]}
                      />
                      <Bar dataKey="winRate" fill="#3b82f6" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </CardContent>
            </Card>
          )}

          {/* By Session */}
          {sessionData.length > 0 && (
            <Card className="border-border/80 bg-card/70">
              <CardHeader className="py-3 px-4 border-b border-border/40">
                <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  Performance par Session de Marché (Win Rate %)
                </CardTitle>
              </CardHeader>
              <CardContent className="p-4 pt-3">
                <div className="h-[180px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={sessionData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="name" stroke="#64748b" fontSize={10} />
                      <YAxis stroke="#64748b" fontSize={10} tickFormatter={(v) => `${v}%`} domain={[0, 100]} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#0f172a",
                          borderColor: "#334155",
                          borderRadius: "8px",
                          fontSize: "11px",
                        }}
                        formatter={(val: any, name: any, item: any) => [
                          `${Number(val).toFixed(1)}% (${item.payload.trades} trades)`,
                          "Win Rate",
                        ]}
                      />
                      <Bar dataKey="winRate" fill="#10b981" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      )}
    </div>
  );
}
