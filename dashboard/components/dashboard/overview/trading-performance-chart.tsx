"use client";

import * as React from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AreaChart as AreaChartIcon,
  BarChart3,
  Grid3X3,
  LineChart as LineChartIcon,
  TrendingUp,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { useTheme } from "@/components/theme-provider";
import { DashboardTrade } from "@/lib/types";
import { calculateTradePips } from "@/lib/trading-utils";

type PeriodKey = "24H" | "7D" | "30D" | "90D" | "ALL";
type ChartType = "area" | "line" | "bar";

interface ChartPoint {
  label: string;
  cumulativePips: number;
  dailyPips: number;
  pnl: number;
  wins: number;
  losses: number;
}

const PERIODS: PeriodKey[] = ["24H", "7D", "30D", "90D", "ALL"];

export function TradingPerformanceChart({
  trades,
}: {
  trades: DashboardTrade[];
}) {
  const { resolvedTheme } = useTheme();
  const [period, setPeriod] = React.useState<PeriodKey>("30D");
  const [chartType, setChartType] = React.useState<ChartType>("area");
  const [showGrid, setShowGrid] = React.useState(true);

  const isDark = resolvedTheme === "dark";
  const axisColor = isDark ? "#71717a" : "#71717a";
  const gridColor = isDark ? "#27272a" : "#e4e4e7";

  const chartData = React.useMemo<ChartPoint[]>(() => {
    const now = Date.now();
    const cutoffMap: Record<PeriodKey, number> = {
      "24H": now - 24 * 60 * 60 * 1000,
      "7D": now - 7 * 24 * 60 * 60 * 1000,
      "30D": now - 30 * 24 * 60 * 60 * 1000,
      "90D": now - 90 * 24 * 60 * 60 * 1000,
      ALL: 0,
    };
    const cutoff = cutoffMap[period];

    const closed = trades
      .filter((t) => t.status === "CLOSED")
      .filter((t) => {
        const ts = new Date(t.closed_at ?? t.opened_at ?? 0).getTime();
        return ts >= cutoff;
      })
      .sort((a, b) => {
        const da = new Date(a.closed_at ?? a.opened_at ?? 0).getTime();
        const db = new Date(b.closed_at ?? b.opened_at ?? 0).getTime();
        return da - db;
      });

    const buckets = new Map<
      string,
      { pips: number; pnl: number; wins: number; losses: number }
    >();

    for (const t of closed) {
      const dt = new Date(t.closed_at ?? t.opened_at ?? 0);
      const key =
        period === "24H"
          ? dt.toLocaleTimeString("en-GB", {
              hour: "2-digit",
              minute: "2-digit",
            })
          : dt.toISOString().slice(0, 10);

      const entry = buckets.get(key) ?? {
        pips: 0,
        pnl: 0,
        wins: 0,
        losses: 0,
      };
      const pips = calculateTradePips(t);
      entry.pips += pips;
      entry.pnl += Number(t.realized_pnl ?? 0) || 0;
      if (t.outcome === "WIN" || t.outcome === "PARTIAL WIN" || pips > 0) {
        entry.wins += 1;
      } else if (t.outcome === "LOSS" || pips < 0) {
        entry.losses += 1;
      }
      buckets.set(key, entry);
    }

    let runningPips = 0;
    const points: ChartPoint[] = [];
    for (const [label, val] of buckets.entries()) {
      runningPips = Number((runningPips + val.pips).toFixed(1));
      points.push({
        label,
        cumulativePips: runningPips,
        dailyPips: Number(val.pips.toFixed(1)),
        pnl: Number(val.pnl.toFixed(2)),
        wins: val.wins,
        losses: val.losses,
      });
    }
    return points;
  }, [trades, period]);

  const totalPeriodPips =
    chartData.length > 0 ? chartData[chartData.length - 1].cumulativePips : 0;

  return (
    <div className="rounded-xl border bg-card p-5 space-y-5">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="size-9 rounded-lg border bg-background flex items-center justify-center">
            <TrendingUp className="size-4 text-emerald-500" />
          </div>
          <div>
            <h2 className="text-base font-semibold">
              XAUUSD Trading Performance
            </h2>
            <p className="text-xs text-muted-foreground">
              Cumulative net pips, P/L evolution &amp; win/loss distribution (
              {period}:{" "}
              <span
                className={
                  totalPeriodPips >= 0
                    ? "text-emerald-500 font-medium"
                    : "text-red-500 font-medium"
                }
              >
                {totalPeriodPips >= 0 ? "+" : ""}
                {totalPeriodPips.toFixed(1)} pips
              </span>
              )
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border bg-background p-0.5">
            {PERIODS.map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPeriod(p)}
                className={`px-2.5 py-1 text-xs font-medium rounded-md transition-colors ${
                  period === p
                    ? "bg-foreground text-background"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {p}
              </button>
            ))}
          </div>

          <div className="inline-flex rounded-lg border bg-background p-0.5">
            <Button
              type="button"
              variant={chartType === "area" ? "secondary" : "ghost"}
              size="icon"
              className="size-7"
              onClick={() => setChartType("area")}
              aria-label="Area chart"
            >
              <AreaChartIcon className="size-3.5" />
            </Button>
            <Button
              type="button"
              variant={chartType === "line" ? "secondary" : "ghost"}
              size="icon"
              className="size-7"
              onClick={() => setChartType("line")}
              aria-label="Line chart"
            >
              <LineChartIcon className="size-3.5" />
            </Button>
            <Button
              type="button"
              variant={chartType === "bar" ? "secondary" : "ghost"}
              size="icon"
              className="size-7"
              onClick={() => setChartType("bar")}
              aria-label="Bar chart"
            >
              <BarChart3 className="size-3.5" />
            </Button>
          </div>

          <Button
            type="button"
            variant={showGrid ? "secondary" : "outline"}
            size="icon"
            className="size-8"
            onClick={() => setShowGrid((g) => !g)}
            aria-label="Toggle grid"
          >
            <Grid3X3 className="size-3.5" />
          </Button>
        </div>
      </div>

      {chartData.length === 0 ? (
        <div className="h-[280px] flex items-center justify-center rounded-lg border border-dashed text-sm text-muted-foreground">
          No closed XAUUSD trades recorded for the {period} period.
        </div>
      ) : (
        <div className="h-[300px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            {chartType === "bar" ? (
              <BarChart data={chartData}>
                {showGrid && (
                  <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                )}
                <XAxis
                  dataKey="label"
                  tick={{ fill: axisColor, fontSize: 12 }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fill: axisColor, fontSize: 12 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  content={({ active, payload, label }) => {
                    if (!active || !payload?.length) return null;
                    const row = payload[0].payload as ChartPoint;
                    return (
                      <div className="rounded-lg border bg-popover p-3 shadow-md text-xs space-y-1.5">
                        <p className="font-semibold">{label}</p>
                        <p className="text-emerald-500">
                          Cumulative: {row.cumulativePips >= 0 ? "+" : ""}
                          {row.cumulativePips} pips
                        </p>
                        <p>
                          Period Net: {row.dailyPips >= 0 ? "+" : ""}
                          {row.dailyPips} pips (${row.pnl.toFixed(2)})
                        </p>
                        <p className="text-muted-foreground">
                          Wins: {row.wins} • Losses: {row.losses}
                        </p>
                      </div>
                    );
                  }}
                />
                <Bar
                  dataKey="dailyPips"
                  fill="#10b981"
                  radius={[4, 4, 0, 0]}
                  name="Net Pips"
                />
              </BarChart>
            ) : chartType === "line" ? (
              <LineChart data={chartData}>
                {showGrid && (
                  <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                )}
                <XAxis
                  dataKey="label"
                  tick={{ fill: axisColor, fontSize: 12 }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fill: axisColor, fontSize: 12 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  content={({ active, payload, label }) => {
                    if (!active || !payload?.length) return null;
                    const row = payload[0].payload as ChartPoint;
                    return (
                      <div className="rounded-lg border bg-popover p-3 shadow-md text-xs space-y-1.5">
                        <p className="font-semibold">{label}</p>
                        <p className="text-emerald-500">
                          Cumulative: {row.cumulativePips >= 0 ? "+" : ""}
                          {row.cumulativePips} pips
                        </p>
                        <p>
                          Period Net: {row.dailyPips >= 0 ? "+" : ""}
                          {row.dailyPips} pips (${row.pnl.toFixed(2)})
                        </p>
                        <p className="text-muted-foreground">
                          Wins: {row.wins} • Losses: {row.losses}
                        </p>
                      </div>
                    );
                  }}
                />
                <Line
                  type="monotone"
                  dataKey="cumulativePips"
                  stroke="#10b981"
                  strokeWidth={2.5}
                  dot={{ r: 3 }}
                />
              </LineChart>
            ) : (
              <AreaChart data={chartData}>
                <defs>
                  <linearGradient id="pipsGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#10b981" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
                  </linearGradient>
                </defs>
                {showGrid && (
                  <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                )}
                <XAxis
                  dataKey="label"
                  tick={{ fill: axisColor, fontSize: 12 }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fill: axisColor, fontSize: 12 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  content={({ active, payload, label }) => {
                    if (!active || !payload?.length) return null;
                    const row = payload[0].payload as ChartPoint;
                    return (
                      <div className="rounded-lg border bg-popover p-3 shadow-md text-xs space-y-1.5">
                        <p className="font-semibold">{label}</p>
                        <p className="text-emerald-500">
                          Cumulative: {row.cumulativePips >= 0 ? "+" : ""}
                          {row.cumulativePips} pips
                        </p>
                        <p>
                          Period Net: {row.dailyPips >= 0 ? "+" : ""}
                          {row.dailyPips} pips (${row.pnl.toFixed(2)})
                        </p>
                        <p className="text-muted-foreground">
                          Wins: {row.wins} • Losses: {row.losses}
                        </p>
                      </div>
                    );
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="cumulativePips"
                  stroke="#10b981"
                  strokeWidth={2}
                  fillOpacity={1}
                  fill="url(#pipsGrad)"
                />
              </AreaChart>
            )}
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
