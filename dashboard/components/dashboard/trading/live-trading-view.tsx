"use client";

import * as React from "react";
import { Activity, Clock, Shield, Target, CheckCircle2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { DashboardSignal, DashboardTrade } from "@/lib/types";
import {
  calculateTradePips,
  fmtPrice,
  formatCurrency,
  formatTradeDuration,
  inferExitPrice,
  toNum,
} from "@/lib/trading-utils";

interface LiveTradingViewProps {
  trades: DashboardTrade[];
  signals: DashboardSignal[];
  onSelectTrade?: (trade: DashboardTrade) => void;
}

export function LiveTradingView({
  trades,
  signals,
  onSelectTrade,
}: LiveTradingViewProps) {
  const openTrades = React.useMemo(
    () => trades.filter((t) => t.status === "OPEN"),
    [trades]
  );

  const activeSignals = React.useMemo(() => {
    const now = Date.now();
    const tradeSignalIds = new Set(trades.map((t) => t.signal_id));
    return signals.filter(
      (s) =>
        (s.status === "SENT" || s.status === "ACCEPTED" || s.status === "EXECUTED") &&
        new Date(s.expires_at).getTime() > now &&
        !tradeSignalIds.has(s.id)
    );
  }, [signals, trades]);

  const recentClosed = React.useMemo(
    () => trades.filter((t) => t.status === "CLOSED").slice(0, 6),
    [trades]
  );

  return (
    <div className="space-y-6">
      {/* Live Market Status Header */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Instrument &amp; Feed
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center justify-between">
            <div>
              <p className="text-2xl font-bold tracking-tight">XAUUSD</p>
              <p className="text-xs text-muted-foreground mt-0.5">
                Gold vs US Dollar • M15 / H1
              </p>
            </div>
            <Badge
              variant="outline"
              className="border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
            >
              Auto-Polling
            </Badge>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Active Open Positions
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center justify-between">
            <p className="text-2xl font-bold">{openTrades.length}</p>
            <Activity className="size-5 text-amber-500" />
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Pending / Active Signals
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center justify-between">
            <p className="text-2xl font-bold">{activeSignals.length}</p>
            <Clock className="size-5 text-blue-500" />
          </CardContent>
        </Card>
      </div>

      {/* Active Open Positions */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-semibold">Active Positions</h2>
          <span className="text-xs text-muted-foreground">
            Distinct from completed trades below
          </span>
        </div>

        {openTrades.length === 0 && activeSignals.length === 0 ? (
          <Card className="border-dashed">
            <CardContent className="py-10 text-center text-sm text-muted-foreground">
              No active XAUUSD positions or pending signals right now.
            </CardContent>
          </Card>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {openTrades.map((trade) => {
              const floatingPips = calculateTradePips(trade);
              return (
                <Card
                  key={trade.id}
                  onClick={() => onSelectTrade?.(trade)}
                  className="cursor-pointer border-amber-500/30 hover:border-amber-500/60 transition-colors"
                >
                  <CardHeader className="pb-3 flex flex-row items-center justify-between">
                    <div className="flex items-center gap-2.5">
                      <Badge
                        variant="outline"
                        className={
                          trade.direction === "BUY"
                            ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-500"
                            : "border-red-500/40 bg-red-500/10 text-red-500"
                        }
                      >
                        {trade.direction}
                      </Badge>
                      <span className="font-semibold text-sm">
                        XAUUSD • #{trade.signal_id.slice(0, 8)}
                      </span>
                    </div>
                    <Badge
                      variant="outline"
                      className="border-amber-500/40 bg-amber-500/10 text-amber-500"
                    >
                      LIVE POSITION
                    </Badge>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm">
                    <div className="grid grid-cols-3 gap-3">
                      <div>
                        <p className="text-xs text-muted-foreground">Entry</p>
                        <p className="font-mono font-semibold">
                          {fmtPrice(trade.entry_price)}
                        </p>
                      </div>
                      <div>
                        <p className="text-xs text-muted-foreground">
                          Realized/Float Pips
                        </p>
                        <p
                          className={`font-mono font-semibold ${
                            floatingPips >= 0
                              ? "text-emerald-500"
                              : "text-red-500"
                          }`}
                        >
                          {floatingPips >= 0 ? "+" : ""}
                          {floatingPips.toFixed(1)}
                        </p>
                      </div>
                      <div>
                        <p className="text-xs text-muted-foreground">Duration</p>
                        <p className="font-medium">
                          {formatTradeDuration(trade.opened_at, null)}
                        </p>
                      </div>
                    </div>

                    <div className="grid grid-cols-4 gap-2 pt-2 border-t text-xs">
                      <div>
                        <span className="text-muted-foreground flex items-center gap-1">
                          <Shield className="size-3 text-red-500" /> SL
                        </span>
                        <span className="font-mono">
                          {fmtPrice(trade.stop_loss)}
                        </span>
                      </div>
                      <div>
                        <span className="text-muted-foreground flex items-center gap-1">
                          <Target className="size-3 text-emerald-500" /> TP1
                        </span>
                        <span className="font-mono">
                          {fmtPrice(trade.take_profit_1)}
                        </span>
                      </div>
                      <div>
                        <span className="text-muted-foreground">TP2</span>
                        <p className="font-mono">
                          {fmtPrice(trade.take_profit_2)}
                        </p>
                      </div>
                      <div>
                        <span className="text-muted-foreground">TP3</span>
                        <p className="font-mono">
                          {fmtPrice(trade.take_profit_3)}
                        </p>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              );
            })}

            {activeSignals.map((sig) => (
              <Card
                key={sig.id}
                className="border-blue-500/30 hover:border-blue-500/50 transition-colors"
              >
                <CardHeader className="pb-3 flex flex-row items-center justify-between">
                  <div className="flex items-center gap-2.5">
                    <Badge
                      variant="outline"
                      className={
                        sig.direction === "BUY"
                          ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-500"
                          : "border-red-500/40 bg-red-500/10 text-red-500"
                      }
                    >
                      {sig.direction}
                    </Badge>
                    <span className="font-semibold text-sm">
                      XAUUSD • #{sig.id.slice(0, 8)}
                    </span>
                  </div>
                  <Badge
                    variant="outline"
                    className="border-blue-500/40 bg-blue-500/10 text-blue-500"
                  >
                    {sig.status} • {sig.timeframe}
                  </Badge>
                </CardHeader>
                <CardContent className="space-y-3 text-sm">
                  <div className="grid grid-cols-3 gap-3">
                    <div>
                      <p className="text-xs text-muted-foreground">Entry Zone</p>
                      <p className="font-mono font-semibold text-xs">
                        {fmtPrice(sig.entry_min)} – {fmtPrice(sig.entry_max)}
                      </p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">RR dernier TP</p>
                      <p className="font-mono font-semibold">
                        1:{fmtPrice(sig.risk_reward)}
                      </p>
                      {sig.weighted_net_rr != null && <p className="text-xs text-muted-foreground">RR net estimé 1:{Number(sig.weighted_net_rr).toFixed(3)}</p>}
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Since</p>
                      <p className="font-medium">
                        {formatTradeDuration(sig.generated_at, null)}
                      </p>
                    </div>
                  </div>
                  <div className="grid grid-cols-2 gap-2 pt-2 border-t text-xs">
                    <div>
                      <span className="text-muted-foreground">Stop Loss: </span>
                      <span className="font-mono text-red-500">
                        {fmtPrice(sig.stop_loss)}
                      </span>
                    </div>
                    <div>
                      <span className="text-muted-foreground">Take Profit: </span>
                      <span className="font-mono text-emerald-500">
                        {fmtPrice(sig.take_profit)}
                      </span>
                    </div>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>

      {/* Recently Completed Trades */}
      <div className="space-y-3">
        <div className="flex items-center gap-2">
          <CheckCircle2 className="size-4 text-muted-foreground" />
          <h2 className="text-base font-semibold">
            Recently Completed Trades
          </h2>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {recentClosed.map((t) => {
            const pips = calculateTradePips(t);
            const exit = inferExitPrice(t);
            return (
              <Card
                key={t.id}
                onClick={() => onSelectTrade?.(t)}
                className="cursor-pointer hover:border-foreground/25 transition-colors"
              >
                <CardContent className="p-4 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs text-muted-foreground">
                      #{t.signal_id.slice(0, 8)} • {t.direction}
                    </span>
                    <Badge
                      variant="outline"
                      className={
                        pips >= 0
                          ? "border-emerald-500/40 text-emerald-500"
                          : "border-red-500/40 text-red-500"
                      }
                    >
                      {t.outcome}
                    </Badge>
                  </div>
                  <div className="flex items-baseline justify-between">
                    <span
                      className={`text-lg font-semibold font-mono ${
                        pips >= 0 ? "text-emerald-500" : "text-red-500"
                      }`}
                    >
                      {pips >= 0 ? "+" : ""}
                      {pips.toFixed(1)} PIPS
                    </span>
                    <span className="text-xs font-mono text-muted-foreground">
                      {toNum(t.realized_pnl) !== null
                        ? formatCurrency(toNum(t.realized_pnl)!)
                        : "—"}
                    </span>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    Entry {fmtPrice(t.entry_price)} → Exit{" "}
                    {fmtPrice(exit)} •{" "}
                    {formatTradeDuration(t.opened_at, t.closed_at)}
                  </p>
                </CardContent>
              </Card>
            );
          })}
        </div>
      </div>
    </div>
  );
}
