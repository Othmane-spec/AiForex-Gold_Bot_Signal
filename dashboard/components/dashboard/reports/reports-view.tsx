"use client";

import * as React from "react";
import { RefreshCw, FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { NotificationReportPreview } from "@/lib/types";

export function ReportsView({ period }: { period: "daily" | "weekly" }) {
  const [report, setReport] =
    React.useState<NotificationReportPreview | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(
        `/api/notifications/reports/preview?period=${period}`,
        { cache: "no-store" }
      );
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as NotificationReportPreview;
      setReport(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load report preview"
      );
    } finally {
      setLoading(false);
    }
  }, [period]);

  React.useEffect(() => {
    load();
  }, [load]);

  if (loading) {
    return (
      <Card>
        <CardContent className="py-12 text-center text-sm text-muted-foreground">
          Loading {period} XAUUSD report from backend...
        </CardContent>
      </Card>
    );
  }

  if (error || !report) {
    return (
      <Card className="border-red-500/30">
        <CardContent className="py-8 flex flex-col items-center gap-3 text-sm">
          <p className="text-red-500">{error ?? "Report unavailable"}</p>
          <Button type="button" variant="outline" size="sm" onClick={load}>
            Retry
          </Button>
        </CardContent>
      </Card>
    );
  }

  const totalTrades = Number(report.metrics?.total_trades ?? 0);
  const winRate = Number(report.metrics?.win_rate ?? 0);
  const netPips = Number(report.metrics?.net_pips ?? 0);
  const financialPnl = Number(report.metrics?.financial_pnl ?? 0);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold capitalize">
            {period} XAUUSD Performance Report
          </h2>
          <p className="text-xs text-muted-foreground">
            Generated from live database records &amp; Casablanca session bounds
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={load}
          className="gap-1.5"
        >
          <RefreshCw className="size-3.5" />
          Refresh Report
        </Button>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Total Trades</p>
            <p className="text-2xl font-bold mt-1">{totalTrades}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Win Rate</p>
            <p className="text-2xl font-bold mt-1">
              {winRate.toFixed(2)}%
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Net Pips</p>
            <p
              className={`text-2xl font-bold font-mono mt-1 ${
                netPips >= 0 ? "text-emerald-500" : "text-red-500"
              }`}
            >
              {netPips >= 0 ? "+" : ""}
              {netPips.toFixed(1)}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-muted-foreground">Financial P/L</p>
            <p
              className={`text-2xl font-bold font-mono mt-1 ${
                financialPnl >= 0 ? "text-emerald-500" : "text-red-500"
              }`}
            >
              {financialPnl >= 0 ? "+" : "-"}$
              {Math.abs(financialPnl).toFixed(2)}
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center gap-2">
          <FileText className="size-4 text-muted-foreground" />
          <CardTitle className="text-base">
            Formatted Telegram Report Preview
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div
            className="rounded-lg border bg-muted/20 p-5 text-sm leading-relaxed whitespace-pre-wrap font-sans"
            dangerouslySetInnerHTML={{ __html: report.html }}
          />
        </CardContent>
      </Card>
    </div>
  );
}
