"use client";

import React, { useState } from "react";
import { ColumnDef } from "@tanstack/react-table";
import { DashboardTrade } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/data-table/data-table";
import { DataTableColumnHeader } from "@/components/data-table/data-table-column-header";
import { TradeDetailSheet } from "./trade-detail-sheet";
import { formatCurrency, formatR } from "@/lib/utils";
import { Eye, CheckCircle2, XCircle } from "lucide-react";

function outcomeVariant(outcome: string) {
  switch (outcome) {
    case "WIN":
      return "win";
    case "LOSS":
      return "loss";
    case "PARTIAL WIN":
      return "partial";
    case "BREAK EVEN":
      return "be";
    case "OPEN":
      return "open";
    default:
      return "secondary";
  }
}

function hitCell(value: string) {
  return value === "HIT" ? (
    <Badge variant="hit" className="text-[10px] px-1.5 py-0 gap-0.5">
      <CheckCircle2 className="h-3 w-3" /> HIT
    </Badge>
  ) : (
    <Badge variant="notHit" className="text-[10px] px-1.5 py-0 gap-0.5">
      <XCircle className="h-3 w-3" /> —
    </Badge>
  );
}

export const tradingHistoryColumns: ColumnDef<DashboardTrade, any>[] = [
  {
    accessorKey: "id",
    header: ({ column }) => (
      <DataTableColumnHeader column={column} title="ID (Trade / Signal)" />
    ),
    cell: ({ row }) => {
      const tradeId = String(row.original.id);
      const signalId = String(row.original.signal_id || "");
      return (
        <div className="flex flex-col gap-0.5">
          <span
            className="font-mono text-foreground text-[10px] truncate max-w-[90px] block"
            title={`Trade ID: ${tradeId}`}
          >
            {tradeId.slice(0, 8)}…
          </span>
          {signalId && (
            <span
              className="font-mono text-muted-foreground text-[9px] truncate max-w-[90px] block"
              title={`Signal Telegram ID: ${signalId}`}
            >
              Sig: {signalId.slice(0, 8)}…
            </span>
          )}
        </div>
      );
    },
    enableHiding: true,
  },
  {
    accessorKey: "direction",
    header: ({ column }) => (
      <DataTableColumnHeader column={column} title="Direction" />
    ),
    cell: ({ row }) => {
      const dir = row.getValue("direction") as string;
      return (
        <Badge
          variant={dir === "BUY" ? "buy" : "sell"}
          className="text-[10px] px-2 py-0"
        >
          {dir}
        </Badge>
      );
    },
    filterFn: "equals",
  },
  {
    accessorKey: "strategy",
    header: ({ column }) => (
      <DataTableColumnHeader column={column} title="Stratégie" />
    ),
    cell: ({ row }) => (
      <span className="text-xs font-medium text-foreground max-w-[120px] truncate block">
        {(row.getValue("strategy") as string)?.replace(/_/g, " ") || "—"}
      </span>
    ),
  },
  {
    accessorKey: "session",
    header: ({ column }) => (
      <DataTableColumnHeader column={column} title="Session" />
    ),
    cell: ({ row }) => {
      const session = row.getValue("session") as string;
      return session ? (
        <Badge variant="session" className="text-[10px] px-1.5 py-0">
          {session}
        </Badge>
      ) : (
        <span className="text-muted-foreground">—</span>
      );
    },
  },
  {
    accessorKey: "entry_price",
    header: ({ column }) => (
      <DataTableColumnHeader column={column} title="Entrée" />
    ),
    cell: ({ row }) => (
      <span className="font-mono text-xs text-foreground">
        {row.getValue("entry_price")
          ? Number(row.getValue("entry_price")).toFixed(2)
          : "—"}
      </span>
    ),
  },
  {
    accessorKey: "stop_loss",
    header: ({ column }) => (
      <DataTableColumnHeader column={column} title="SL" />
    ),
    cell: ({ row }) => (
      <span className="font-mono text-xs text-rose-400">
        {row.getValue("stop_loss")
          ? Number(row.getValue("stop_loss")).toFixed(2)
          : "—"}
      </span>
    ),
  },
  {
    accessorKey: "tp1_hit",
    header: "TP1",
    cell: ({ row }) => hitCell(row.getValue("tp1_hit") as string),
    enableSorting: false,
  },
  {
    accessorKey: "tp2_hit",
    header: "TP2",
    cell: ({ row }) => hitCell(row.getValue("tp2_hit") as string),
    enableSorting: false,
  },
  {
    accessorKey: "tp3_hit",
    header: "TP3",
    cell: ({ row }) => hitCell(row.getValue("tp3_hit") as string),
    enableSorting: false,
  },
  {
    accessorKey: "sl_hit",
    header: "SL",
    cell: ({ row }) => {
      const val = row.getValue("sl_hit") as string;
      return val === "HIT" ? (
        <Badge variant="loss" className="text-[10px] px-1.5 py-0 gap-0.5">
          <XCircle className="h-3 w-3" /> HIT
        </Badge>
      ) : (
        <Badge variant="notHit" className="text-[10px] px-1.5 py-0 gap-0.5">
          —
        </Badge>
      );
    },
    enableSorting: false,
  },
  {
    accessorKey: "outcome",
    header: ({ column }) => (
      <DataTableColumnHeader column={column} title="Résultat" />
    ),
    cell: ({ row }) => {
      const outcome = row.getValue("outcome") as string;
      return (
        <Badge variant={outcomeVariant(outcome) as any} className="text-[10px] px-2 py-0.5">
          {outcome}
        </Badge>
      );
    },
    filterFn: "equals",
  },
  {
    accessorKey: "realized_pnl",
    header: ({ column }) => (
      <DataTableColumnHeader column={column} title="P/L ($)" />
    ),
    cell: ({ row }) => {
      const val = row.getValue("realized_pnl") as number | null;
      if (val === null || val === undefined) return <span className="text-muted-foreground">—</span>;
      return (
        <span
          className={`font-mono text-xs font-semibold ${
            Number(val) >= 0 ? "text-emerald-400" : "text-rose-400"
          }`}
        >
          {formatCurrency(val)}
        </span>
      );
    },
  },
  {
    accessorKey: "realized_r",
    header: ({ column }) => (
      <DataTableColumnHeader column={column} title="R Réalisé" />
    ),
    cell: ({ row }) => {
      const val = row.getValue("realized_r") as number | null;
      if (val === null || val === undefined) return <span className="text-muted-foreground">—</span>;
      return (
        <span
          className={`font-mono text-xs font-bold ${
            Number(val) >= 0 ? "text-emerald-400" : "text-rose-400"
          }`}
        >
          {formatR(val)}
        </span>
      );
    },
  },
  {
    accessorKey: "opened_at",
    header: ({ column }) => (
      <DataTableColumnHeader column={column} title="Ouverture" />
    ),
    cell: ({ row }) => {
      const val = row.getValue("opened_at") as string | null;
      return val ? (
        <span className="text-[10px] text-muted-foreground font-mono">
          {new Date(val).toLocaleString("fr-FR", {
            day: "2-digit",
            month: "2-digit",
            hour: "2-digit",
            minute: "2-digit",
          })}
        </span>
      ) : (
        <span className="text-muted-foreground">—</span>
      );
    },
  },
  {
    id: "actions",
    header: "",
    cell: () => null, // placeholder, actual action handled in wrapper
    enableSorting: false,
    enableHiding: false,
  },
];

interface TradingHistoryTableProps {
  trades: DashboardTrade[];
  isLoading?: boolean;
  onRefresh?: () => void;
}

export function TradingHistoryTable({
  trades,
  isLoading = false,
  onRefresh,
}: TradingHistoryTableProps) {
  const [selectedTrade, setSelectedTrade] = useState<DashboardTrade | null>(null);
  const [sheetOpen, setSheetOpen] = useState(false);

  // Override the actions column to inject click handler
  const columnsWithActions: ColumnDef<DashboardTrade, any>[] =
    tradingHistoryColumns.map((col) => {
      if ("id" in col && col.id === "actions") {
        return {
          ...col,
          cell: ({ row }) => (
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7"
              onClick={() => {
                setSelectedTrade(row.original);
                setSheetOpen(true);
              }}
            >
              <Eye className="h-3.5 w-3.5 text-muted-foreground" />
              <span className="sr-only">Voir détails</span>
            </Button>
          ),
        } as ColumnDef<DashboardTrade, any>;
      }
      return col;
    });

  return (
    <>
      <DataTable
        columns={columnsWithActions}
        data={trades}
        searchPlaceholder="Rechercher par stratégie, session, ID..."
        exportFilename="xauusd_historique_trades"
        isLoading={isLoading}
        onRefresh={onRefresh}
      />
      <TradeDetailSheet
        trade={selectedTrade}
        isOpen={sheetOpen}
        onClose={() => {
          setSheetOpen(false);
          setSelectedTrade(null);
        }}
      />
    </>
  );
}
