import Link from "next/link";

type Signal = {
  id: string;
  symbol: string;
  timeframe: string;
  direction: string;
  status: string;
  entry_min: string;
  entry_max: string;
  stop_loss: string;
  take_profit: string;
  risk_reward: string;
  confidence: string | null;
  risk_decision: string | null;
  generated_at: string;
  expires_at: string;
};

type SignalsResponse = {
  items: Signal[];
  total: number;
  limit: number;
  offset: number;
};

export const dynamic = "force-dynamic";

const PAGE_SIZE = 6;

async function getSignals(
  page: number,
  statusFilter?: string,
  deduplicate: boolean = true,
): Promise<SignalsResponse> {
  const backendUrl =
    process.env.BACKEND_API_URL ?? "http://127.0.0.1:8000";
  const dashboardToken = process.env.DASHBOARD_READ_TOKEN;

  if (!dashboardToken) {
    throw new Error(
      "DASHBOARD_READ_TOKEN is not configured for the dashboard server.",
    );
  }

  const offset = (page - 1) * PAGE_SIZE;
  const params = new URLSearchParams({
    limit: String(PAGE_SIZE),
    offset: String(offset),
    deduplicate: String(deduplicate),
  });

  if (statusFilter && statusFilter !== "ALL") {
    params.set("status", statusFilter);
  }

  const response = await fetch(
    `${backendUrl}/api/dashboard/signals?${params.toString()}`,
    {
      headers: {
        Authorization: `Bearer ${dashboardToken}`,
      },
      cache: "no-store",
    },
  );

  if (!response.ok) {
    throw new Error(
      `Dashboard API returned HTTP ${response.status}. Check the backend and dashboard token.`,
    );
  }

  return (await response.json()) as SignalsResponse;
}

function formatDate(isoString: string): string {
  try {
    const d = new Date(isoString);
    return d.toLocaleString("fr-FR", {
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "UTC",
    }) + " UTC";
  } catch {
    return isoString;
  }
}

export default async function DashboardPage(props: {
  searchParams: Promise<{ page?: string; status?: string; dedup?: string }>;
}) {
  const searchParams = await props.searchParams;
  const page = Math.max(1, parseInt(searchParams.page ?? "1", 10) || 1);
  const statusFilter = searchParams.status ?? "ALL";
  const dedup = searchParams.dedup !== "false";

  const data = await getSignals(page, statusFilter, dedup);
  const totalPages = Math.max(1, Math.ceil(data.total / PAGE_SIZE));

  const buildUrl = (newPage: number, newStatus: string = statusFilter) => {
    const p = new URLSearchParams();
    if (newPage > 1) p.set("page", String(newPage));
    if (newStatus !== "ALL") p.set("status", newStatus);
    if (!dedup) p.set("dedup", "false");
    const query = p.toString();
    return query ? `/?${query}` : "/";
  };

  return (
    <main>
      <header className="dashboard-header">
        <div>
          <p className="eyebrow">Tableau de bord opérationnel</p>
          <h1>Signaux de Trading</h1>
          <p className="muted">
            Mode signaux uniquement. Multi-stratégies (EMA Pullback, Breakout, Liquidity Sweep).
          </p>
        </div>
        <div className="stats-pill">
          <strong>{data.total}</strong> signaux {dedup ? "filtrés" : "bruts"}
        </div>
      </header>

      {/* Filter Tabs */}
      <nav className="filter-bar">
        <div className="filter-tabs">
          <Link
            href={buildUrl(1, "ALL")}
            className={`tab ${statusFilter === "ALL" ? "active" : ""}`}
          >
            Tous les signaux
          </Link>
          <Link
            href={buildUrl(1, "VALIDATED")}
            className={`tab ${statusFilter === "VALIDATED" ? "active" : ""}`}
          >
            ✅ Validés (Telegram)
          </Link>
          <Link
            href={buildUrl(1, "REJECTED")}
            className={`tab ${statusFilter === "REJECTED" ? "active" : ""}`}
          >
            ⚠️ Rejetés Risk Engine
          </Link>
        </div>

        <div className="dedup-toggle">
          <Link
            href={`/?${new URLSearchParams({
              page: "1",
              status: statusFilter,
              dedup: dedup ? "false" : "true",
            }).toString()}`}
            className="toggle-link"
          >
            {dedup ? "🛡️ Anti-doublons actif" : "📋 Tous les cycles (brut)"}
          </Link>
        </div>
      </nav>

      {/* Signal Grid */}
      <section className="grid">
        {data.items.length === 0 ? (
          <div className="state card">
            <p>Aucun signal ne correspond à ces critères.</p>
          </div>
        ) : (
          data.items.map((signal) => {
            const isBuy = signal.direction === "BUY";
            const isValidated = signal.status === "VALIDATED";
            return (
              <article className="card" key={signal.id}>
                <div className="card-header">
                  <div className="symbol-block">
                    <strong>{signal.symbol}</strong>
                    <span className="timeframe-tag">{signal.timeframe}</span>
                  </div>
                  <span className={`direction-badge ${isBuy ? "buy" : "sell"}`}>
                    {isBuy ? "▲ BUY" : "▼ SELL"}
                  </span>
                </div>

                <div className="card-sub">
                  <span className={`status-pill ${isValidated ? "status-valid" : "status-rejected"}`}>
                    {isValidated ? "VALIDÉ" : signal.status}
                  </span>
                  <span className="timestamp">{formatDate(signal.generated_at)}</span>
                </div>

                <dl>
                  <div>
                    <dt>Zone d'Entrée</dt>
                    <dd className="mono">{Number(signal.entry_min).toFixed(2)} – {Number(signal.entry_max).toFixed(2)}</dd>
                  </div>
                  <div>
                    <dt>Stop Loss (SL)</dt>
                    <dd className="mono sl-value">{Number(signal.stop_loss).toFixed(2)}</dd>
                  </div>
                  <div>
                    <dt>Take Profit (TP)</dt>
                    <dd className="mono tp-value">{Number(signal.take_profit).toFixed(2)}</dd>
                  </div>
                  <div>
                    <dt>Ratio R/R</dt>
                    <dd className="mono">1 : {Number(signal.risk_reward).toFixed(2)}</dd>
                  </div>
                  <div>
                    <dt>Filtre Risque</dt>
                    <dd>{signal.risk_decision ?? "Approuvé"}</dd>
                  </div>
                </dl>
              </article>
            );
          })
        )}
      </section>

      {/* Pagination Controls */}
      {totalPages > 1 && (
        <footer className="pagination-bar">
          <div className="pagination-info">
            Page <strong>{page}</strong> sur <strong>{totalPages}</strong> ({data.total} signaux)
          </div>
          <div className="pagination-buttons">
            {page > 1 ? (
              <Link href={buildUrl(page - 1)} className="btn-page">
                ← Précédent
              </Link>
            ) : (
              <span className="btn-page disabled">← Précédent</span>
            )}

            {Array.from({ length: totalPages }, (_, i) => i + 1).map((pNum) => {
              // Show first, last, and window around current page
              if (
                pNum === 1 ||
                pNum === totalPages ||
                (pNum >= page - 1 && pNum <= page + 1)
              ) {
                return (
                  <Link
                    key={pNum}
                    href={buildUrl(pNum)}
                    className={`btn-page ${pNum === page ? "active" : ""}`}
                  >
                    {pNum}
                  </Link>
                );
              }
              if (pNum === page - 2 || pNum === page + 2) {
                return <span key={pNum} className="dots">…</span>;
              }
              return null;
            })}

            {page < totalPages ? (
              <Link href={buildUrl(page + 1)} className="btn-page">
                Suivant →
              </Link>
            ) : (
              <span className="btn-page disabled">Suivant →</span>
            )}
          </div>
        </footer>
      )}
    </main>
  );
}
