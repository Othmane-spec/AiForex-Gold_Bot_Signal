"use client";

import React from "react";
import { DashboardSignal } from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  ArrowUpRight,
  ArrowDownRight,
  Clock,
  ShieldCheck,
  ShieldAlert,
} from "lucide-react";

interface LiveSignalsGridProps {
  signals: DashboardSignal[];
  total: number;
}

export function LiveSignalsGrid({ signals, total }: LiveSignalsGridProps) {
  return (
    <div>
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <span className="relative flex h-2 w-2">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
            <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
          </span>
          <h3 className="text-sm font-semibold text-foreground">
            Signaux Détectés — Flux Temps Réel
          </h3>
        </div>
        <Badge variant="secondary" className="text-[10px]">
          {total} signal(s)
        </Badge>
      </div>

      {signals.length === 0 ? (
        <Card className="border-border/70 bg-card/60">
          <CardContent className="py-10 text-center text-xs text-muted-foreground">
            Aucun signal détecté pour le moment.
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3">
          {signals.map((signal) => {
            const isBuy = signal.direction === "BUY";
            const isValidated = signal.status === "VALIDATED";
            return (
              <Card
                key={signal.id}
                className="border-border/70 bg-card/60 hover:border-primary/40 transition-all duration-200 hover:-translate-y-0.5"
              >
                <CardHeader className="pb-2 px-4 pt-3.5">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-bold text-foreground tracking-tight">
                        {signal.symbol}
                      </span>
                      <Badge variant="secondary" className="text-[9px] px-1 py-0 font-mono">
                        {signal.timeframe}
                      </Badge>
                    </div>
                    <Badge
                      variant={isBuy ? "buy" : "sell"}
                      className="text-[10px] px-2 py-0.5 gap-0.5"
                    >
                      {isBuy ? (
                        <ArrowUpRight className="h-3 w-3" />
                      ) : (
                        <ArrowDownRight className="h-3 w-3" />
                      )}
                      {signal.direction}
                    </Badge>
                  </div>
                  <div className="flex items-center justify-between mt-1.5">
                    <Badge
                      variant={isValidated ? "win" : "open"}
                      className="text-[10px] px-1.5 py-0 gap-0.5"
                    >
                      {isValidated ? (
                        <ShieldCheck className="h-3 w-3" />
                      ) : (
                        <ShieldAlert className="h-3 w-3" />
                      )}
                      {isValidated ? "VALIDÉ" : signal.status}
                    </Badge>
                    <span className="flex items-center gap-1 text-[10px] text-muted-foreground">
                      <Clock className="h-3 w-3" />
                      {new Date(signal.generated_at).toLocaleString("fr-FR", {
                        month: "short",
                        day: "numeric",
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </span>
                  </div>
                </CardHeader>
                <CardContent className="px-4 pb-3 pt-0">
                  <div className="border-t border-border/40 pt-2.5 space-y-1.5 text-xs">
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Zone d'Entrée</span>
                      <span className="font-mono text-foreground">
                        {Number(signal.entry_min).toFixed(2)} –{" "}
                        {Number(signal.entry_max).toFixed(2)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Stop Loss</span>
                      <span className="font-mono text-rose-400 font-semibold">
                        {Number(signal.stop_loss).toFixed(2)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Take Profit</span>
                      <span className="font-mono text-emerald-400 font-semibold">
                        {Number(signal.take_profit).toFixed(2)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">RR dernier TP</span>
                      <span className="font-mono text-foreground">
                        1 : {Number(signal.risk_reward).toFixed(2)}
                      </span>
                    </div>
                    {signal.weighted_net_rr != null && <div className="flex justify-between text-xs"><span className="text-muted-foreground">RR net estimé</span><span className="font-mono">1:{Number(signal.weighted_net_rr).toFixed(3)}</span></div>}
                    {signal.confidence !== null && signal.confidence !== undefined && (
                      <div className="flex justify-between">
                        <span className="text-muted-foreground">Confiance</span>
                        <span className="font-mono text-primary">
                          {Number(signal.confidence).toFixed(0)}%
                        </span>
                      </div>
                    )}
                    <div className="flex justify-between pt-1 border-t border-border/30">
                      <span className="text-[10px] text-muted-foreground">ID Telegram</span>
                      <span className="font-mono text-[10px] text-sky-400/90 truncate max-w-[130px]" title={signal.id}>
                        {signal.id}
                      </span>
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
