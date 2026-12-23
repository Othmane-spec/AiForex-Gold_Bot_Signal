"use client";

import React from "react";
import { DashboardTrade } from "@/lib/types";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Badge } from "@/components/ui/badge";
import { formatCurrency, formatR } from "@/lib/utils";
import {
  Clock,
  Shield,
  Target,
  ArrowUpRight,
  ArrowDownRight,
  CheckCircle2,
  XCircle,
} from "lucide-react";

interface TradeDetailSheetProps {
  trade: DashboardTrade | null;
  isOpen: boolean;
  onClose: () => void;
}

export function TradeDetailSheet({
  trade,
  isOpen,
  onClose,
}: TradeDetailSheetProps) {
  if (!trade) return null;
  const allocation = (index: number) => {
    const value = trade.partial_tp_allocations?.[index];
    return value == null ? "" : ` (${Number(value) * 100}%)`;
  };

  const isBuy = trade.direction.toUpperCase() === "BUY";
  const outcomeVariant =
    trade.outcome === "WIN"
      ? "win"
      : trade.outcome === "LOSS"
      ? "loss"
      : trade.outcome === "PARTIAL WIN"
      ? "partial"
      : trade.outcome === "BREAK EVEN"
      ? "be"
      : "open";

  return (
    <Sheet open={isOpen} onOpenChange={(open) => !open && onClose()}>
      <SheetContent side="right" className="w-full sm:max-w-md overflow-y-auto">
        <SheetHeader>
          <div className="flex items-center justify-between mt-2">
            <Badge
              variant={isBuy ? "buy" : "sell"}
              className="px-2.5 py-0.5 text-xs font-bold"
            >
              {isBuy ? (
                <ArrowUpRight className="mr-1 h-3.5 w-3.5" />
              ) : (
                <ArrowDownRight className="mr-1 h-3.5 w-3.5" />
              )}
              {trade.direction} XAUUSD
            </Badge>
            <Badge variant={outcomeVariant as any} className="text-xs px-2.5">
              {trade.outcome}
            </Badge>
          </div>
          <SheetTitle className="text-base font-semibold tracking-tight text-foreground pt-1">
            Détails de l'Exécution du Trade
          </SheetTitle>
          <div className="flex flex-col gap-0.5 pt-1">
            <span className="text-[11px] font-mono text-muted-foreground truncate">
              Trade ID: {trade.id}
            </span>
            <span className="text-[11px] font-mono text-sky-500 dark:text-sky-400 truncate">
              Signal Telegram ID: {trade.signal_id}
            </span>
          </div>
        </SheetHeader>

        <div className="space-y-4 py-4 text-xs">
          {/* Metadata Grid */}
          <div className="grid grid-cols-2 gap-2.5 rounded-lg border border-border/70 bg-secondary/20 p-3">
            <div>
              <span className="text-muted-foreground">Stratégie:</span>
              <p className="font-semibold text-foreground mt-0.5">
                {trade.strategy || "N/A"}
              </p>
            </div>
            <div>
              <span className="text-muted-foreground">Session de Trading:</span>
              <p className="font-semibold text-indigo-400 mt-0.5">
                {trade.session || "N/A"}
              </p>
            </div>
            <div>
              <span className="text-muted-foreground">Statut:</span>
              <p className="font-semibold text-foreground mt-0.5">
                {trade.status}
              </p>
            </div>
            <div>
              <span className="text-muted-foreground">Source:</span>
              <p className="font-semibold text-muted-foreground mt-0.5">
                {trade.source}{trade.simulation_version ? ` · ${trade.simulation_version}` : ""}
              </p>
            </div>
          </div>

          {trade.source === "ACTUAL" && (
            <div className="rounded-lg border border-border/70 bg-secondary/20 p-3 space-y-1">
              <p className="font-semibold">Rapprochement MT5 : {trade.reconciliation_status ?? "UNMATCHED"}</p>
              {trade.reconciliation_status === "MATCHED" ? (
                <p className="text-muted-foreground">{trade.broker_deal_count} deals vérifiés. PnL net : {trade.broker_net_pnl ?? "—"} {trade.pnl_currency}. R calculé sur le risque initial déclaré.</p>
              ) : (
                <p className="text-muted-foreground">Exécution non prouvée. Aucun résultat broker confirmé.{trade.legacy_status ? ` Statut historique conservé : ${trade.legacy_status}.` : ""}</p>
              )}
            </div>
          )}

          {/* Pricing Levels */}
          <div className="rounded-lg border border-border/70 bg-secondary/20 p-3 space-y-2">
            <h4 className="font-semibold text-foreground text-xs uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
              <Shield className="h-3.5 w-3.5 text-primary" /> Niveaux de Prix & Risque
            </h4>
            <div className="grid grid-cols-2 gap-2 pt-1">
              <div>
                <span className="text-muted-foreground">Prix d'Entrée:</span>
                <p className="font-mono font-bold text-foreground mt-0.5">
                  {trade.entry_price ? Number(trade.entry_price).toFixed(2) : "—"}
                </p>
              </div>
              <div>
                <span className="text-muted-foreground">Stop Loss (SL):</span>
                <p className="font-mono font-bold text-rose-400 mt-0.5">
                  {trade.stop_loss ? Number(trade.stop_loss).toFixed(2) : "—"}
                </p>
              </div>
            </div>
          </div>

          {/* Target Levels & Hit Status */}
          <div className="rounded-lg border border-border/70 bg-secondary/20 p-3 space-y-2.5">
            <h4 className="font-semibold text-foreground text-xs uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
              <Target className="h-3.5 w-3.5 text-primary" /> Objectifs & Paliers
            </h4>
            <div className="space-y-2 pt-1">
              {/* TP1 */}
              <div className="flex items-center justify-between border-b border-border/40 pb-1.5">
                <div>
                  <span className="font-semibold text-emerald-400">TP1{allocation(0)}:</span>
                  <span className="font-mono ml-2 text-foreground">
                    {trade.take_profit_1 ? Number(trade.take_profit_1).toFixed(2) : "—"}
                  </span>
                </div>
                <Badge variant={trade.tp1_hit === "HIT" ? "hit" : "notHit"} className="text-[10px]">
                  {trade.tp1_hit === "HIT" ? (
                    <CheckCircle2 className="h-3 w-3 mr-1 text-emerald-400" />
                  ) : (
                    <XCircle className="h-3 w-3 mr-1 text-slate-500" />
                  )}
                  TP1 {trade.tp1_hit}
                </Badge>
              </div>

              {/* TP2 */}
              {trade.take_profit_2 != null && <div className="flex items-center justify-between border-b border-border/40 pb-1.5">
                <div>
                  <span className="font-semibold text-sky-400">TP2{allocation(1)}:</span>
                  <span className="font-mono ml-2 text-foreground">
                    {trade.take_profit_2 ? Number(trade.take_profit_2).toFixed(2) : "—"}
                  </span>
                </div>
                <Badge variant={trade.tp2_hit === "HIT" ? "hit" : "notHit"} className="text-[10px]">
                  {trade.tp2_hit === "HIT" ? (
                    <CheckCircle2 className="h-3 w-3 mr-1 text-sky-400" />
                  ) : (
                    <XCircle className="h-3 w-3 mr-1 text-slate-500" />
                  )}
                  TP2 {trade.tp2_hit}
                </Badge>
              </div>}

              {/* TP3 */}
              {trade.take_profit_3 != null && <div className="flex items-center justify-between border-b border-border/40 pb-1.5">
                <div>
                  <span className="font-semibold text-indigo-400">TP3{allocation(2)}:</span>
                  <span className="font-mono ml-2 text-foreground">
                    {trade.take_profit_3 ? Number(trade.take_profit_3).toFixed(2) : "—"}
                  </span>
                </div>
                <Badge variant={trade.tp3_hit === "HIT" ? "hit" : "notHit"} className="text-[10px]">
                  {trade.tp3_hit === "HIT" ? (
                    <CheckCircle2 className="h-3 w-3 mr-1 text-indigo-400" />
                  ) : (
                    <XCircle className="h-3 w-3 mr-1 text-slate-500" />
                  )}
                  TP3 {trade.tp3_hit}
                </Badge>
              </div>}
              {trade.tp3_hit === "UNPLANNED" && (
                <p className="text-amber-500">Ancienne sortie TP3 sans objectif prévu.</p>
              )}

              {/* SL Hit */}
              <div className="flex items-center justify-between pt-0.5">
                <div>
                  <span className="font-semibold text-rose-400">SL Exécuté:</span>
                  <span className="font-mono ml-2 text-muted-foreground">
                    {trade.sl_hit}
                  </span>
                </div>
                <Badge variant={trade.sl_hit === "HIT" ? "loss" : "notHit"} className="text-[10px]">
                  SL {trade.sl_hit}
                </Badge>
              </div>
            </div>
          </div>

          {/* Realized Financial Result */}
          <div className="rounded-lg border border-border/70 bg-secondary/30 p-3 space-y-2">
            <h4 className="font-semibold text-foreground text-xs uppercase tracking-wider text-muted-foreground">
              Résultat Financier Réalisé
            </h4>
            <div className="grid grid-cols-2 gap-3 pt-1">
              <div>
                <span className="text-muted-foreground">Profit/Perte ($):</span>
                <p
                  className={`font-mono text-base font-bold mt-0.5 ${
                    Number(trade.realized_pnl) >= 0 ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  {trade.realized_pnl == null ? "Indéterminé" : formatCurrency(trade.realized_pnl)}
                </p>
              </div>
              <div>
                <span className="text-muted-foreground">Multiple R Réalisé:</span>
                <p
                  className={`font-mono text-base font-bold mt-0.5 ${
                    Number(trade.realized_r) >= 0 ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  {trade.realized_r == null ? "Indéterminé" : formatR(trade.realized_r)}
                </p>
              </div>
            </div>
          </div>

          {/* Timestamps */}
          <div className="rounded-lg border border-border/70 bg-secondary/20 p-3 space-y-1 text-muted-foreground">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1">
                <Clock className="h-3 w-3" /> Heure d'ouverture:
              </span>
              <span className="font-mono text-foreground">
                {trade.opened_at ? new Date(trade.opened_at).toLocaleString() : "—"}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1">
                <Clock className="h-3 w-3" /> Heure de clôture:
              </span>
              <span className="font-mono text-foreground">
                {trade.closed_at ? new Date(trade.closed_at).toLocaleString() : "—"}
              </span>
            </div>
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}
