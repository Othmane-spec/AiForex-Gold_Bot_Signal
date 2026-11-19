"use client";

import React from "react";
import { DashboardTpAnalyticsSummary } from "@/lib/types";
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
  Target,
  TrendingDown,
  RotateCcw,
  Sparkles,
  Info,
  CheckCircle2,
  AlertTriangle,
} from "lucide-react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from "recharts";

interface TpAnalyticsPanelProps {
  analytics: DashboardTpAnalyticsSummary;
}

export function TpAnalyticsPanel({ analytics }: TpAnalyticsPanelProps) {
  // Format MFE distribution for Recharts
  const mfeChartData = Object.entries(analytics.mfe_distribution || {}).map(
    ([bucket, count]) => ({
      bucket,
      count,
    })
  );

  const colors = ["#ef4444", "#3b82f6", "#10b981", "#8b5cf6"];

  return (
    <div className="space-y-6">
      {/* ── Key Metrics KPI Cards ── */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-1 pt-3 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              Taux Hit TP1 (1.0R)
              <Target className="h-3.5 w-3.5 text-blue-500" />
            </CardDescription>
            <CardTitle className="text-xl font-bold text-blue-600 dark:text-blue-400">
              {Number(analytics.tp1_hit_rate).toFixed(1)}%
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-3 pt-0">
            <span className="text-[11px] text-muted-foreground">
              Objectif 1ère sécurisation
            </span>
          </CardContent>
        </Card>

        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-1 pt-3 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              Taux Hit TP2 (2.0R)
              <Target className="h-3.5 w-3.5 text-emerald-500" />
            </CardDescription>
            <CardTitle className="text-xl font-bold text-amber-500">
              {Number(analytics.tp2_hit_rate).toFixed(1)}%
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-3 pt-0">
            <span className="text-[11px] text-muted-foreground">
              {Number(analytics.tp2_hit_rate) > 0
                ? `${Number(analytics.tp2_hit_rate).toFixed(1)}% conversion`
                : "0 conversion complète"}
            </span>
          </CardContent>
        </Card>

        <Card className="border-border/60 shadow-xs bg-amber-500/5 border-amber-500/30">
          <CardHeader className="pb-1 pt-3 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              Reflux post-TP1
              <RotateCcw className="h-3.5 w-3.5 text-amber-500" />
            </CardDescription>
            <CardTitle className="text-xl font-bold text-amber-600 dark:text-amber-400">
              {Number(analytics.reversal_rate_after_tp1).toFixed(1)}%
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-3 pt-0">
            <Badge variant="outline" className="text-[10px] text-amber-600 border-amber-400/50">
              Reflux vers BE
            </Badge>
          </CardContent>
        </Card>

        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-1 pt-3 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              MFE Moyen (Max Gain)
              <Sparkles className="h-3.5 w-3.5 text-emerald-500" />
            </CardDescription>
            <CardTitle className="text-xl font-bold text-emerald-600 dark:text-emerald-400">
              {Number(analytics.average_mfe_r).toFixed(2)} R
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-3 pt-0">
            <span className="text-[11px] text-muted-foreground">
              Pic favorable moyen
            </span>
          </CardContent>
        </Card>

        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-1 pt-3 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              MAE Moyen (Max Drawdown)
              <TrendingDown className="h-3.5 w-3.5 text-rose-500" />
            </CardDescription>
            <CardTitle className="text-xl font-bold text-rose-600 dark:text-rose-400">
              {Number(analytics.average_mae_r).toFixed(2)} R
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-3 pt-0">
            <span className="text-[11px] text-muted-foreground">
              Excursion adverse max
            </span>
          </CardContent>
        </Card>
      </div>

      {/* ── Empirical Reversal Autopsy Insights ── */}
      <Alert className="border-blue-500/30 bg-blue-500/5">
        <Info className="h-4 w-4 text-blue-500 mt-0.5" />
        <AlertTitle className="text-sm font-semibold text-blue-600 dark:text-blue-400">
          Autopsie Empirique : Dynamique des Take Profits sur XAUUSD
        </AlertTitle>
        <AlertDescription className="text-xs text-muted-foreground mt-2 space-y-1.5">
          {analytics.reversal_insights && analytics.reversal_insights.length > 0 ? (
            analytics.reversal_insights.map((insight, idx) => (
              <div key={idx} className="flex items-start gap-2">
                <CheckCircle2 className="h-3.5 w-3.5 text-blue-500 mt-0.5 shrink-0" />
                <span>{insight}</span>
              </div>
            ))
          ) : (
            <p>Données d&apos;autopsie en cours de compilation...</p>
          )}
        </AlertDescription>
      </Alert>

      {/* ── Charts & Distribution Grid ── */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {/* MFE Distribution Histogram */}
        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-semibold flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-primary" />
              Distribution MFE (Maximum Favorable Excursion)
            </CardTitle>
            <CardDescription className="text-xs">
              Nombre de trades par palier d&apos;amplitude favorable atteinte
            </CardDescription>
          </CardHeader>
          <CardContent>
            {mfeChartData.length > 0 ? (
              <div className="h-[230px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={mfeChartData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                    <XAxis dataKey="bucket" tick={{ fontSize: 11 }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "hsl(var(--card))",
                        border: "1px solid hsl(var(--border))",
                        borderRadius: "6px",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="count" name="Nombre de trades" radius={[4, 4, 0, 0]}>
                      {mfeChartData.map((_, index) => (
                        <Cell key={`cell-${index}`} fill={colors[index % colors.length]} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="h-[230px] flex items-center justify-center text-xs text-muted-foreground">
                Aucune donnée de distribution MFE disponible
              </div>
            )}
            <p className="text-[11px] text-muted-foreground mt-2 text-center">
              {(() => {
                const count1to15 = analytics.mfe_distribution?.["1.0-1.5R"] || 0;
                const countOver2 = analytics.mfe_distribution?.["\u22652.0R"] || 0;
                if (countOver2 > 0) {
                  return `Constat : ${count1to15} trades ont atteint 1.0-1.5R, et ${countOver2} ont dépassé 2.0R.`;
                }
                return `Constat : ${count1to15} trades ont atteint 1.0-1.5R. Progression vers TP2 surveillée.`;
              })()}
            </p>
          </CardContent>
        </Card>

        {/* Breakdown by Strategy Table */}
        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-semibold flex items-center gap-2">
              <Target className="h-4 w-4 text-primary" />
              Taux d&apos;Atteinte TP par Stratégie
            </CardTitle>
            <CardDescription className="text-xs">
              Performance de conversion des cibles par moteur de stratégie
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-border/60 text-muted-foreground">
                    <th className="text-left py-2 font-medium">Stratégie</th>
                    <th className="text-right py-2 font-medium">Trades</th>
                    <th className="text-right py-2 font-medium">Hit TP1</th>
                    <th className="text-right py-2 font-medium">Hit TP2</th>
                    <th className="text-right py-2 font-medium">Win Rate</th>
                    <th className="text-right py-2 font-medium">Net R</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  {analytics.by_strategy && analytics.by_strategy.map((s, idx) => (
                    <tr key={idx} className="hover:bg-muted/40">
                      <td className="py-2.5 font-medium">{s.strategy_name}</td>
                      <td className="text-right py-2.5">{s.total_trades}</td>
                      <td className="text-right py-2.5 text-blue-500 font-semibold">{s.tp1_hit_rate}%</td>
                      <td className="text-right py-2.5 text-amber-500">{s.tp2_hit_rate}%</td>
                      <td className="text-right py-2.5 font-semibold">
                        <span className={s.win_rate >= 50 ? "text-emerald-500" : "text-rose-500"}>
                          {s.win_rate}%
                        </span>
                      </td>
                      <td className="text-right py-2.5 font-semibold">
                        <span className={s.net_r >= 0 ? "text-emerald-500" : "text-rose-500"}>
                          {s.net_r >= 0 ? `+${s.net_r}` : s.net_r} R
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* ── Breakdown by Session Table ── */}
      <Card className="border-border/60 shadow-xs">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-semibold flex items-center gap-2">
            <RotateCcw className="h-4 w-4 text-primary" />
            Conversion des Objectifs par Session de Trading
          </CardTitle>
          <CardDescription className="text-xs">
            Comportement des flux institutionnels selon les plages horaires (Asie, Londres, New York)
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border/60 text-muted-foreground">
                  <th className="text-left py-2 font-medium">Session de Trading</th>
                  <th className="text-right py-2 font-medium">Volume Trades</th>
                  <th className="text-right py-2 font-medium">Hit Rate TP1</th>
                  <th className="text-right py-2 font-medium">Hit Rate TP2</th>
                  <th className="text-right py-2 font-medium">Hit Rate SL</th>
                  <th className="text-right py-2 font-medium">Win Rate</th>
                  <th className="text-right py-2 font-medium">R Réalisé</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/40">
                {analytics.by_session && analytics.by_session.map((sess, idx) => (
                  <tr key={idx} className="hover:bg-muted/40">
                    <td className="py-2.5 font-medium flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-primary/70" />
                      {sess.session_name}
                    </td>
                    <td className="text-right py-2.5">{sess.total_trades}</td>
                    <td className="text-right py-2.5 text-blue-500 font-semibold">{sess.tp1_hit_rate}%</td>
                    <td className="text-right py-2.5 text-amber-500">{sess.tp2_hit_rate}%</td>
                    <td className="text-right py-2.5 text-rose-500">{sess.sl_hit_rate}%</td>
                    <td className="text-right py-2.5 font-semibold">
                      <span className={sess.win_rate >= 50 ? "text-emerald-500" : "text-rose-500"}>
                        {sess.win_rate}%
                      </span>
                    </td>
                    <td className="text-right py-2.5 font-semibold">
                      <span className={sess.net_r >= 0 ? "text-emerald-500" : "text-rose-500"}>
                        {sess.net_r >= 0 ? `+${sess.net_r}` : sess.net_r} R
                      </span>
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
