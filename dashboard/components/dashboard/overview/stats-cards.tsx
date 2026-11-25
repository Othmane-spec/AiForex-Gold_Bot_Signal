"use client";

import * as React from "react";
import {
  Activity,
  Award,
  TrendingDown,
  TrendingUp,
  Target,
  DollarSign,
} from "lucide-react";
import { DashboardPerformance, DashboardTrade } from "@/lib/types";
import { computeTradeAnalytics, formatCurrency } from "@/lib/trading-utils";

interface StatsCardsProps {
  trades: DashboardTrade[];
  performance: DashboardPerformance;
}

interface KpiCardItem {
  title: string;
  value: string;
  comparison: string;
  changePct: number | null;
  positiveIsGood: boolean;
  icon: React.ComponentType<{ className?: string }>;
}

export function StatsCards({ trades, performance }: StatsCardsProps) {
  const cards = React.useMemo<KpiCardItem[]>(() => {
    const now = Date.now();
    const ms15d = 15 * 24 * 60 * 60 * 1000;
    const currentTrades = trades.filter((t) => {
      const ts = new Date(t.closed_at ?? t.opened_at ?? 0).getTime();
      return ts >= now - ms15d;
    });
    const prevTrades = trades.filter((t) => {
      const ts = new Date(t.closed_at ?? t.opened_at ?? 0).getTime();
      return ts >= now - 2 * ms15d && ts < now - ms15d;
    });

    const overall = computeTradeAnalytics(trades);
    const curr = computeTradeAnalytics(currentTrades);
    const prev = computeTradeAnalytics(prevTrades);

    const pctDelta = (c: number, p: number): number | null => {
      if (p === 0) return null;
      return ((c - p) / Math.abs(p)) * 100;
    };

    const totalClosed =
      overall.totalTrades > 0 ? overall.totalTrades : performance.total_closed;
    const wins =
      overall.totalTrades > 0 ? overall.winningTrades : performance.wins;
    const losses =
      overall.totalTrades > 0 ? overall.losingTrades : performance.losses;
    const winRate =
      overall.totalTrades > 0 ? overall.winRate : Number(performance.win_rate ?? 0);
    const totalPnl =
      overall.totalTrades > 0 ? overall.financialPnl : Number(performance.total_pnl ?? 0);

    return [
      {
        title: "Total Trades",
        value: String(totalClosed),
        comparison: `Last 15d: ${curr.totalTrades} vs ${prev.totalTrades} prior`,
        changePct: pctDelta(curr.totalTrades, prev.totalTrades),
        positiveIsGood: true,
        icon: Activity,
      },
      {
        title: "Winning Trades",
        value: String(wins),
        comparison: `Last 15d: ${curr.winningTrades} vs ${prev.winningTrades} prior`,
        changePct: pctDelta(curr.winningTrades, prev.winningTrades),
        positiveIsGood: true,
        icon: Award,
      },
      {
        title: "Losing Trades",
        value: String(losses),
        comparison: `Last 15d: ${curr.losingTrades} vs ${prev.losingTrades} prior`,
        changePct: pctDelta(curr.losingTrades, prev.losingTrades),
        positiveIsGood: false,
        icon: TrendingDown,
      },
      {
        title: "Win Rate",
        value: `${winRate.toFixed(1)}%`,
        comparison:
          prev.totalTrades > 0
            ? `Prior 15d: ${prev.winRate.toFixed(1)}%`
            : `${overall.breakEvenTrades} break-even`,
        changePct:
          prev.totalTrades > 0 ? curr.winRate - prev.winRate : null,
        positiveIsGood: true,
        icon: Target,
      },
      {
        title: "Net Profit (Pips)",
        value: `${overall.netPips >= 0 ? "+" : ""}${overall.netPips.toFixed(1)}`,
        comparison: `Gross +${overall.grossProfitPips.toFixed(0)} / -${overall.grossLossPips.toFixed(0)} pips`,
        changePct: pctDelta(curr.netPips, prev.netPips),
        positiveIsGood: true,
        icon: TrendingUp,
      },
      {
        title: "Financial P/L",
        value: formatCurrency(totalPnl),
        comparison: `Profit Factor: ${overall.profitFactor.toFixed(2)}`,
        changePct: pctDelta(curr.financialPnl, prev.financialPnl),
        positiveIsGood: true,
        icon: DollarSign,
      },
    ];
  }, [trades, performance]);

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4 sm:gap-5">
      {cards.map((card) => {
        const Icon = card.icon;
        const hasChange = card.changePct !== null && Number.isFinite(card.changePct);
        const isPositive = hasChange ? (card.changePct ?? 0) >= 0 : true;
        const isGood = card.positiveIsGood ? isPositive : !isPositive;

        return (
          <div
            key={card.title}
            className="relative rounded-xl border bg-card p-5 transition-colors hover:border-foreground/20"
          >
            <div className="flex items-start justify-between gap-4">
              <div className="space-y-3 min-w-0">
                <p className="text-sm font-medium text-muted-foreground">
                  {card.title}
                </p>
                <p
                  className={`text-2xl sm:text-[26px] font-semibold tracking-tight ${
                    card.title === "Net Profit (Pips)" ||
                    card.title === "Financial P/L"
                      ? card.value.startsWith("-")
                        ? "text-red-500"
                        : card.value.startsWith("+")
                        ? "text-emerald-500"
                        : ""
                      : ""
                  }`}
                >
                  {card.value}
                </p>
                <div className="flex items-center gap-2 flex-wrap">
                  {hasChange && (
                    <span
                      className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-xs font-medium ${
                        isGood
                          ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                          : "bg-red-500/15 text-red-600 dark:text-red-400"
                      }`}
                    >
                      {(card.changePct ?? 0) >= 0 ? "↗" : "↘"}{" "}
                      {Math.abs(card.changePct ?? 0).toFixed(1)}%
                    </span>
                  )}
                  <span className="text-xs text-muted-foreground truncate">
                    {card.comparison}
                  </span>
                </div>
              </div>

              <div className="size-10 rounded-lg border bg-background flex items-center justify-center shrink-0 text-muted-foreground">
                <Icon className="size-5" />
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
