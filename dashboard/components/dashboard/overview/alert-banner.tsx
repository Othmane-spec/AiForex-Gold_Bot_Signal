"use client";

import * as React from "react";
import { Activity, FileOutput, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DashboardNewsSummary, DashboardTrade } from "@/lib/types";
import { useDashboardStore } from "@/store/dashboard-store";

interface AlertBannerProps {
  trades: DashboardTrade[];
  activeSignalsCount: number;
  newsSummary: DashboardNewsSummary;
  onExportCsv: () => void;
}

export function AlertBanner({
  trades,
  activeSignalsCount,
  newsSummary,
  onExportCsv,
}: AlertBannerProps) {
  const { setActiveSection } = useDashboardStore();
  const openCount = trades.filter((t) => t.status === "OPEN").length;

  return (
    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 rounded-xl border bg-card px-5 py-4">
      <div className="flex items-start sm:items-center gap-3.5">
        <div
          className={`size-10 rounded-lg flex items-center justify-center shrink-0 ${
            newsSummary.is_trading_blocked
              ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
              : "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
          }`}
        >
          {newsSummary.is_trading_blocked ? (
            <ShieldAlert className="size-5" />
          ) : (
            <Activity className="size-5" />
          )}
        </div>
        <div className="text-sm leading-relaxed">
          {newsSummary.is_trading_blocked ? (
            <p>
              <span className="font-semibold text-amber-600 dark:text-amber-400">
                XAUUSD News Blackout Active:
              </span>{" "}
              <span className="text-muted-foreground">
                {newsSummary.blocked_reason ??
                  "High-impact economic event window in progress."}
              </span>
            </p>
          ) : (
            <p>
              <span className="text-muted-foreground">XAUUSD Monitor: </span>
              <span className="font-semibold">
                {openCount} Open {openCount === 1 ? "Position" : "Positions"}
              </span>
              <span className="text-muted-foreground"> and </span>
              <span className="font-semibold">
                {activeSignalsCount} Active{" "}
                {activeSignalsCount === 1 ? "Signal" : "Signals"}
              </span>
              <span className="text-muted-foreground">
                {" "}
                — Macro bias:{" "}
                <strong className="text-foreground">
                  {newsSummary.current_sentiment.current_bias}
                </strong>
              </span>
            </p>
          )}
        </div>
      </div>

      <div className="flex items-center gap-2.5 shrink-0">
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={onExportCsv}
          className="gap-1.5"
        >
          <FileOutput className="size-4" />
          Export CSV
        </Button>
        <Button
          type="button"
          size="sm"
          onClick={() => setActiveSection("live-trading")}
          className="gap-1.5"
        >
          <Activity className="size-4" />
          Live Trading
        </Button>
      </div>
    </div>
  );
}
