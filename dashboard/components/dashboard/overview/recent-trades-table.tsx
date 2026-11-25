"use client";

import * as React from "react";
import {
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Search,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { DashboardTrade } from "@/lib/types";
import {
  calculateTradePips,
  fmtPrice,
  formatCurrency,
  formatTradeDuration,
  inferExitPrice,
  toNum,
} from "@/lib/trading-utils";

type SortKey = "date" | "pips" | "pnl" | "direction";

interface RecentTradesTableProps {
  trades: DashboardTrade[];
  onSelectTrade?: (trade: DashboardTrade) => void;
  title?: string;
}

export function RecentTradesTable({
  trades,
  onSelectTrade,
  title = "Recent XAUUSD Trades",
}: RecentTradesTableProps) {
  const [search, setSearch] = React.useState("");
  const [directionFilter, setDirectionFilter] = React.useState<string>("ALL");
  const [statusFilter, setStatusFilter] = React.useState<string>("ALL");
  const [dateFilter, setDateFilter] = React.useState<string>("ALL");
  const [sortKey, setSortKey] = React.useState<SortKey>("date");
  const [sortAsc, setSortAsc] = React.useState(false);
  const [page, setPage] = React.useState(1);
  const [pageSize, setPageSize] = React.useState(10);

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortAsc((prev) => !prev);
    } else {
      setSortKey(key);
      setSortAsc(false);
    }
  };

  const filtered = React.useMemo(() => {
    const now = Date.now();
    const cutoffMap: Record<string, number> = {
      "24H": now - 24 * 60 * 60 * 1000,
      "7D": now - 7 * 24 * 60 * 60 * 1000,
      "30D": now - 30 * 24 * 60 * 60 * 1000,
    };
    const cutoff = cutoffMap[dateFilter] ?? 0;
    const q = search.trim().toLowerCase();

    return trades
      .filter((t) => {
        if (directionFilter !== "ALL" && t.direction !== directionFilter) {
          return false;
        }
        if (statusFilter !== "ALL") {
          if (statusFilter === "OPEN" && t.status !== "OPEN") return false;
          if (statusFilter === "CLOSED" && t.status !== "CLOSED") return false;
          if (
            statusFilter === "WIN" &&
            t.outcome !== "WIN" &&
            t.outcome !== "PARTIAL WIN"
          ) {
            return false;
          }
          if (statusFilter === "LOSS" && t.outcome !== "LOSS") return false;
        }
        if (cutoff > 0) {
          const ts = new Date(t.closed_at ?? t.opened_at ?? 0).getTime();
          if (ts < cutoff) return false;
        }
        if (q) {
          const hay = `${t.signal_id} ${t.strategy ?? ""} ${t.session ?? ""} ${t.outcome} ${t.direction}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      })
      .sort((a, b) => {
        let cmp = 0;
        if (sortKey === "date") {
          const da = new Date(a.closed_at ?? a.opened_at ?? 0).getTime();
          const db = new Date(b.closed_at ?? b.opened_at ?? 0).getTime();
          cmp = da - db;
        } else if (sortKey === "pips") {
          cmp = calculateTradePips(a) - calculateTradePips(b);
        } else if (sortKey === "pnl") {
          cmp = (a.realized_pnl ?? 0) - (b.realized_pnl ?? 0);
        } else if (sortKey === "direction") {
          cmp = a.direction.localeCompare(b.direction);
        }
        return sortAsc ? cmp : -cmp;
      });
  }, [trades, search, directionFilter, statusFilter, dateFilter, sortKey, sortAsc]);

  React.useEffect(() => {
    setPage(1);
  }, [search, directionFilter, statusFilter, dateFilter, pageSize]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const paged = filtered.slice((page - 1) * pageSize, page * pageSize);

  return (
    <div className="rounded-xl border bg-card">
      <div className="p-5 border-b flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold">{title}</h2>
          <p className="text-xs text-muted-foreground">
            {filtered.length} matching{" "}
            {filtered.length === 1 ? "trade" : "trades"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-full sm:w-56">
            <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 size-3.5 text-muted-foreground" />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search signal ID, strategy..."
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
            <SelectTrigger className="h-8 w-[120px] text-xs">
              <SelectValue placeholder="Status" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All Status</SelectItem>
              <SelectItem value="OPEN">OPEN</SelectItem>
              <SelectItem value="CLOSED">CLOSED</SelectItem>
              <SelectItem value="WIN">WIN</SelectItem>
              <SelectItem value="LOSS">LOSS</SelectItem>
            </SelectContent>
          </Select>

          <Select value={dateFilter} onValueChange={setDateFilter}>
            <SelectTrigger className="h-8 w-[105px] text-xs">
              <SelectValue placeholder="Date" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="ALL">All Dates</SelectItem>
              <SelectItem value="24H">Last 24H</SelectItem>
              <SelectItem value="7D">Last 7D</SelectItem>
              <SelectItem value="30D">Last 30D</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      <div
        tabIndex={0}
        role="region"
        aria-label={title}
        className="w-full overflow-x-auto"
      >
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Signal ID</TableHead>
              <TableHead>
                <button
                  type="button"
                  onClick={() => toggleSort("direction")}
                  className="inline-flex items-center gap-1 hover:text-foreground"
                >
                  Direction <ArrowUpDown className="size-3" />
                </button>
              </TableHead>
              <TableHead>Entry</TableHead>
              <TableHead>Exit</TableHead>
              <TableHead>Stop Loss</TableHead>
              <TableHead>Take Profit</TableHead>
              <TableHead>
                <button
                  type="button"
                  onClick={() => toggleSort("pips")}
                  className="inline-flex items-center gap-1 hover:text-foreground"
                >
                  Net Pips <ArrowUpDown className="size-3" />
                </button>
              </TableHead>
              <TableHead>
                <button
                  type="button"
                  onClick={() => toggleSort("pnl")}
                  className="inline-flex items-center gap-1 hover:text-foreground"
                >
                  Financial P/L <ArrowUpDown className="size-3" />
                </button>
              </TableHead>
              <TableHead>Duration</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>
                <button
                  type="button"
                  onClick={() => toggleSort("date")}
                  className="inline-flex items-center gap-1 hover:text-foreground"
                >
                  Date <ArrowUpDown className="size-3" />
                </button>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {paged.length === 0 ? (
              <TableRow>
                <TableCell
                  colSpan={11}
                  className="h-28 text-center text-muted-foreground"
                >
                  No trades match the current filters.
                </TableCell>
              </TableRow>
            ) : (
              paged.map((t) => {
                const exitPrice = inferExitPrice(t);
                const pips = calculateTradePips(t);
                const pnl = toNum(t.realized_pnl) ?? 0;
                const tpDisplay =
                  t.take_profit_2 ?? t.take_profit_1 ?? t.take_profit_3;
                const dateStr = t.closed_at ?? t.opened_at;

                return (
                  <TableRow
                    key={t.id}
                    onClick={() => onSelectTrade?.(t)}
                    className={onSelectTrade ? "cursor-pointer" : undefined}
                  >
                    <TableCell className="font-mono text-xs whitespace-nowrap">
                      {t.signal_id.slice(0, 8)}
                    </TableCell>
                    <TableCell>
                      <Badge
                        variant="outline"
                        className={
                          t.direction === "BUY"
                            ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                            : "border-red-500/40 bg-red-500/10 text-red-600 dark:text-red-400"
                        }
                      >
                        {t.direction}
                      </Badge>
                    </TableCell>
                    <TableCell className="font-mono text-xs whitespace-nowrap">
                      {fmtPrice(t.entry_price)}
                    </TableCell>
                    <TableCell className="font-mono text-xs whitespace-nowrap">
                      {fmtPrice(exitPrice)}
                    </TableCell>
                    <TableCell className="font-mono text-xs whitespace-nowrap text-red-500">
                      {fmtPrice(t.stop_loss)}
                    </TableCell>
                    <TableCell className="font-mono text-xs whitespace-nowrap text-emerald-500">
                      {fmtPrice(tpDisplay)}
                    </TableCell>
                    <TableCell
                      className={`font-mono text-xs font-semibold whitespace-nowrap ${
                        pips > 0
                          ? "text-emerald-500"
                          : pips < 0
                          ? "text-red-500"
                          : "text-muted-foreground"
                      }`}
                    >
                      {pips > 0 ? "+" : ""}
                      {pips.toFixed(1)}
                    </TableCell>
                    <TableCell
                      className={`font-mono text-xs font-semibold whitespace-nowrap ${
                        pnl > 0
                          ? "text-emerald-500"
                          : pnl < 0
                          ? "text-red-500"
                          : "text-muted-foreground"
                      }`}
                    >
                      {t.realized_pnl != null ? formatCurrency(pnl) : "—"}
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                      {formatTradeDuration(t.opened_at, t.closed_at)}
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      <Badge
                        variant="outline"
                        className={
                          t.status === "OPEN"
                            ? "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400"
                            : t.outcome === "WIN" || t.outcome === "PARTIAL WIN"
                            ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                            : t.outcome === "LOSS"
                            ? "border-red-500/40 bg-red-500/10 text-red-600 dark:text-red-400"
                            : "border-border text-muted-foreground"
                        }
                      >
                        {t.status === "OPEN" ? "OPEN" : t.outcome}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                      {dateStr
                        ? new Date(dateStr).toLocaleString("en-GB", {
                            month: "short",
                            day: "2-digit",
                            hour: "2-digit",
                            minute: "2-digit",
                          })
                        : "—"}
                    </TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </div>

      {/* Pagination */}
      <div className="p-4 border-t flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-muted-foreground">
        <div className="flex items-center gap-2">
          <span>Rows per page</span>
          <Select
            value={String(pageSize)}
            onValueChange={(v) => setPageSize(Number(v))}
          >
            <SelectTrigger className="h-7 w-[70px] text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {[8, 10, 20, 50].map((n) => (
                <SelectItem key={n} value={String(n)}>
                  {n}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <span>
            Page {page} of {totalPages}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2"
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
          >
            <ChevronLeft className="size-3.5" />
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
          >
            <ChevronRight className="size-3.5" />
          </Button>
        </div>
      </div>
    </div>
  );
}
