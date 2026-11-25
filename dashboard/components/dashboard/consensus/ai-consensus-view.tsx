"use client";

import * as React from "react";
import { BrainCircuit, CheckCircle2, XCircle, Gauge } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { SignalQualityPanel } from "@/components/dashboard/signal-quality-panel";
import {
  DashboardSignal,
  DashboardSignalQualityReport,
} from "@/lib/types";

interface AiConsensusViewProps {
  signals: DashboardSignal[];
  signalQuality: DashboardSignalQualityReport;
}

export function AiConsensusView({
  signals,
  signalQuality,
}: AiConsensusViewProps) {
  const stats = React.useMemo(() => {
    const analyzed = signals.length;
    const rejected = signals.filter((s) => s.status === "REJECTED");
    const approved = signals.filter((s) => s.status !== "REJECTED");
    const withConf = signals.filter(
      (s) => s.confidence != null && Number.isFinite(s.confidence)
    );
    const avgConfidence =
      withConf.length > 0
        ? withConf.reduce((acc, s) => acc + Number(s.confidence ?? 0), 0) /
          withConf.length
        : null;

    return {
      analyzed,
      approved: approved.length,
      rejected: rejected.length,
      avgConfidence,
    };
  }, [signals]);

  const rejectionEntries = Object.entries(
    signalQuality.rejections_by_reason ?? {}
  ).sort((a, b) => b[1] - a[1]);

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card>
          <CardHeader className="pb-2 flex flex-row items-center justify-between">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Signals Analyzed
            </CardTitle>
            <BrainCircuit className="size-4 text-muted-foreground" />
          </CardHeader>
          <CardContent>
            <p className="text-2xl font-bold">{stats.analyzed}</p>
            <p className="text-xs text-muted-foreground mt-1">
              Total evaluated in window
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2 flex flex-row items-center justify-between">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Approved Signals
            </CardTitle>
            <CheckCircle2 className="size-4 text-emerald-500" />
          </CardHeader>
          <CardContent>
            <p className="text-2xl font-bold text-emerald-500">
              {stats.approved}
            </p>
            <p className="text-xs text-muted-foreground mt-1">
              {stats.analyzed > 0
                ? `${((stats.approved / stats.analyzed) * 100).toFixed(1)}% approval rate`
                : "No signals yet"}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2 flex flex-row items-center justify-between">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Rejected Signals
            </CardTitle>
            <XCircle className="size-4 text-red-500" />
          </CardHeader>
          <CardContent>
            <p className="text-2xl font-bold text-red-500">{stats.rejected}</p>
            <p className="text-xs text-muted-foreground mt-1">
              Filtered by AI / Risk / Blackout
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2 flex flex-row items-center justify-between">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Avg Confidence Score
            </CardTitle>
            <Gauge className="size-4 text-blue-500" />
          </CardHeader>
          <CardContent>
            <p className="text-2xl font-bold">
              {stats.avgConfidence != null
                ? `${stats.avgConfidence.toFixed(1)}%`
                : "N/A"}
            </p>
            <p className="text-xs text-muted-foreground mt-1">
              Correlation r = {Number(signalQuality.correlation_coefficient ?? 0).toFixed(2)}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Rejection Reasons Breakdown */}
      {rejectionEntries.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Rejection Reasons</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {rejectionEntries.map(([reason, count]) => (
              <div
                key={reason}
                className="flex items-center gap-2 rounded-lg border bg-muted/30 px-3 py-1.5 text-xs"
              >
                <span className="font-medium">{reason}</span>
                <Badge variant="secondary">{count}</Badge>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Signal Validation Process Table */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Signal Consensus &amp; Validation Log
          </CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Signal ID</TableHead>
                <TableHead>Direction</TableHead>
                <TableHead>Timeframe</TableHead>
                <TableHead>Confidence</TableHead>
                <TableHead>Validation Decision</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Timestamp</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {signals.slice(0, 20).map((sig) => (
                <TableRow key={sig.id}>
                  <TableCell className="font-mono text-xs">
                    {sig.id.slice(0, 8)}
                  </TableCell>
                  <TableCell>
                    <Badge
                      variant="outline"
                      className={
                        sig.direction === "BUY"
                          ? "border-emerald-500/40 text-emerald-500"
                          : "border-red-500/40 text-red-500"
                      }
                    >
                      {sig.direction}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-xs">{sig.timeframe}</TableCell>
                  <TableCell className="font-mono text-xs">
                    {sig.confidence != null
                      ? `${Number(sig.confidence).toFixed(0)}%`
                      : "—"}
                  </TableCell>
                  <TableCell className="text-xs text-muted-foreground max-w-[260px] truncate">
                    {sig.risk_decision ?? "VALIDATED"}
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
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {/* Score Calibration Panel */}
      <SignalQualityPanel report={signalQuality} />
    </div>
  );
}
