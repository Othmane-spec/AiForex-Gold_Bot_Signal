"use client";

import { useEffect, useState } from "react";

type BotLog = {
  timestamp: string;
  level: string;
  logger: string;
  message: string;
};

const POLL_INTERVAL_MS = 5000;

function levelClass(level: string): string {
  return `bot-log-level level-${level.toLowerCase()}`;
}

export default function BotLogPanel() {
  const [logs, setLogs] = useState<BotLog[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);

  useEffect(() => {
    let active = true;

    const loadLogs = async () => {
      try {
        const response = await fetch("/api/bot-logs", { cache: "no-store" });
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        const data = (await response.json()) as BotLog[];
        if (active) {
          setLogs(data);
          setError(null);
          setUpdatedAt(new Date());
        }
      } catch {
        if (active) {
          setError("Les logs sont temporairement indisponibles.");
        }
      }
    };

    void loadLogs();
    const timer = window.setInterval(() => void loadLogs(), POLL_INTERVAL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  return (
    <section className="bot-log-section" aria-labelledby="bot-log-title">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Surveillance temps réel</p>
          <h2 id="bot-log-title">Journal du bot</h2>
        </div>
        <span className="live-status">
          <i className="live-dot" /> Mise à jour automatique · 5 s
        </span>
      </div>
      <div className="bot-log-card card" aria-live="polite">
        <div className="bot-log-toolbar">
          <span className="muted">
            {updatedAt
              ? `Dernière mise à jour : ${updatedAt.toLocaleTimeString("fr-FR")}`
              : "Connexion au backend..."}
          </span>
          <span className="muted">{logs.length} événements récents</span>
        </div>
        {error ? (
          <p className="state error-state">{error}</p>
        ) : logs.length === 0 ? (
          <p className="state">Aucun événement récent.</p>
        ) : (
          <div className="bot-log-list">
            {logs.map((log, index) => (
              <div className="bot-log-row" key={`${log.timestamp}-${index}`}>
                <time dateTime={log.timestamp}>
                  {new Date(log.timestamp).toLocaleTimeString("fr-FR", {
                    hour: "2-digit",
                    minute: "2-digit",
                    second: "2-digit",
                    timeZone: "UTC",
                  })}{" "}
                  UTC
                </time>
                <span className={levelClass(log.level)}>{log.level}</span>
                <span className="bot-log-source">{log.logger}</span>
                <span className="bot-log-message">{log.message}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
