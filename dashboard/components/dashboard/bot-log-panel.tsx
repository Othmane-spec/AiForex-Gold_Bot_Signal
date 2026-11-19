"use client";

import React, { useEffect, useState, useCallback } from "react";
import { DashboardLogEntry } from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { RefreshCw } from "lucide-react";

function levelColor(level: string) {
  switch (level.toUpperCase()) {
    case "ERROR":
    case "CRITICAL":
      return "text-rose-400";
    case "WARNING":
      return "text-amber-400";
    case "INFO":
      return "text-sky-400";
    case "DEBUG":
      return "text-violet-400";
    default:
      return "text-muted-foreground";
  }
}

interface BotLogPanelProps {
  logs?: DashboardLogEntry[];
  isLoading?: boolean;
  onRefresh?: (() => void) | undefined;
}

export function BotLogPanel({ logs: initialLogs, onRefresh, isLoading }: BotLogPanelProps) {
  const [logs, setLogs] = useState<DashboardLogEntry[]>(initialLogs ?? []);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchLogs = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch("/api/bot-logs", { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setLogs(data);
      setError(null);
    } catch {
      setError("Les logs sont temporairement indisponibles.");
    } finally {
      setLoading(false);
    }
  }, []);

  const handleRefresh = useCallback(() => {
    if (onRefresh) onRefresh();
    fetchLogs();
  }, [onRefresh, fetchLogs]);

  useEffect(() => {
    fetchLogs();
    const interval = setInterval(fetchLogs, 8000);
    return () => clearInterval(interval);
  }, [fetchLogs]);

  return (
    <Card className="border-border/80 bg-card/70">
      <CardHeader className="py-3 px-4 border-b border-border/40">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
              <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
            </span>
            <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Journal du Bot (Logs)
            </CardTitle>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={handleRefresh}
            disabled={loading || Boolean(isLoading)}
            className="h-7 px-2 text-[10px]"
          >
            <RefreshCw
              className={`h-3 w-3 mr-1 ${loading ? "animate-spin" : ""}`}
            />
            Rafraîchir
          </Button>
        </div>
      </CardHeader>
      <CardContent className="p-0">
        {error && (
          <div className="px-4 py-2 text-xs text-rose-400 bg-rose-500/5 border-b border-border/40">
            {error}
          </div>
        )}
        <div className="max-h-[380px] overflow-y-auto table-scrollbar">
          {loading && logs.length === 0 ? (
            <div className="p-6 text-center text-xs text-muted-foreground">
              Chargement des logs...
            </div>
          ) : logs.length === 0 ? (
            <div className="p-6 text-center text-xs text-muted-foreground">
              Aucun log disponible.
            </div>
          ) : (
            <table className="w-full text-left">
              <tbody className="divide-y divide-border/30">
                {logs.map((log, index) => (
                  <tr key={index} className="hover:bg-accent/30 transition-colors">
                    <td className="px-3 py-1.5 whitespace-nowrap">
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {new Date(log.timestamp).toLocaleTimeString("fr-FR", {
                          hour: "2-digit",
                          minute: "2-digit",
                          second: "2-digit",
                        })}
                      </span>
                    </td>
                    <td className="px-2 py-1.5 whitespace-nowrap">
                      <span
                        className={`font-mono text-[10px] font-bold uppercase ${levelColor(
                          log.level
                        )}`}
                      >
                        {log.level}
                      </span>
                    </td>
                    <td className="px-2 py-1.5 whitespace-nowrap hidden sm:table-cell">
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {log.logger.split(".").pop()}
                      </span>
                    </td>
                    <td className="px-3 py-1.5 max-w-md">
                      <span className="text-[11px] text-foreground/90 truncate block font-mono">
                        {log.message}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
