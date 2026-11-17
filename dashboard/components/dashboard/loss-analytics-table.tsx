"use client";

import React, { useState } from "react";
import { ColumnDef } from "@tanstack/react-table";
import { DashboardLossReport } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/data-table/data-table";
import { DataTableColumnHeader } from "@/components/data-table/data-table-column-header";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import { formatR } from "@/lib/utils";
import { Microscope, AlertTriangle, FileSearch2 } from "lucide-react";

interface LossAnalyticsTableProps {
  reports: DashboardLossReport[];
  isLoading?: boolean;
  onRefresh?: () => void;
}

export function LossAnalyticsTable({
  reports,
  isLoading = false,
  onRefresh,
}: LossAnalyticsTableProps) {
  const [selectedReport, setSelectedReport] = useState<DashboardLossReport | null>(null);
  const [modalOpen, setModalOpen] = useState(false);

  const columns: ColumnDef<DashboardLossReport, any>[] = [
    {
      accessorKey: "trade_id",
      header: ({ column }) => (
        <DataTableColumnHeader column={column} title="Trade ID" />
      ),
      cell: ({ row }) => (
        <span className="font-mono text-muted-foreground text-[10px]">
          {String(row.getValue("trade_id")).slice(0, 8)}…
        </span>
      ),
    },
    {
      accessorKey: "strategy_name",
      header: ({ column }) => (
        <DataTableColumnHeader column={column} title="Stratégie" />
      ),
      cell: ({ row }) => (
        <span className="text-xs font-medium text-foreground">
          {(row.getValue("strategy_name") as string).replace(/_/g, " ")}
        </span>
      ),
    },
    {
      accessorKey: "session_name",
      header: ({ column }) => (
        <DataTableColumnHeader column={column} title="Session" />
      ),
      cell: ({ row }) => (
        <Badge variant="session" className="text-[10px] px-1.5 py-0">
          {row.getValue("session_name") as string}
        </Badge>
      ),
    },
    {
      accessorKey: "direction",
      header: "Dir.",
      cell: ({ row }) => {
        const dir = row.getValue("direction") as string;
        return (
          <Badge
            variant={dir === "BUY" ? "buy" : "sell"}
            className="text-[10px] px-1.5 py-0"
          >
            {dir}
          </Badge>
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
          {Number(row.getValue("entry_price")).toFixed(2)}
        </span>
      ),
    },
    {
      accessorKey: "stop_loss",
      header: "SL",
      cell: ({ row }) => (
        <span className="font-mono text-xs text-rose-400">
          {Number(row.getValue("stop_loss")).toFixed(2)}
        </span>
      ),
    },
    {
      accessorKey: "realized_r",
      header: ({ column }) => (
        <DataTableColumnHeader column={column} title="R Réalisé" />
      ),
      cell: ({ row }) => (
        <span className="font-mono text-xs font-bold text-rose-400">
          {formatR(row.getValue("realized_r"))}
        </span>
      ),
    },
    {
      accessorKey: "mfe",
      header: ({ column }) => (
        <DataTableColumnHeader column={column} title="MFE" />
      ),
      cell: ({ row }) => (
        <span className="font-mono text-xs text-emerald-400">
          +{Number(row.getValue("mfe")).toFixed(1)} pts
        </span>
      ),
    },
    {
      accessorKey: "mae",
      header: ({ column }) => (
        <DataTableColumnHeader column={column} title="MAE" />
      ),
      cell: ({ row }) => (
        <span className="font-mono text-xs text-rose-400">
          -{Math.abs(Number(row.getValue("mae"))).toFixed(1)} pts
        </span>
      ),
    },
    {
      accessorKey: "sl_to_atr_ratio",
      header: ({ column }) => (
        <DataTableColumnHeader column={column} title="SL/ATR" />
      ),
      cell: ({ row }) => (
        <span className="font-mono text-xs text-muted-foreground">
          {Number(row.getValue("sl_to_atr_ratio")).toFixed(2)}x
        </span>
      ),
    },
    {
      accessorKey: "primary_failure_factor",
      header: ({ column }) => (
        <DataTableColumnHeader column={column} title="Facteur d'Échec" />
      ),
      cell: ({ row }) => (
        <Badge variant="destructive" className="text-[10px] px-2 py-0.5 font-medium gap-1">
          <AlertTriangle className="h-3 w-3" />
          {(row.getValue("primary_failure_factor") as string).replace(/_/g, " ")}
        </Badge>
      ),
    },
    {
      id: "actions",
      header: "",
      cell: ({ row }) => (
        <Button
          variant="ghost"
          size="icon"
          className="h-7 w-7"
          onClick={() => {
            setSelectedReport(row.original);
            setModalOpen(true);
          }}
        >
          <FileSearch2 className="h-3.5 w-3.5 text-muted-foreground" />
          <span className="sr-only">Autopsie</span>
        </Button>
      ),
      enableSorting: false,
      enableHiding: false,
    },
  ];

  return (
    <>
      <DataTable
        columns={columns}
        data={reports}
        searchPlaceholder="Rechercher par stratégie, session..."
        searchColumn="strategy_name"
        exportFilename="xauusd_loss_forensic"
        isLoading={isLoading}
        onRefresh={onRefresh}
      />

      {/* Forensic Autopsy Modal */}
      <Dialog open={modalOpen} onOpenChange={(open) => !open && setModalOpen(false)}>
        <DialogContent className="max-w-xl max-h-[85vh] overflow-y-auto">
          {selectedReport && (
            <>
              <DialogHeader>
                <div className="flex items-center gap-2 mb-1">
                  <Microscope className="h-5 w-5 text-rose-400" />
                  <DialogTitle className="text-base">
                    Autopsie Forensique — Trade Perdant
                  </DialogTitle>
                </div>
                <DialogDescription className="font-mono text-xs">
                  ID: {selectedReport.trade_id}
                </DialogDescription>
              </DialogHeader>

              <div className="space-y-3 text-xs">
                {/* Trade Context */}
                <div className="grid grid-cols-2 gap-2 rounded-lg border border-border/70 bg-secondary/20 p-3">
                  <div>
                    <span className="text-muted-foreground">Symbole:</span>
                    <p className="font-semibold text-foreground">{selectedReport.symbol}</p>
                  </div>
                  <div>
                    <span className="text-muted-foreground">Direction:</span>
                    <Badge
                      variant={selectedReport.direction === "BUY" ? "buy" : "sell"}
                      className="ml-1 text-[10px]"
                    >
                      {selectedReport.direction}
                    </Badge>
                  </div>
                  <div>
                    <span className="text-muted-foreground">Stratégie:</span>
                    <p className="font-semibold text-foreground">
                      {selectedReport.strategy_name.replace(/_/g, " ")}
                    </p>
                  </div>
                  <div>
                    <span className="text-muted-foreground">Session:</span>
                    <Badge variant="session" className="ml-1 text-[10px]">
                      {selectedReport.session_name}
                    </Badge>
                  </div>
                  <div>
                    <span className="text-muted-foreground">Ouverture:</span>
                    <p className="text-foreground font-mono">
                      {new Date(selectedReport.opened_at).toLocaleString("fr-FR")}
                    </p>
                  </div>
                  <div>
                    <span className="text-muted-foreground">Clôture:</span>
                    <p className="text-foreground font-mono">
                      {new Date(selectedReport.closed_at).toLocaleString("fr-FR")}
                    </p>
                  </div>
                </div>

                {/* Price & Risk Metrics */}
                <div className="grid grid-cols-3 gap-2 rounded-lg border border-border/70 bg-secondary/20 p-3">
                  <div>
                    <span className="text-muted-foreground">Entrée:</span>
                    <p className="font-mono font-bold text-foreground">
                      {Number(selectedReport.entry_price).toFixed(2)}
                    </p>
                  </div>
                  <div>
                    <span className="text-muted-foreground">Stop Loss:</span>
                    <p className="font-mono font-bold text-rose-400">
                      {Number(selectedReport.stop_loss).toFixed(2)}
                    </p>
                  </div>
                  <div>
                    <span className="text-muted-foreground">R Réalisé:</span>
                    <p className="font-mono font-bold text-rose-400">
                      {formatR(selectedReport.realized_r)}
                    </p>
                  </div>
                  <div>
                    <span className="text-muted-foreground">MFE (Max Favorable):</span>
                    <p className="font-mono font-semibold text-emerald-400">
                      +{Number(selectedReport.mfe).toFixed(1)} pts
                    </p>
                  </div>
                  <div>
                    <span className="text-muted-foreground">MAE (Max Adverse):</span>
                    <p className="font-mono font-semibold text-rose-400">
                      -{Math.abs(Number(selectedReport.mae)).toFixed(1)} pts
                    </p>
                  </div>
                  <div>
                    <span className="text-muted-foreground">SL Distance:</span>
                    <p className="font-mono text-foreground">
                      {Number(selectedReport.sl_distance_points).toFixed(1)} pts
                    </p>
                  </div>
                  <div>
                    <span className="text-muted-foreground">ATR à l'entrée:</span>
                    <p className="font-mono text-foreground">
                      {Number(selectedReport.atr_at_entry).toFixed(1)}
                    </p>
                  </div>
                  <div>
                    <span className="text-muted-foreground">Ratio SL/ATR:</span>
                    <p className="font-mono text-amber-400 font-semibold">
                      {Number(selectedReport.sl_to_atr_ratio).toFixed(2)}x
                    </p>
                  </div>
                </div>

                {/* Failure Analysis */}
                <div className="rounded-lg border border-rose-500/30 bg-rose-500/5 p-3 space-y-2">
                  <h4 className="font-semibold text-rose-400 uppercase tracking-wider text-xs flex items-center gap-1.5">
                    <AlertTriangle className="h-3.5 w-3.5" /> Diagnostic d'Échec
                  </h4>
                  <div>
                    <span className="text-muted-foreground">Facteur principal:</span>
                    <Badge variant="destructive" className="ml-2 text-[10px] px-2">
                      {selectedReport.primary_failure_factor.replace(/_/g, " ")}
                    </Badge>
                  </div>
                  {selectedReport.contributing_factors.length > 0 && (
                    <div>
                      <span className="text-muted-foreground">Facteurs contributifs:</span>
                      <div className="flex flex-wrap gap-1 mt-1">
                        {selectedReport.contributing_factors.map((f, i) => (
                          <Badge
                            key={i}
                            variant="outline"
                            className="text-[10px] text-amber-400 border-amber-500/30"
                          >
                            {f.replace(/_/g, " ")}
                          </Badge>
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                {/* Evidence Object */}
                {selectedReport.evidence &&
                  Object.keys(selectedReport.evidence).length > 0 && (
                    <div className="rounded-lg border border-border/70 bg-secondary/20 p-3 space-y-1">
                      <h4 className="font-semibold text-muted-foreground uppercase tracking-wider text-xs">
                        Preuves Techniques
                      </h4>
                      <pre className="text-[10px] font-mono text-foreground whitespace-pre-wrap break-words bg-background/50 rounded p-2 max-h-[160px] overflow-y-auto">
                        {JSON.stringify(selectedReport.evidence, null, 2)}
                      </pre>
                    </div>
                  )}
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
