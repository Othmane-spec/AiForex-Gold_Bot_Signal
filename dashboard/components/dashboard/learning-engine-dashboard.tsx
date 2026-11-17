"use client";

import React from "react";
import {
  DashboardPattern,
  DashboardRecommendation,
  DashboardTpSlScenario,
} from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { formatPercent, formatR } from "@/lib/utils";
import {
  BrainCircuit,
  FlaskConical,
  Lightbulb,
  ShieldCheck,
  ShieldAlert,
  BarChart3,
  CheckCircle2,
  XCircle,
  AlertTriangle,
} from "lucide-react";

interface LearningEngineDashboardProps {
  patterns: DashboardPattern[];
  recommendations: DashboardRecommendation[];
  backtestScenarios: DashboardTpSlScenario[];
  isLoading?: boolean;
}

export function LearningEngineDashboard({
  patterns,
  recommendations,
  backtestScenarios,
  isLoading = false,
}: LearningEngineDashboardProps) {
  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-40 text-muted-foreground text-xs">
        <BrainCircuit className="h-5 w-5 animate-pulse mr-2 text-primary" />
        Chargement du moteur d'apprentissage...
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Section: Failure Patterns */}
      <Card className="border-border/80 bg-card/70">
        <CardHeader className="py-3 px-4 border-b border-border/40">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <BrainCircuit className="h-4 w-4 text-primary" />
              <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Patterns d'Échec Détectés
              </CardTitle>
            </div>
            <Badge variant="secondary" className="text-[10px]">
              {patterns.length} pattern(s)
            </Badge>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {patterns.length === 0 ? (
            <div className="p-6 text-center text-xs text-muted-foreground">
              Aucun pattern d'échec détecté avec un support statistique suffisant (N ≥ 15).
            </div>
          ) : (
            <div className="divide-y divide-border/40">
              {patterns.map((pattern) => (
                <div key={pattern.pattern_id} className="p-4 space-y-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex-1">
                      <div className="flex items-center gap-2 mb-1">
                        <h4 className="text-sm font-semibold text-foreground">
                          {pattern.name}
                        </h4>
                        {pattern.is_statistically_significant ? (
                          <Badge variant="win" className="text-[10px] px-1.5 py-0 gap-0.5">
                            <ShieldCheck className="h-3 w-3" /> Significatif
                          </Badge>
                        ) : (
                          <Badge variant="be" className="text-[10px] px-1.5 py-0 gap-0.5">
                            <ShieldAlert className="h-3 w-3" /> Insuffisant
                          </Badge>
                        )}
                      </div>
                      <p className="text-xs text-muted-foreground leading-relaxed">
                        {pattern.description}
                      </p>
                    </div>
                    <div className="text-right flex-shrink-0">
                      <div className="text-[10px] text-muted-foreground">Support (N)</div>
                      <div
                        className={`text-sm font-bold font-mono ${
                          pattern.sample_support >= 15
                            ? "text-emerald-400"
                            : "text-amber-400"
                        }`}
                      >
                        {pattern.sample_support}
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-3 text-[11px]">
                    <div>
                      <span className="text-muted-foreground">Corrélation:</span>{" "}
                      <span className="font-mono font-semibold text-foreground">
                        {formatPercent(Number(pattern.correlation_pct))}
                      </span>
                    </div>
                    <div className="flex items-center gap-1">
                      <span className="text-muted-foreground">Stratégies:</span>
                      {pattern.affected_strategies.map((s) => (
                        <Badge key={s} variant="outline" className="text-[9px] px-1 py-0">
                          {s.replace(/_/g, " ")}
                        </Badge>
                      ))}
                    </div>
                    <div className="flex items-center gap-1">
                      <span className="text-muted-foreground">Sessions:</span>
                      {pattern.affected_sessions.map((s) => (
                        <Badge key={s} variant="session" className="text-[9px] px-1 py-0">
                          {s}
                        </Badge>
                      ))}
                    </div>
                  </div>

                  {pattern.recommendation_summary && (
                    <div className="text-[11px] bg-primary/5 border border-primary/20 rounded-md p-2 flex items-start gap-1.5">
                      <Lightbulb className="h-3.5 w-3.5 text-primary flex-shrink-0 mt-0.5" />
                      <span className="text-foreground">{pattern.recommendation_summary}</span>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Section: Strategy Improvement Recommendations */}
      <Card className="border-border/80 bg-card/70">
        <CardHeader className="py-3 px-4 border-b border-border/40">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <FlaskConical className="h-4 w-4 text-amber-400" />
              <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Recommandations d'Amélioration (Shadow Mode)
              </CardTitle>
            </div>
            <Badge variant="secondary" className="text-[10px]">
              {recommendations.length} recommandation(s)
            </Badge>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {recommendations.length === 0 ? (
            <div className="p-6 text-center text-xs text-muted-foreground">
              Aucune recommandation de paramètre. L'apprentissage nécessite davantage de données historiques.
            </div>
          ) : (
            <div className="overflow-x-auto table-scrollbar">
              <table className="w-full text-left text-xs">
                <thead className="bg-secondary/50 border-b border-border/80 text-muted-foreground">
                  <tr>
                    <th className="p-2.5 font-medium whitespace-nowrap">Stratégie</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">Paramètre</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">Actuel → Proposé</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">WR In-Sample</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">WR Out-of-Sample</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">PF In-Sample</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">PF Out-of-Sample</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">Statut</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  {recommendations.map((rec) => (
                    <tr key={rec.recommendation_id} className="hover:bg-accent/40 transition-colors">
                      <td className="p-2.5 font-medium text-foreground">
                        {rec.strategy_name.replace(/_/g, " ")}
                      </td>
                      <td className="p-2.5 text-muted-foreground font-mono">
                        {rec.parameter_name}
                      </td>
                      <td className="p-2.5">
                        <span className="text-muted-foreground font-mono">{rec.current_value}</span>
                        <span className="mx-1.5 text-primary">→</span>
                        <span className="text-primary font-mono font-bold">{rec.recommended_value}</span>
                      </td>
                      <td className="p-2.5 font-mono text-foreground">
                        {formatPercent(rec.in_sample_win_rate)}
                      </td>
                      <td className="p-2.5 font-mono text-foreground">
                        {formatPercent(rec.out_of_sample_win_rate)}
                      </td>
                      <td className="p-2.5 font-mono text-foreground">
                        {Number(rec.in_sample_profit_factor).toFixed(2)}
                      </td>
                      <td className="p-2.5 font-mono text-foreground">
                        {Number(rec.out_of_sample_profit_factor).toFixed(2)}
                      </td>
                      <td className="p-2.5">
                        {rec.approved ? (
                          <Badge variant="win" className="text-[10px] px-1.5 py-0 gap-0.5">
                            <CheckCircle2 className="h-3 w-3" /> Approuvé
                          </Badge>
                        ) : rec.requires_human_approval ? (
                          <Badge variant="open" className="text-[10px] px-1.5 py-0 gap-0.5">
                            <AlertTriangle className="h-3 w-3" /> En Attente
                          </Badge>
                        ) : (
                          <Badge variant="notHit" className="text-[10px] px-1.5 py-0 gap-0.5">
                            <XCircle className="h-3 w-3" /> Rejeté
                          </Badge>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Section: TP/SL Backtest Scenarios */}
      <Card className="border-border/80 bg-card/70">
        <CardHeader className="py-3 px-4 border-b border-border/40">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <BarChart3 className="h-4 w-4 text-sky-400" />
              <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Scénarios de Backtest TP / SL Comparatifs
              </CardTitle>
            </div>
            <Badge variant="secondary" className="text-[10px]">
              {backtestScenarios.length} scénario(s)
            </Badge>
          </div>
        </CardHeader>
        <CardContent className="p-0">
          {backtestScenarios.length === 0 ? (
            <div className="p-6 text-center text-xs text-muted-foreground">
              Aucun scénario de backtest disponible. Données insuffisantes.
            </div>
          ) : (
            <div className="overflow-x-auto table-scrollbar">
              <table className="w-full text-left text-xs">
                <thead className="bg-secondary/50 border-b border-border/80 text-muted-foreground">
                  <tr>
                    <th className="p-2.5 font-medium whitespace-nowrap">Scénario</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">Allocations TP</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">Gestion SL</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">Trades</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">Win Rate</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">Net R</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">PF</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">TP1 %</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">TP2 %</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">TP3 %</th>
                    <th className="p-2.5 font-medium whitespace-nowrap">SL %</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  {backtestScenarios.map((scenario) => {
                    const isPositive = Number(scenario.net_r) >= 0;
                    return (
                      <tr
                        key={scenario.scenario_name}
                        className="hover:bg-accent/40 transition-colors"
                      >
                        <td className="p-2.5 font-semibold text-foreground whitespace-nowrap">
                          {scenario.scenario_name}
                        </td>
                        <td className="p-2.5 font-mono text-muted-foreground">
                          {scenario.allocations.map((a) => `${Math.round(Number(a) * 100)}%`).join(" / ")}
                        </td>
                        <td className="p-2.5">
                          <Badge variant="secondary" className="text-[10px] px-1.5 py-0">
                            {scenario.sl_management_mode.replace(/_/g, " ")}
                          </Badge>
                        </td>
                        <td className="p-2.5 font-mono text-foreground">{scenario.total_trades}</td>
                        <td className="p-2.5 font-mono text-foreground">
                          {formatPercent(scenario.win_rate)}
                        </td>
                        <td
                          className={`p-2.5 font-mono font-bold ${
                            isPositive ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {formatR(scenario.net_r)}
                        </td>
                        <td className="p-2.5 font-mono text-foreground">
                          {Number(scenario.profit_factor).toFixed(2)}
                        </td>
                        <td className="p-2.5 font-mono text-emerald-400">
                          {formatPercent(scenario.tp1_hit_rate)}
                        </td>
                        <td className="p-2.5 font-mono text-sky-400">
                          {formatPercent(scenario.tp2_hit_rate)}
                        </td>
                        <td className="p-2.5 font-mono text-indigo-400">
                          {formatPercent(scenario.tp3_hit_rate)}
                        </td>
                        <td className="p-2.5 font-mono text-rose-400">
                          {formatPercent(scenario.sl_hit_rate)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
