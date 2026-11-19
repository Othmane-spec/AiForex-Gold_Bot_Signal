"use client";

import React from "react";
import { DashboardStrategyBenchmark } from "@/lib/types";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  Compass,
  TrendingUp,
  Award,
  AlertCircle,
  Layers,
  Sparkles,
  ShieldCheck,
  Zap,
} from "lucide-react";

interface StrategyBenchmarkPanelProps {
  benchmarks: DashboardStrategyBenchmark[];
}

export function StrategyBenchmarkPanel({
  benchmarks,
}: StrategyBenchmarkPanelProps) {
  // Quantitative matrix definitions for XAUUSD regimes
  const regimeMatrix = [
    {
      regime: "Tendance Forte (BULLISH / BEARISH TREND)",
      strategy: "EMA Pullback (Trend Following)",
      timeframe: "M15 (Exécution) / H1 (Biais)",
      triggers: "Retest EMA 20/50 + RSI 45-55 rebond + Pas de divergence",
      allocation: "Recommandée (100% Win Rate sur signaux récents)",
      statusColor: "emerald",
    },
    {
      regime: "Consolidation / Range (RANGING)",
      strategy: "Liquidity Sweep + MSS (Smart Money)",
      timeframe: "M15 (Sweep Highs/Lows) / M5 (Entrée)",
      triggers: "Balayage des liquidités de session + Clôture réintégrée + MSS",
      allocation: "Recommandée (Conversion sélective 1:1.5R)",
      statusColor: "blue",
    },
    {
      regime: "Compression de Volatilité (CONSOLIDATION)",
      strategy: "Breakout & Retest",
      timeframe: "M15 (Breakout Bar) / H1 (Range Limits)",
      triggers: "Cassure nette avec volume de tick élevé + Retest niveau cassé",
      allocation: "Filtre strict anti-fakeout activé",
      statusColor: "amber",
    },
    {
      regime: "Volatilité Extrême / Annonces News (NEWS_SPIKE)",
      strategy: "RISK ENGINE FAIL-CLOSED",
      timeframe: "Toutes",
      triggers: "Spread élargi > 0.35 ou pic ATR anormal",
      allocation: "Trading Bloqué (Protection Capital)",
      statusColor: "rose",
    },
  ];

  return (
    <div className="space-y-6">
      {/* ── Header Introduction ── */}
      <Alert className="border-border/60 bg-card/60 shadow-xs">
        <Compass className="h-4 w-4 text-primary mt-0.5" />
        <AlertTitle className="text-sm font-semibold">
          Benchmark Empirique des Stratégies Déterministes & Allocation Dynamique
        </AlertTitle>
        <AlertDescription className="text-xs text-muted-foreground mt-1.5 leading-relaxed">
          Comparatif quantitatif basé sur l&apos;historique réel des signaux générés sur le Gold (XAUUSD).
          Chaque stratégie est optimisée pour un régime de marché spécifique afin d&apos;éliminer les trades à faible probabilité.
        </AlertDescription>
      </Alert>

      {/* ── Strategy Comparison Grid Cards ── */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {benchmarks.map((s) => (
          <Card key={s.strategy_name} className="border-border/60 shadow-xs flex flex-col justify-between">
            <CardHeader className="pb-2">
              <div className="flex items-center justify-between">
                <CardTitle className="text-sm font-bold flex items-center gap-1.5">
                  <Layers className="h-4 w-4 text-primary" />
                  {s.strategy_name}
                </CardTitle>
                <Badge
                  variant={s.win_rate >= 50 ? "default" : "secondary"}
                  className="text-[11px]"
                >
                  WR {Number(s.win_rate).toFixed(1)}%
                </Badge>
              </div>
              <CardDescription className="text-xs">
                {s.total_trades} trades exécutés • {s.wins}W / {s.losses}L
              </CardDescription>
            </CardHeader>

            <CardContent className="space-y-3 pt-0">
              {/* Metrics Grid */}
              <div className="grid grid-cols-2 gap-2 text-xs bg-muted/40 p-2.5 rounded-md">
                <div>
                  <span className="text-muted-foreground text-[10px] block">R Réalisé Total</span>
                  <span className={`font-semibold ${s.realized_r >= 0 ? "text-emerald-500" : "text-rose-500"}`}>
                    {s.realized_r >= 0 ? `+${s.realized_r}` : s.realized_r} R
                  </span>
                </div>
                <div>
                  <span className="text-muted-foreground text-[10px] block">Profit Factor</span>
                  <span className="font-semibold">{s.profit_factor}</span>
                </div>
                <div>
                  <span className="text-muted-foreground text-[10px] block">Hit Rate TP1</span>
                  <span className="font-semibold text-blue-500">{Number(s.tp1_hit_rate).toFixed(1)}%</span>
                </div>
                <div>
                  <span className="text-muted-foreground text-[10px] block">Hit Rate TP2</span>
                  <span className="font-semibold text-amber-500">{Number(s.tp2_hit_rate).toFixed(1)}%</span>
                </div>
              </div>

              {/* Session Profile */}
              <div className="space-y-1.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground text-[11px] flex items-center gap-1">
                    <TrendingUp className="h-3 w-3 text-emerald-500" /> Meilleure Session :
                  </span>
                  <Badge variant="outline" className="text-[10px] font-medium text-emerald-600 border-emerald-500/30">
                    {s.best_session}
                  </Badge>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground text-[11px] flex items-center gap-1">
                    <AlertCircle className="h-3 w-3 text-rose-500" /> Pire Session :
                  </span>
                  <Badge variant="outline" className="text-[10px] font-medium text-rose-600 border-rose-500/30">
                    {s.worst_session}
                  </Badge>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground text-[11px] flex items-center gap-1">
                    <Sparkles className="h-3 w-3 text-purple-500" /> Régime Optimal :
                  </span>
                  <span className="font-medium text-[11px] text-right truncate max-w-[140px]">
                    {s.optimal_regime}
                  </span>
                </div>
              </div>

              {/* Recurrent Weakness Alert */}
              <div className="pt-1">
                <div className="text-[11px] bg-amber-500/10 border border-amber-500/30 rounded p-2 text-amber-600 dark:text-amber-400">
                  <span className="font-semibold block mb-0.5 flex items-center gap-1">
                    <Zap className="h-3 w-3" /> Point de vigilance identifié :
                  </span>
                  {s.recurrent_weakness}
                </div>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* ── Optimal Regime Allocation Matrix ── */}
      <Card className="border-border/60 shadow-xs">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-semibold flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-primary" />
            Matrice d&apos;Allocation Optimale des Régimes de Marché (XAUUSD)
          </CardTitle>
          <CardDescription className="text-xs">
            Règles d&apos;activation déterministe appliquées par le bot pour chaque contexte détecté
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border/60 text-muted-foreground">
                  <th className="text-left py-2 font-medium">Régime de Marché</th>
                  <th className="text-left py-2 font-medium">Stratégie Active</th>
                  <th className="text-left py-2 font-medium">Unités de Temps</th>
                  <th className="text-left py-2 font-medium">Critères de Déclenchement</th>
                  <th className="text-right py-2 font-medium">Statut d&apos;Allocation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/40">
                {regimeMatrix.map((r, idx) => (
                  <tr key={idx} className="hover:bg-muted/40">
                    <td className="py-2.5 font-semibold text-foreground/90">{r.regime}</td>
                    <td className="py-2.5 font-medium flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-primary" />
                      {r.strategy}
                    </td>
                    <td className="py-2.5 text-muted-foreground">{r.timeframe}</td>
                    <td className="py-2.5 text-muted-foreground max-w-xs">{r.triggers}</td>
                    <td className="text-right py-2.5">
                      <Badge
                        variant="outline"
                        className={
                          r.statusColor === "emerald"
                            ? "text-emerald-600 border-emerald-500/40 bg-emerald-500/5"
                            : r.statusColor === "blue"
                            ? "text-blue-600 border-blue-500/40 bg-blue-500/5"
                            : r.statusColor === "amber"
                            ? "text-amber-600 border-amber-500/40 bg-amber-500/5"
                            : "text-rose-600 border-rose-500/40 bg-rose-500/5"
                        }
                      >
                        {r.allocation}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
