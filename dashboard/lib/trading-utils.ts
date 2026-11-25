import { DashboardTrade } from "@/lib/types";

export function toNum(v: unknown): number | null {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

export function fmtPrice(v: unknown, decimals = 2): string {
  const n = toNum(v);
  return n !== null ? n.toFixed(decimals) : "—";
}

export function inferExitPrice(trade: DashboardTrade): number | null {
  if (trade.status === "OPEN") return null;
  if (trade.tp3_hit === "HIT" && toNum(trade.take_profit_3) !== null) {
    return toNum(trade.take_profit_3);
  }
  if (trade.tp2_hit === "HIT" && toNum(trade.take_profit_2) !== null) {
    return toNum(trade.take_profit_2);
  }
  if (trade.tp1_hit === "HIT" && toNum(trade.take_profit_1) !== null) {
    return toNum(trade.take_profit_1);
  }
  if (trade.sl_hit === "HIT" && toNum(trade.stop_loss) !== null) {
    return toNum(trade.stop_loss);
  }
  if (trade.outcome === "BREAK EVEN" && toNum(trade.entry_price) !== null) {
    return toNum(trade.entry_price);
  }
  return null;
}

export function calculateTradePips(trade: DashboardTrade): number {
  const realizedR = toNum(trade.realized_r);
  const entry = toNum(trade.entry_price);
  const sl = toNum(trade.stop_loss);
  if (realizedR !== null && entry !== null && sl !== null) {
    const riskPips = Math.abs(entry - sl) * 10;
    return Number((realizedR * riskPips).toFixed(1));
  }
  const exit = inferExitPrice(trade);
  if (entry !== null && exit !== null) {
    const diff = trade.direction === "BUY" ? exit - entry : entry - exit;
    return Number((diff * 10).toFixed(1));
  }
  return 0;
}

export function formatTradeDuration(
  openedAt?: string | null,
  closedAt?: string | null
): string {
  if (!openedAt) return "—";
  const start = new Date(openedAt).getTime();
  const end = closedAt ? new Date(closedAt).getTime() : Date.now();
  if (Number.isNaN(start) || Number.isNaN(end) || end < start) return "—";
  const mins = Math.floor((end - start) / 60000);
  if (mins < 60) return `${mins}m`;
  const hours = Math.floor(mins / 60);
  const remMins = mins % 60;
  if (hours < 24) return remMins > 0 ? `${hours}h ${remMins}m` : `${hours}h`;
  const days = Math.floor(hours / 24);
  const remHours = hours % 24;
  return remHours > 0 ? `${days}d ${remHours}h` : `${days}d`;
}

export function formatDurationMinutes(mins: number): string {
  if (!Number.isFinite(mins) || mins <= 0) return "—";
  const rounded = Math.round(mins);
  if (rounded < 60) return `${rounded}m`;
  const h = Math.floor(rounded / 60);
  const m = rounded % 60;
  return m > 0 ? `${h}h ${m}m` : `${h}h`;
}

export function formatPips(pips: number): string {
  const sign = pips > 0 ? "+" : "";
  return `${sign}${pips.toFixed(1)} PIPS`;
}

export function formatCurrency(amount: number): string {
  const sign = amount > 0 ? "+" : amount < 0 ? "-" : "";
  return `${sign}$${Math.abs(amount).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export interface ComputedAnalytics {
  totalTrades: number;
  winningTrades: number;
  losingTrades: number;
  breakEvenTrades: number;
  winRate: number;
  netPips: number;
  grossProfitPips: number;
  grossLossPips: number;
  financialPnl: number;
  profitFactor: number;
  averageWinPips: number;
  averageLossPips: number;
  averageRR: number;
  maxDrawdownPips: number;
  averageDurationMin: number;
  bestTradePips: number;
  worstTradePips: number;
}

export function computeTradeAnalytics(trades: DashboardTrade[]): ComputedAnalytics {
  const closed = trades.filter((t) => t.status === "CLOSED");
  let wins = 0;
  let losses = 0;
  let be = 0;
  let grossProfitPips = 0;
  let grossLossPips = 0;
  let financialPnl = 0;
  let totalR = 0;
  let rCount = 0;
  let durationSum = 0;
  let durationCount = 0;
  let best = 0;
  let worst = 0;

  const chronological = [...closed].sort((a, b) => {
    const da = new Date(a.closed_at ?? a.opened_at ?? 0).getTime();
    const db = new Date(b.closed_at ?? b.opened_at ?? 0).getTime();
    return da - db;
  });

  let equityPips = 0;
  let peakPips = 0;
  let maxDrawdownPips = 0;

  for (const t of chronological) {
    const pips = calculateTradePips(t);
    const pnl = toNum(t.realized_pnl) ?? 0;
    financialPnl += pnl;

    if (t.outcome === "WIN" || t.outcome === "PARTIAL WIN" || pips > 0) {
      wins += 1;
      grossProfitPips += Math.max(0, pips);
    } else if (t.outcome === "LOSS" || pips < 0) {
      losses += 1;
      grossLossPips += Math.abs(Math.min(0, pips));
    } else {
      be += 1;
    }

    if (pips > best) best = pips;
    if (pips < worst) worst = pips;

    equityPips += pips;
    if (equityPips > peakPips) peakPips = equityPips;
    const dd = peakPips - equityPips;
    if (dd > maxDrawdownPips) maxDrawdownPips = dd;

    const rVal = toNum(t.realized_r);
    if (rVal !== null) {
      totalR += rVal;
      rCount += 1;
    }

    if (t.opened_at && t.closed_at) {
      const diffMin =
        (new Date(t.closed_at).getTime() - new Date(t.opened_at).getTime()) /
        60000;
      if (diffMin >= 0) {
        durationSum += diffMin;
        durationCount += 1;
      }
    }
  }

  const total = closed.length;
  const winRate = total > 0 ? (wins / total) * 100 : 0;
  const netPips = grossProfitPips - grossLossPips;
  const profitFactor =
    grossLossPips > 0
      ? grossProfitPips / grossLossPips
      : grossProfitPips > 0
      ? 99.9
      : 0;

  return {
    totalTrades: total,
    winningTrades: wins,
    losingTrades: losses,
    breakEvenTrades: be,
    winRate,
    netPips,
    grossProfitPips,
    grossLossPips,
    financialPnl,
    profitFactor,
    averageWinPips: wins > 0 ? grossProfitPips / wins : 0,
    averageLossPips: losses > 0 ? -(grossLossPips / losses) : 0,
    averageRR: rCount > 0 ? totalR / rCount : 0,
    maxDrawdownPips,
    averageDurationMin: durationCount > 0 ? durationSum / durationCount : 0,
    bestTradePips: best,
    worstTradePips: worst,
  };
}
