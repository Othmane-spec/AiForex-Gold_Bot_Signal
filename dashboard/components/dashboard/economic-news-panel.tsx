"use client";

import React, { useMemo } from "react";
import { ColumnDef } from "@tanstack/react-table";
import {
  DashboardEconomicEvent,
  DashboardNewsSummary,
} from "@/lib/types";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { DataTable } from "@/components/data-table/data-table";
import { DataTableColumnHeader } from "@/components/data-table/data-table-column-header";
import {
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
  TrendingDown,
  Scale,
  AlertTriangle,
  Flame,
  Clock,
  Sparkles,
  Layers,
  Calendar,
} from "lucide-react";

interface EconomicNewsPanelProps {
  summary: DashboardNewsSummary;
}

function getImpactBadge(impact: string) {
  switch (impact.toUpperCase()) {
    case "HIGH":
      return (
        <Badge variant="destructive" className="font-semibold gap-1 px-2 py-0.5">
          <Flame className="h-3 w-3" /> HIGH
        </Badge>
      );
    case "MEDIUM":
      return (
        <Badge className="bg-amber-500/20 text-amber-600 dark:text-amber-400 border-amber-500/40 font-semibold gap-1 px-2 py-0.5">
          MEDIUM
        </Badge>
      );
    default:
      return (
        <Badge variant="secondary" className="font-normal px-2 py-0.5">
          LOW
        </Badge>
      );
  }
}

function getBiasBadge(bias: string | null | undefined) {
  if (!bias) return <Badge variant="secondary">N/A</Badge>;
  const b = bias.toUpperCase();
  if (b.includes("BULLISH")) {
    return (
      <Badge className="bg-emerald-500/20 text-emerald-600 dark:text-emerald-400 border-emerald-500/40 font-semibold gap-1">
        <TrendingUp className="h-3 w-3" /> {bias}
      </Badge>
    );
  }
  if (b.includes("BEARISH")) {
    return (
      <Badge className="bg-rose-500/20 text-rose-600 dark:text-rose-400 border-rose-500/40 font-semibold gap-1">
        <TrendingDown className="h-3 w-3" /> {bias}
      </Badge>
    );
  }
  if (b.includes("UNCERTAINTY")) {
    return (
      <Badge className="bg-amber-500/20 text-amber-600 dark:text-amber-400 border-amber-500/40 font-semibold gap-1">
        <AlertTriangle className="h-3 w-3" /> {bias}
      </Badge>
    );
  }
  return (
    <Badge variant="secondary" className="gap-1">
      <Scale className="h-3 w-3" /> {bias}
    </Badge>
  );
}

export function EconomicNewsPanel({ summary }: EconomicNewsPanelProps) {
  const {
    current_sentiment,
    active_restrictions,
    upcoming_events,
    recent_events,
    is_trading_blocked,
    blocked_reason,
    alignment_stats,
  } = summary;

  // Table columns for upcoming events
  const columns = useMemo<ColumnDef<DashboardEconomicEvent>[]>(
    () => [
      {
        accessorKey: "title",
        header: ({ column }) => (
          <DataTableColumnHeader column={column} title="Événement Macro (USD)" />
        ),
        cell: ({ row }) => (
          <div className="flex flex-col">
            <span className="font-semibold text-foreground">
              {row.original.title}
            </span>
            <span className="text-xs text-muted-foreground">
              {row.original.currency} • Source: Forex Factory
            </span>
          </div>
        ),
      },
      {
        accessorKey: "impact_level",
        header: ({ column }) => (
          <DataTableColumnHeader column={column} title="Impact" />
        ),
        cell: ({ row }) => getImpactBadge(row.original.impact_level),
      },
      {
        accessorKey: "scheduled_at",
        header: ({ column }) => (
          <DataTableColumnHeader column={column} title="Date & Heure UTC" />
        ),
        cell: ({ row }) => {
          const d = new Date(row.original.scheduled_at);
          return (
            <div className="flex flex-col text-xs font-mono">
              <span>{d.toLocaleDateString("fr-FR", { day: "2-digit", month: "short", year: "numeric" })}</span>
              <span className="text-muted-foreground">{d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC</span>
            </div>
          );
        },
      },
      {
        accessorKey: "previous_raw",
        header: "Précédent",
        cell: ({ row }) => (
          <span className="font-mono text-xs">{row.original.previous_raw || "—"}</span>
        ),
      },
      {
        accessorKey: "forecast_raw",
        header: "Prévision",
        cell: ({ row }) => (
          <span className="font-mono text-xs font-medium text-blue-600 dark:text-blue-400">
            {row.original.forecast_raw || "—"}
          </span>
        ),
      },
      {
        accessorKey: "actual_raw",
        header: "Actuel",
        cell: ({ row }) => (
          <span className="font-mono text-xs font-bold text-foreground">
            {row.original.actual_raw || "En attente ⏳"}
          </span>
        ),
      },
      {
        accessorKey: "status",
        header: "Statut",
        cell: ({ row }) => (
          <Badge variant="outline" className="text-[10px] uppercase">
            {row.original.status}
          </Badge>
        ),
      },
    ],
    []
  );

  return (
    <div className="space-y-6">
      {/* ── Status Banner (Fail-Closed News Risk Gate) ── */}
      {is_trading_blocked ? (
        <Alert variant="destructive" className="border-rose-500/50 bg-rose-500/10">
          <ShieldAlert className="h-5 w-5 text-rose-500" />
          <AlertTitle className="text-sm font-bold flex items-center gap-2">
            PÉRIODE DE RESTRICTION / BLACKOUT NEWS ACTIVE (XAU/USD BLOQUÉ)
          </AlertTitle>
          <AlertDescription className="text-xs text-rose-300 mt-1">
            {blocked_reason || "Un événement macroéconomique majeur est en cours ou le marché est en attente de stabilisation."}
            <span className="block mt-1 font-mono text-[11px] text-muted-foreground">
              Les signaux d&apos;entrée sont temporairement suspendus pour protéger le capital contre les mèches de liquidité et le slippage.
            </span>
          </AlertDescription>
        </Alert>
      ) : (
        <Alert className="border-emerald-500/30 bg-emerald-500/5">
          <ShieldCheck className="h-5 w-5 text-emerald-500" />
          <AlertTitle className="text-sm font-semibold text-emerald-600 dark:text-emerald-400 flex items-center gap-2">
            SURVEILLANCE FONDAMENTALE XAU/USD : TRADING ACTIF
          </AlertTitle>
          <AlertDescription className="text-xs text-muted-foreground mt-0.5">
            Aucun blackout actif. Le calendrier économique US est sous surveillance continue et les conditions de spread/volatilité sont conformes.
          </AlertDescription>
        </Alert>
      )}

      {/* ── KPI Macro Metrics ── */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        {/* Card 1: Biais Fondamental Gold */}
        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-2 pt-4 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              Biais Fondamental Gold
              <Sparkles className="h-4 w-4 text-amber-500" />
            </CardDescription>
            <div className="mt-1">{getBiasBadge(current_sentiment.current_bias)}</div>
          </CardHeader>
          <CardContent className="px-4 pb-4 pt-1">
            <div className="flex items-center justify-between text-xs">
              <span className="text-muted-foreground">Score Macro Net :</span>
              <span className="font-mono font-bold text-foreground">
                {current_sentiment.net_score > 0 ? `+${current_sentiment.net_score}` : current_sentiment.net_score}/100
              </span>
            </div>
            <div className="text-[11px] text-muted-foreground mt-1 truncate">
              Régime : {current_sentiment.regime.replace(/_/g, " ")}
            </div>
          </CardContent>
        </Card>

        {/* Card 2: Statut de Trading */}
        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-2 pt-4 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              Statut du Risque News
              <Clock className="h-4 w-4 text-blue-500" />
            </CardDescription>
            <CardTitle className="text-base font-bold">
              {is_trading_blocked ? (
                <span className="text-rose-500">BLOCKED (Blackout)</span>
              ) : (
                <span className="text-emerald-500">CLEAR (Normal)</span>
              )}
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-4 pt-1">
            <div className="text-xs text-muted-foreground">
              {active_restrictions.length > 0
                ? `${active_restrictions.length} restriction(s) active(s)`
                : "Fenêtres de blackout prêtes"}
            </div>
            <div className="text-[11px] text-muted-foreground mt-1">
              Blackout High : 30m av / 30m ap
            </div>
          </CardContent>
        </Card>

        {/* Card 3: Événements à Venir */}
        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-2 pt-4 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              Événements US Surveillés
              <Calendar className="h-4 w-4 text-purple-500" />
            </CardDescription>
            <CardTitle className="text-2xl font-bold font-mono">
              {upcoming_events.length}
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-4 pt-1">
            <div className="text-xs text-muted-foreground">
              Prochains 7 jours (USD uniquement)
            </div>
            <div className="text-[11px] text-purple-400 mt-1">
              {upcoming_events.filter((e) => e.impact_level === "HIGH").length} annonces High Impact
            </div>
          </CardContent>
        </Card>

        {/* Card 4: Synergie Technique / Fondamentale */}
        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-2 pt-4 px-4">
            <CardDescription className="text-xs flex items-center justify-between">
              Alignement Tech / Macro
              <Layers className="h-4 w-4 text-emerald-500" />
            </CardDescription>
            <CardTitle className="text-2xl font-bold font-mono">
              {alignment_stats.aligned_ratio_pct}%
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-4 pt-1">
            <div className="text-xs text-muted-foreground">
              {alignment_stats.aligned_count} alignés sur {alignment_stats.total_correlated_signals || 0} signaux
            </div>
            <div className="text-[11px] text-muted-foreground mt-1">
              Bloqués par news : {alignment_stats.blocked_count}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* ── Table: Calendrier des Événements Économiques US ── */}
      <Card className="border-border/60 shadow-xs">
        <CardHeader className="pb-3 pt-4 px-4">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-2">
            <div>
              <CardTitle className="text-base font-semibold flex items-center gap-2">
                <Calendar className="h-4 w-4 text-primary" />
                Calendrier Économique US & Événements Clés XAU/USD
              </CardTitle>
              <CardDescription className="text-xs mt-0.5">
                Surveillance exclusive des annonces US (CPI, PCE, NFP, Taux Fed, PIB, ISM) influençant l&apos;Or.
              </CardDescription>
            </div>
            <Badge variant="outline" className="text-xs font-mono self-start md:self-center">
              Forex Factory Live Feed
            </Badge>
          </div>
        </CardHeader>
        <CardContent className="px-4 pb-4 pt-0">
          <DataTable
            columns={columns}
            data={upcoming_events}
            searchColumn="title"
            searchPlaceholder="Filtrer un événement (CPI, NFP, FOMC, ISM...)"
          />
        </CardContent>
      </Card>

      {/* ── Grid: Dernières Publications & Analyses d'Impact ── */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-3 pt-4 px-4">
            <CardTitle className="text-sm font-semibold flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-amber-500" />
              Derniers Impacts Macro Évalués
            </CardTitle>
            <CardDescription className="text-xs">
              Analyse de l&apos;écart Prévision vs Actuel et répercussion sur la politique Fed.
            </CardDescription>
          </CardHeader>
          <CardContent className="px-4 pb-4 pt-0 space-y-3">
            {recent_events.length === 0 ? (
              <div className="text-xs text-muted-foreground py-6 text-center">
                Aucune publication récente dans la fenêtre d&apos;analyse (48h).
              </div>
            ) : (
              recent_events.slice(0, 5).map((e) => (
                <div
                  key={e.id}
                  className="p-2.5 rounded-lg border border-border/50 bg-muted/20 space-y-1.5"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-xs text-foreground">
                      {e.title}
                    </span>
                    {getBiasBadge(e.gold_bias)}
                  </div>
                  <div className="flex items-center gap-3 text-xs font-mono text-muted-foreground">
                    <span>Prév : {e.forecast_raw || "—"}</span>
                    <span>Actuel : <strong className="text-foreground">{e.actual_raw || "—"}</strong></span>
                    {e.fundamental_score !== null && e.fundamental_score !== undefined && (
                      <span className="ml-auto font-semibold">
                        Score : {e.fundamental_score > 0 ? `+${e.fundamental_score}` : e.fundamental_score}
                      </span>
                    )}
                  </div>
                  {e.narrative && (
                    <p className="text-[11px] text-muted-foreground leading-relaxed">
                      {e.narrative}
                    </p>
                  )}
                </div>
              ))
            )}
          </CardContent>
        </Card>

        {/* Card: Règles de Gestion du Risque de Nouvelles */}
        <Card className="border-border/60 shadow-xs">
          <CardHeader className="pb-3 pt-4 px-4">
            <CardTitle className="text-sm font-semibold flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-blue-500" />
              Politique de Blackout & Stabilisation
            </CardTitle>
            <CardDescription className="text-xs">
              Protocoles de sécurité automatique garantissant l&apos;intégrité des signaux.
            </CardDescription>
          </CardHeader>
          <CardContent className="px-4 pb-4 pt-0 space-y-3 text-xs text-muted-foreground">
            <div className="p-2.5 rounded-lg border border-border/50 bg-muted/20 space-y-1">
              <div className="font-semibold text-foreground flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-rose-500 inline-block" />
                Événements Majeurs (CPI, NFP, FOMC)
              </div>
              <p className="text-[11px]">
                Blackout étendu de <strong>45 minutes avant</strong> et <strong>45 minutes après</strong>.
                Aucun signal n&apos;est émis durant cette période critique.
              </p>
            </div>

            <div className="p-2.5 rounded-lg border border-border/50 bg-muted/20 space-y-1">
              <div className="font-semibold text-foreground flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-amber-500 inline-block" />
                Événements Standard (PCE, PIB, ISM, Ventes)
              </div>
              <p className="text-[11px]">
                Blackout de <strong>30 minutes avant</strong> et <strong>30 minutes après</strong>.
              </p>
            </div>

            <div className="p-2.5 rounded-lg border border-border/50 bg-muted/20 space-y-1">
              <div className="font-semibold text-foreground flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-emerald-500 inline-block" />
                Vérification de Stabilisation Post-Annonce
              </div>
              <p className="text-[11px]">
                La reprise ne s&apos;effectue pas aveuglément à la fin du compte à rebours : le bot valide que le spread est $\le 3.5$ pips et que la volatilité (ratio ATR M15) s&apos;est apaisée.
              </p>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
