"use client";

import React from "react";
import { DashboardSignalQualityReport } from "@/lib/types";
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
  CheckCircle2,
  ShieldAlert,
  BarChart2,
  Sliders,
  Scale,
  Sparkles,
  Info,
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

interface SignalQualityPanelProps {
  report: DashboardSignalQualityReport;
}

export function SignalQualityPanel({ report }: SignalQualityPanelProps) {
  // Calibration buckets data for chart
  const calibrationChartData = (report.buckets || []).map((b) => ({
    range: b.score_range,
    winRate: Number(b.win_rate),
    total: b.total_signals,
    avgR: Number(b.average_r),
  }));

  // Dynamic best threshold calculation
  const qualifiedBuckets = [...(report.buckets || [])].filter((b) => Number(b.total_signals) > 0);
  const bestBucket = qualifiedBuckets.sort((a, b) => Number(b.win_rate) - Number(a.win_rate))[0];
  const recommendedThreshold = bestBucket
    ? `\u2265 ${bestBucket.score_range.split("-")[0]}%`
    : "\u2265 70.0%";
  const thresholdSubtitle = bestBucket
    ? `Taux de gain ${Number(bestBucket.win_rate).toFixed(1)}% (${bestBucket.total_signals} signaux)`
    : "Seuil de validation du Risk Engine";

  // Dynamic calibration summary text
  const topWinningBucket = (report.buckets || []).find((b) => Number(b.win_rate) > 0);
  const calibrationSummary = topWinningBucket
    ? `Meilleure performance observée sur la tranche ${topWinningBucket.score_range}% (${Number(topWinningBucket.win_rate).toFixed(1)}% de réussite).`
    : "Distribution de calibration des signaux par tranche de score.";

  // Rejections data for chart
  const rejectionsChartData = Object.entries(report.rejections_by_reason || {}).map(
    ([reason, count]) => ({
      reason: reason.length > 32 ? reason.substring(0, 32) + "..." : reason,
      fullReason: reason,
      count,
    })
  );

  const topRejection = rejectionsChartData[0];
  const rejectionSummary = topRejection
    ? `Filtre principal de protection : ${topRejection.reason} (${topRejection.count} signaux invalidés).`
    : "Le Risk Engine fail-closed a sécurisé les expositions de marché.";

  const colors = ["#ef4444", "#3b82f6", "#10b981", "#8b5cf6"];

  return (
    <div className="space-y-6">
      {/* ── Key Indicators KPI Grid ── */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-1 pt-3 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              Corrélation de Pearson (r)
              <Scale className="h-3.5 w-3.5 text-primary" />
            </CardDescription>
            <CardTitle className="text-xl font-bold flex items-center gap-1.5">
              <span>{Number(report.correlation_coefficient).toFixed(3)}</span>
              <Badge
                variant={report.correlation_coefficient > 0 ? "default" : "destructive"}
                className="text-[10px] ml-1"
              >
                {report.correlation_coefficient > 0 ? "+ Positive" : "- Négative"}
              </Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-3 pt-0">
            <span className="text-[11px] text-muted-foreground">
              Score de confluence vs R réalisé
            </span>
          </CardContent>
        </Card>

        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-1 pt-3 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              Signaux Évalués
              <BarChart2 className="h-3.5 w-3.5 text-blue-500" />
            </CardDescription>
            <CardTitle className="text-xl font-bold text-blue-600 dark:text-blue-400">
              {report.total_evaluated}
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-3 pt-0">
            <span className="text-[11px] text-muted-foreground">
              Trades clos avec audit complet
            </span>
          </CardContent>
        </Card>

        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-1 pt-3 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              Filtres Risque Déclenchés
              <ShieldAlert className="h-3.5 w-3.5 text-amber-500" />
            </CardDescription>
            <CardTitle className="text-xl font-bold text-amber-500">
              {Object.values(report.rejections_by_reason || {}).reduce((a, b) => a + b, 0)}
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-3 pt-0">
            <span className="text-[11px] text-muted-foreground">
              Rejets préventifs Risk Engine
            </span>
          </CardContent>
        </Card>

        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-1 pt-3 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              Seuil de Confiance Recommandé
              <Sparkles className="h-3.5 w-3.5 text-emerald-500" />
            </CardDescription>
            <CardTitle className="text-xl font-bold text-emerald-600 dark:text-emerald-400">
              {recommendedThreshold}
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-3 pt-0">
            <span className="text-[11px] text-muted-foreground">
              {thresholdSubtitle}
            </span>
          </CardContent>
        </Card>
      </div>

      {/* ── Recommendation Alert ── */}
      <Alert className="border-emerald-500/30 bg-emerald-500/5 shadow-xs">
        <CheckCircle2 className="h-4 w-4 text-emerald-500 mt-0.5" />
        <AlertTitle className="text-sm font-semibold text-emerald-600 dark:text-emerald-400">
          Calibration Validée : Impact Prédictif du Score de Confluence
        </AlertTitle>
        <AlertDescription className="text-xs text-muted-foreground mt-1.5 leading-relaxed">
          {report.recommendation}
        </AlertDescription>
      </Alert>

      {/* ── Calibration & Rejections Charts Grid ── */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {/* Score Calibration Curve */}
        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-semibold flex items-center gap-2">
              <Sliders className="h-4 w-4 text-primary" />
              Courbe de Calibration (Score vs Win Rate)
            </CardTitle>
            <CardDescription className="text-xs">
              Pourcentage de réussite par tranche de score de confiance
            </CardDescription>
          </CardHeader>
          <CardContent>
            {calibrationChartData.length > 0 ? (
              <div className="h-[230px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={calibrationChartData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                    <XAxis dataKey="range" tick={{ fontSize: 11 }} />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "hsl(var(--card))",
                        border: "1px solid hsl(var(--border))",
                        borderRadius: "6px",
                        fontSize: "12px",
                      }}
                      formatter={(val: any) => [`${val}%`, "Win Rate"]}
                    />
                    <Bar dataKey="winRate" name="Win Rate (%)" radius={[4, 4, 0, 0]}>
                      {calibrationChartData.map((entry, index) => (
                        <Cell
                          key={`cell-${index}`}
                          fill={entry.winRate > 0 ? "#10b981" : "#ef4444"}
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="h-[230px] flex items-center justify-center text-xs text-muted-foreground">
                Aucune donnée de calibration disponible.
              </div>
            )}
            <p className="text-[11px] text-muted-foreground mt-2 text-center">
              {calibrationSummary}
            </p>
          </CardContent>
        </Card>

        {/* Risk Filter Rejections Chart */}
        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-semibold flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-primary" />
              Motifs de Rejet du Risk Engine
            </CardTitle>
            <CardDescription className="text-xs">
              Analyse des filtres de sécurité ayant invalidé des configurations avant diffusion
            </CardDescription>
          </CardHeader>
          <CardContent>
            {rejectionsChartData.length > 0 ? (
              <div className="h-[230px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={rejectionsChartData} layout="vertical" margin={{ top: 10, right: 10, left: 10, bottom: 0 }}>
                    <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} />
                    <YAxis dataKey="reason" type="category" width={140} tick={{ fontSize: 10 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "hsl(var(--card))",
                        border: "1px solid hsl(var(--border))",
                        borderRadius: "6px",
                        fontSize: "12px",
                      }}
                      formatter={(val: any, _name: any, item: any) => [
                        val,
                        item?.payload?.fullReason || "Rejet",
                      ]}
                    />
                    <Bar dataKey="count" name="Rejets" fill="#f59e0b" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="h-[230px] flex items-center justify-center text-xs text-muted-foreground">
                Aucun rejet de risque enregistré dans la période.
              </div>
            )}
            <p className="text-[11px] text-muted-foreground mt-2 text-center">
              {rejectionSummary}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* ── Calibration Cohorts Table ── */}
      <Card className="border-border/60 shadow-xs">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-semibold flex items-center gap-2">
            <Info className="h-4 w-4 text-primary" />
            Tableau Détaillé des Cohortes de Score
          </CardTitle>
          <CardDescription className="text-xs">
            Performance réelle et espérance mathématique par niveau de certitude
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border/60 text-muted-foreground">
                  <th className="text-left py-2 font-medium">Tranche de Score</th>
                  <th className="text-right py-2 font-medium">Signaux Évalués</th>
                  <th className="text-right py-2 font-medium">Taux de Réussite (Win Rate)</th>
                  <th className="text-right py-2 font-medium">R Réalisé Moyen</th>
                  <th className="text-right py-2 font-medium">Profit Factor</th>
                  <th className="text-right py-2 font-medium">Statut de Fiabilité</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/40">
                {report.buckets.map((b, idx) => (
                  <tr key={idx} className="hover:bg-muted/40">
                    <td className="py-2.5 font-semibold text-foreground/90">{b.score_range}</td>
                    <td className="text-right py-2.5">{b.total_signals}</td>
                    <td className="text-right py-2.5 font-semibold">
                      <span className={b.win_rate > 0 ? "text-emerald-500" : "text-rose-500"}>
                        {Number(b.win_rate).toFixed(1)}%
                      </span>
                    </td>
                    <td className="text-right py-2.5 font-semibold">
                      <span className={b.average_r >= 0 ? "text-emerald-500" : "text-rose-500"}>
                        {b.average_r >= 0 ? `+${b.average_r}` : b.average_r} R
                      </span>
                    </td>
                    <td className="text-right py-2.5">{b.profit_factor}</td>
                    <td className="text-right py-2.5">
                      <Badge
                        variant="outline"
                        className={
                          b.win_rate > 40
                            ? "text-emerald-600 border-emerald-500/40 bg-emerald-500/5"
                            : b.total_signals === 0
                            ? "text-muted-foreground border-border"
                            : "text-rose-600 border-rose-500/40 bg-rose-500/5"
                        }
                      >
                        {b.win_rate > 40
                          ? "Robuste (Actif)"
                          : b.total_signals === 0
                          ? "Pas d'occurrence"
                          : "Non recommandé"}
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
