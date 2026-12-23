"use client";

import * as React from "react";
import { Search, Eye } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { DashboardSignal, DashboardTrade } from "@/lib/types";
import { calculateTradePips, fmtPrice, formatCurrency, toNum } from "@/lib/trading-utils";

interface TradingSignalsViewProps {
  signals: DashboardSignal[];
  trades: DashboardTrade[];
  onSelectTrade?: (trade: DashboardTrade) => void;
}

export function TradingSignalsView({
  signals,
  trades,
  onSelectTrade,
}: TradingSignalsViewProps) {
  const [search, setSearch] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState("ALL");
  const [directionFilter, setDirectionFilter] = React.useState("ALL");
  const [selectedSignal, setSelectedSignal] =
    React.useState<DashboardSignal | null>(null);

  const tradesBySignalId = React.useMemo(() => {
    const map = new Map<string, DashboardTrade[]>();
    for (const t of trades) {
      const list = map.get(t.signal_id) ?? [];
      list.push(t);
      map.set(t.signal_id, list);
    }
    return map;
  }, [trades]);

  const filtered = React.useMemo(() => {
    const q = search.trim().toLowerCase();
    return signals.filter((s) => {
      if (statusFilter !== "ALL" && s.status !== statusFilter) return false;
      if (directionFilter !== "ALL" && s.direction !== directionFilter) {
        return false;
      }
      if (q) {
        const hay = `${s.id} ${s.direction} ${s.timeframe} ${s.status} ${s.risk_decision ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [signals, search, statusFilter, directionFilter]);

  const linkedTrades = selectedSignal
    ? tradesBySignalId.get(selectedSignal.id) ?? []
    : [];

  return (
    <div className="space-y-4">
      <div className="rounded-xl border bg-card">
        <div className="p-5 border-b flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold">XAUUSD Trading Signals</h2>
            <p className="text-xs text-muted-foreground">
              {filtered.length} signals • Click any row to inspect full details
              &amp; linked trades
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative w-full sm:w-56">
              <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 size-3.5 text-muted-foreground" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search signal ID, decision..."
                className="h-8 pl-8 text-xs"
              />
            </div>

            <Select value={directionFilter} onValueChange={setDirectionFilter}>
              <SelectTrigger className="h-8 w-[110px] text-xs">
                <SelectValue placeholder="Direction" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Sides</SelectItem>
                <SelectItem value="BUY">BUY</SelectItem>
                <SelectItem value="SELL">SELL</SelectItem>
              </SelectContent>
            </Select>

            <Select value={statusFilter} onValueChange={setStatusFilter}>
              <SelectTrigger className="h-8 w-[130px] text-xs">
                <SelectValue placeholder="Status" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="ALL">All Status</SelectItem>
                <SelectItem value="SENT">SENT</SelectItem>
                <SelectItem value="REJECTED">REJECTED</SelectItem>
                <SelectItem value="ACCEPTED">ACCEPTED</SelectItem>
                <SelectItem value="EXECUTED">EXECUTED</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Signal ID</TableHead>
              <TableHead>Direction</TableHead>
              <TableHead>Entry Zone</TableHead>
              <TableHead>Take Profit</TableHead>
              <TableHead>Stop Loss</TableHead>
              <TableHead>TF</TableHead>
              <TableHead>AI Consensus</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Created</TableHead>
              <TableHead className="text-right">Details</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {filtered.length === 0 ? (
              <TableRow>
                <TableCell
                  colSpan={10}
                  className="h-24 text-center text-muted-foreground"
                >
                  No signals found matching your filters.
                </TableCell>
              </TableRow>
            ) : (
              filtered.map((sig) => {
                const linkedCount = tradesBySignalId.get(sig.id)?.length ?? 0;
                return (
                  <TableRow
                    key={sig.id}
                    onClick={() => setSelectedSignal(sig)}
                    className="cursor-pointer"
                  >
                    <TableCell className="font-mono text-xs whitespace-nowrap">
                      {sig.id.slice(0, 8)}
                      {linkedCount > 0 && (
                        <span className="ml-1.5 text-[10px] text-emerald-500 font-semibold">
                          • {linkedCount}T
                        </span>
                      )}
                    </TableCell>
                    <TableCell>
                      <Badge
                        variant="outline"
                        className={
                          sig.direction === "BUY"
                            ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-500"
                            : "border-red-500/40 bg-red-500/10 text-red-500"
                        }
                      >
                        {sig.direction}
                      </Badge>
                    </TableCell>
                    <TableCell className="font-mono text-xs whitespace-nowrap">
                      {fmtPrice(sig.entry_min)} – {fmtPrice(sig.entry_max)}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-emerald-500 whitespace-nowrap">
                      {fmtPrice(sig.take_profit)}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-red-500 whitespace-nowrap">
                      {fmtPrice(sig.stop_loss)}
                    </TableCell>
                    <TableCell className="text-xs">{sig.timeframe}</TableCell>
                    <TableCell className="text-xs max-w-[180px] truncate text-muted-foreground">
                      {sig.confidence != null
                        ? `${Number(sig.confidence).toFixed(0)}% • `
                        : ""}
                      {sig.risk_decision ?? "VALID"}
                    </TableCell>
                    <TableCell>
                      <Badge
                        variant="outline"
                        className={
                          sig.status === "REJECTED"
                            ? "border-red-500/40 text-red-500"
                            : "border-emerald-500/40 text-emerald-500"
                        }
                      >
                        {sig.status}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                      {new Date(sig.generated_at).toLocaleString("en-GB", {
                        month: "short",
                        day: "2-digit",
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </TableCell>
                    <TableCell className="text-right">
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="size-7"
                        onClick={(e) => {
                          e.stopPropagation();
                          setSelectedSignal(sig);
                        }}
                      >
                        <Eye className="size-3.5" />
                      </Button>
                    </TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </div>

      {/* Signal Detail Sheet */}
      <Sheet
        open={selectedSignal !== null}
        onOpenChange={(open) => {
          if (!open) setSelectedSignal(null);
        }}
      >
        <SheetContent className="w-full sm:max-w-lg overflow-y-auto">
          {selectedSignal && (
            <div className="space-y-6">
              <SheetHeader>
                <SheetTitle className="flex items-center gap-2">
                  <span>Signal #{selectedSignal.id.slice(0, 8)}</span>
                  <Badge
                    variant="outline"
                    className={
                      selectedSignal.direction === "BUY"
                        ? "border-emerald-500/40 text-emerald-500"
                        : "border-red-500/40 text-red-500"
                    }
                  >
                    {selectedSignal.direction}
                  </Badge>
                </SheetTitle>
              </SheetHeader>

              <div className="grid grid-cols-2 gap-3 text-sm rounded-lg border p-4 bg-muted/20">
                <div>
                  <p className="text-xs text-muted-foreground">Symbol / TF</p>
                  <p className="font-semibold">
                    {selectedSignal.symbol} • {selectedSignal.timeframe}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">Status</p>
                  <p className="font-semibold">{selectedSignal.status}</p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">Entry Zone</p>
                  <p className="font-mono">
                    {fmtPrice(selectedSignal.entry_min)} –{" "}
                    {fmtPrice(selectedSignal.entry_max)}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">RR dernier TP</p>
                  <p className="font-mono">
                    1:{fmtPrice(selectedSignal.risk_reward)}
                  </p>
                  <p className="text-xs text-muted-foreground">RR net pondéré estimé : {selectedSignal.weighted_net_rr == null ? "Non évalué (ancien signal)" : `1:${Number(selectedSignal.weighted_net_rr).toFixed(3)}`}</p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">Stop Loss</p>
                  <p className="font-mono text-red-500">
                    {fmtPrice(selectedSignal.stop_loss)}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">Take Profit</p>
                  <p className="font-mono text-emerald-500">
                    {fmtPrice(selectedSignal.take_profit)}
                  </p>
                </div>
                <div className="col-span-2">
                  <p className="text-xs text-muted-foreground">
                    AI / Risk Decision
                  </p>
                  <p className="text-xs mt-0.5">
                    {selectedSignal.risk_decision ?? "VALIDATED"}
                  </p>
                </div>
              </div>

              <div className="space-y-2.5">
                <h3 className="text-sm font-semibold">
                  Associated Trades ({linkedTrades.length})
                </h3>
                {linkedTrades.length === 0 ? (
                  <p className="text-xs text-muted-foreground rounded-lg border border-dashed p-4 text-center">
                    No executed or simulated trade linked to this signal yet.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {linkedTrades.map((t) => {
                      const pips = calculateTradePips(t);
                      return (
                        <div
                          key={t.id}
                          onClick={() => onSelectTrade?.(t)}
                          className="rounded-lg border p-3 text-xs space-y-1 cursor-pointer hover:bg-muted/40"
                        >
                          <div className="flex items-center justify-between font-medium">
                            <span>
                              {t.source} • {t.outcome}
                            </span>
                            <span
                              className={
                                pips >= 0 ? "text-emerald-500" : "text-red-500"
                              }
                            >
                              {pips >= 0 ? "+" : ""}
                              {pips.toFixed(1)} pips (
                              {toNum(t.realized_pnl) !== null
                                ? formatCurrency(toNum(t.realized_pnl)!)
                                : "—"}
                              )
                            </span>
                          </div>
                          <p className="text-muted-foreground">
                            Entry: {fmtPrice(t.entry_price)} • TP1:{" "}
                            {t.tp1_hit} • TP2: {t.tp2_hit} • SL: {t.sl_hit}
                          </p>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          )}
        </SheetContent>
      </Sheet>
    </div>
  );
}
