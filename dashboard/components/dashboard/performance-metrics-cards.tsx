"use client";

import React from "react";
import { DashboardPerformance } from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { formatCurrency, formatPercent, formatR } from "@/lib/utils";
import {
  TrendingUp,
  TrendingDown,
  Target,
  ShieldAlert,
  Percent,
  Layers,
  Award,
  Crosshair,
} from "lucide-react";

interface PerformanceMetricsCardsProps {
  performance: DashboardPerformance;
}

export function PerformanceMetricsCards({
  performance,
}: PerformanceMetricsCardsProps) {
  const isProfit = Number(performance.total_pnl) >= 0;
  const isNetRPositive = Number(performance.unique_net_r) >= 0;
  const winRate = Number(performance.win_rate);
  const uniqueWinRate = Number(performance.unique_win_rate);

  return (
    <div className="space-y-4">
      {/* Primary KPI Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        {/* Win Rate Card */}
        <Card className="relative overflow-hidden border-border/80 bg-gradient-to-br from-card to-card/60">
          <CardHeader className="flex flex-row items-center justify-between pb-2 space-y-0">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Taux de Victoire (Win Rate)
            </CardTitle>
            <Percent className="h-4 w-4 text-emerald-400" />
          </CardHeader>
          <CardContent className="space-y-1.5">
            <div className="flex items-baseline space-x-2">
              <span className="text-2xl font-bold tracking-tight text-foreground">
                {formatPercent(uniqueWinRate)}
              </span>
              <Badge variant="win" className="text-[10px] py-0 px-1.5">
                Setups uniques
              </Badge>
            </div>
            <div className="flex items-center justify-between text-[11px] text-muted-foreground pt-1 border-t border-border/40">
              <span>Brut (avec duplicats):</span>
              <span className="font-mono text-foreground">
                {formatPercent(winRate)}
              </span>
            </div>
            <div className="text-[11px] text-muted-foreground flex justify-between">
              <span>Trades gagnants / perdants:</span>
              <span className="font-mono text-emerald-400 font-semibold">
                {performance.wins}{" "}
                <span className="text-muted-foreground font-normal">/</span>{" "}
                <span className="text-rose-400 font-semibold">
                  {performance.losses}
                </span>
              </span>
            </div>
          </CardContent>
        </Card>

        {/* Realized Net R & P/L Card */}
        <Card className="relative overflow-hidden border-border/80 bg-gradient-to-br from-card to-card/60">
          <CardHeader className="flex flex-row items-center justify-between pb-2 space-y-0">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Espérance & Performance Nette
            </CardTitle>
            {isNetRPositive ? (
              <TrendingUp className="h-4 w-4 text-emerald-400" />
            ) : (
              <TrendingDown className="h-4 w-4 text-rose-400" />
            )}
          </CardHeader>
          <CardContent className="space-y-1.5">
            <div className="flex items-baseline space-x-2">
              <span
                className={`text-2xl font-bold tracking-tight font-mono ${
                  isNetRPositive ? "text-emerald-400" : "text-rose-400"
                }`}
              >
                {formatR(performance.unique_net_r)}
              </span>
              <span className="text-xs text-muted-foreground font-medium">
                (Setups uniques)
              </span>
            </div>
            <div className="flex items-center justify-between text-[11px] text-muted-foreground pt-1 border-t border-border/40">
              <span>P/L Réalisé Brut ($):</span>
              <span
                className={`font-mono font-semibold ${
                  isProfit ? "text-emerald-400" : "text-rose-400"
                }`}
              >
                {formatCurrency(performance.total_pnl)}
              </span>
            </div>
            <div className="text-[11px] text-muted-foreground flex justify-between">
              <span>R Moyen par trade:</span>
              <span className="font-mono text-foreground">
                {formatR(performance.average_r_multiple)}
              </span>
            </div>
          </CardContent>
        </Card>

        {/* Profit Factor & Max DD Card */}
        <Card className="relative overflow-hidden border-border/80 bg-gradient-to-br from-card to-card/60">
          <CardHeader className="flex flex-row items-center justify-between pb-2 space-y-0">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Profit Factor & Risque
            </CardTitle>
            <ShieldAlert className="h-4 w-4 text-amber-400" />
          </CardHeader>
          <CardContent className="space-y-1.5">
            <div className="flex items-baseline space-x-2">
              <span className="text-2xl font-bold tracking-tight font-mono text-foreground">
                {Number(performance.profit_factor).toFixed(2)}
              </span>
              <span className="text-xs text-muted-foreground">PF</span>
            </div>
            <div className="flex items-center justify-between text-[11px] text-muted-foreground pt-1 border-t border-border/40">
              <span>Drawdown Maximal (R):</span>
              <span className="font-mono text-rose-400 font-semibold">
                -{Math.abs(Number(performance.maximum_drawdown_r)).toFixed(2)} R
              </span>
            </div>
            <div className="text-[11px] text-muted-foreground flex justify-between">
              <span>Break-Even / Partiels:</span>
              <span className="font-mono text-foreground">
                {performance.break_even} BE / {performance.partial_wins} Partiels
              </span>
            </div>
          </CardContent>
        </Card>

        {/* Setups Uniques & Exécutions */}
        <Card className="relative overflow-hidden border-border/80 bg-gradient-to-br from-card to-card/60">
          <CardHeader className="flex flex-row items-center justify-between pb-2 space-y-0">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Setups & Intégrité des Signaux
            </CardTitle>
            <Layers className="h-4 w-4 text-sky-400" />
          </CardHeader>
          <CardContent className="space-y-1.5">
            <div className="flex items-baseline space-x-2">
              <span className="text-2xl font-bold tracking-tight font-mono text-foreground">
                {performance.unique_setups_count}
              </span>
              <Badge variant="session" className="text-[10px] py-0 px-1.5">
                Setups Dédupliqués
              </Badge>
            </div>
            <div className="flex items-center justify-between text-[11px] text-muted-foreground pt-1 border-t border-border/40">
              <span>Signaux Bruts Clôturés:</span>
              <span className="font-mono text-foreground">
                {performance.total_closed}
              </span>
            </div>
            <div className="text-[11px] text-muted-foreground flex justify-between">
              <span>En cours / Expirés / Annulés:</span>
              <span className="font-mono text-muted-foreground">
                {performance.open_trades} / {performance.expired_signals} /{" "}
                {performance.cancelled_trades}
              </span>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Target Hit Rates Bar (TP1, TP2, TP3, SL) */}
      <Card className="border-border/80 bg-card/70">
        <CardHeader className="py-3 px-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center space-x-2">
              <Target className="h-4 w-4 text-primary" />
              <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Objectifs & Taux d'Atteinte des Paliers (Allocation 40% / 35% / 25%)
              </CardTitle>
            </div>
            <span className="text-[11px] text-muted-foreground font-mono">
              Total clôturés: {performance.total_closed} trades
            </span>
          </div>
        </CardHeader>
        <CardContent className="px-4 pb-3 pt-0">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {/* TP1 */}
            <div className="rounded-lg border border-border/60 bg-secondary/30 p-2.5">
              <div className="flex items-center justify-between mb-1">
                <span className="text-[11px] font-semibold text-emerald-400">
                  TP1 (40%)
                </span>
                <Badge variant="hit" className="text-[10px] px-1 py-0">
                  Palier 1
                </Badge>
              </div>
              <div className="text-lg font-bold font-mono text-foreground">
                {formatPercent(performance.tp1_hit_rate)}
              </div>
              <p className="text-[10px] text-muted-foreground mt-0.5">
                Sortie partielle initiale sécurisée
              </p>
            </div>

            {/* TP2 */}
            <div className="rounded-lg border border-border/60 bg-secondary/30 p-2.5">
              <div className="flex items-center justify-between mb-1">
                <span className="text-[11px] font-semibold text-sky-400">
                  TP2 (35%)
                </span>
                <Badge variant="partial" className="text-[10px] px-1 py-0">
                  Palier 2
                </Badge>
              </div>
              <div className="text-lg font-bold font-mono text-foreground">
                {formatPercent(performance.tp2_hit_rate)}
              </div>
              <p className="text-[10px] text-muted-foreground mt-0.5">
                Prise de profit intermédiaire
              </p>
            </div>

            {/* TP3 */}
            <div className="rounded-lg border border-border/60 bg-secondary/30 p-2.5">
              <div className="flex items-center justify-between mb-1">
                <span className="text-[11px] font-semibold text-indigo-400">
                  TP3 (25%)
                </span>
                <Badge variant="session" className="text-[10px] px-1 py-0">
                  Palier 3 Runner
                </Badge>
              </div>
              <div className="text-lg font-bold font-mono text-foreground">
                {formatPercent(performance.tp3_hit_rate)}
              </div>
              <p className="text-[10px] text-muted-foreground mt-0.5">
                Extension de tendance maximale
              </p>
            </div>

            {/* SL */}
            <div className="rounded-lg border border-border/60 bg-secondary/30 p-2.5">
              <div className="flex items-center justify-between mb-1">
                <span className="text-[11px] font-semibold text-rose-400">
                  Stop Loss (SL)
                </span>
                <Badge variant="loss" className="text-[10px] px-1 py-0">
                  Protection
                </Badge>
              </div>
              <div className="text-lg font-bold font-mono text-foreground">
                {formatPercent(performance.sl_hit_rate)}
              </div>
              <p className="text-[10px] text-muted-foreground mt-0.5">
                Invalidation stricte du scénario
              </p>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
