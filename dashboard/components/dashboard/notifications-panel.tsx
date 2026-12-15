"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  NotificationDeliveryItem,
  NotificationReportPreview,
  NotificationSettings,
} from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import {
  AlertTriangle,
  Bell,
  CheckCircle2,
  RefreshCw,
  Send,
  Save,
  XCircle,
} from "lucide-react";

export function NotificationsPanel() {
  const [settings, setSettings] = useState<NotificationSettings | null>(null);
  const [history, setHistory] = useState<NotificationDeliveryItem[]>([]);
  const [failedCount, setFailedCount] = useState(0);
  const [previewKind, setPreviewKind] = useState<"daily" | "weekly">("daily");
  const [preview, setPreview] = useState<NotificationReportPreview | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [adminToken, setAdminToken] = useState("");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const loadAll = useCallback(async (kind: "daily" | "weekly") => {
    setLoading(true);
    try {
      const [sRes, hRes, pRes] = await Promise.all([
        fetch("/api/notifications/settings", { cache: "no-store" }),
        fetch("/api/notifications/history?limit=30", { cache: "no-store" }),
        fetch(`/api/notifications/reports/preview?kind=${kind}`, { cache: "no-store" }),
      ]);
      if (sRes.ok) setSettings(await sRes.json());
      if (hRes.ok) {
        const hData = await hRes.json();
        setHistory(hData.items ?? []);
        setFailedCount(hData.failed_count ?? 0);
      }
      if (pRes.ok) setPreview(await pRes.json());
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll(previewKind);
  }, [loadAll, previewKind]);

  const handleSave = async () => {
    if (!settings) return;
    setSaving(true);
    setStatusMessage(null);
    try {
      const res = await fetch("/api/notifications/settings", {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${adminToken.trim()}`,
        },
        body: JSON.stringify({
          enable_new_signal: settings.enable_new_signal,
          enable_trade_live: settings.enable_trade_live,
          enable_trade_progress: settings.enable_trade_progress,
          enable_trade_completed: settings.enable_trade_completed,
          enable_daily_report: settings.enable_daily_report,
          enable_weekly_report: settings.enable_weekly_report,
          daily_report_time: settings.daily_report_time,
          weekly_report_day: settings.weekly_report_day,
          weekly_report_time: settings.weekly_report_time,
          timezone: settings.timezone,
          language: settings.language,
          logo_path: settings.logo_path,
          brand_name: settings.brand_name,
        }),
      });
      if (res.ok) {
        setSettings(await res.json());
        setStatusMessage("Préférences enregistrées.");
      } else {
        setStatusMessage("Erreur lors de la sauvegarde.");
      }
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setStatusMessage(null);
    try {
      const res = await fetch("/api/notifications/test", {
        method: "POST",
        headers: { Authorization: `Bearer ${adminToken.trim()}` },
      });
      if (res.ok) {
        const data = await res.json();
        setStatusMessage(
          `Test envoyé : ${data.sent} réussi(s), ${data.failed} échec(s).`,
        );
        await loadAll(previewKind);
      } else {
        setStatusMessage("Échec de l'envoi du test.");
      }
    } finally {
      setTesting(false);
    }
  };

  const toggleField = (key: keyof NotificationSettings) => {
    if (!settings) return;
    setSettings({ ...settings, [key]: !settings[key] });
  };

  const toggleRows: Array<{ key: keyof NotificationSettings; label: string }> = [
    { key: "enable_new_signal", label: "Nouveaux Signaux XAUUSD" },
    { key: "enable_trade_live", label: "Trade Actif (Live)" },
    { key: "enable_trade_progress", label: "Progression (TP1 / TP2 / TP3 / BE / SL)" },
    { key: "enable_trade_completed", label: "Trade Clôturé (Résumé)" },
    { key: "enable_daily_report", label: "Rapport Quotidien" },
    { key: "enable_weekly_report", label: "Rapport Hebdomadaire (Vendredi)" },
  ];

  return (
    <div className="space-y-5">
      <label className="flex flex-wrap items-center gap-2 text-sm">
        Jeton administrateur
        <input
          type="password"
          autoComplete="off"
          value={adminToken}
          onChange={(event) => setAdminToken(event.target.value)}
          className="rounded-md border bg-background px-3 py-2"
        />
      </label>
      {/* Status Banner */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Connexion Telegram
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              {settings?.telegram_configured ? (
                <CheckCircle2 className="h-5 w-5 text-emerald-500" />
              ) : (
                <XCircle className="h-5 w-5 text-rose-500" />
              )}
              <span className="font-semibold text-sm">
                {settings?.telegram_configured
                  ? `Connecté (${settings.chat_ids_count} chat(s))`
                  : "Non configuré"}
              </span>
            </div>
            <Button
              size="sm"
              variant="outline"
              onClick={handleTest}
              disabled={testing || loading || !adminToken.trim()}
              className="gap-1.5"
            >
              <Send className="h-3.5 w-3.5" />
              {testing ? "Envoi..." : "Tester"}
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Branding & Logo
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center justify-between">
            <span className="text-sm font-medium">
              {settings?.logo_available
                ? "Logo détecté (envoi photo HTML)"
                : "En-tête HTML (aucun fichier logo)"}
            </span>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-xs font-medium text-muted-foreground">
              Notifications Échouées
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center gap-2">
            {failedCount > 0 ? (
              <AlertTriangle className="h-5 w-5 text-rose-500" />
            ) : (
              <CheckCircle2 className="h-5 w-5 text-emerald-500" />
            )}
            <span className="text-sm font-semibold">{failedCount} échec(s)</span>
          </CardContent>
        </Card>
      </div>

      {statusMessage && (
        <div className="rounded-md border border-border bg-muted/50 px-3 py-2 text-xs font-medium">
          {statusMessage}
        </div>
      )}

      {/* Preferences & Report Preview */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-3">
            <CardTitle className="text-sm font-semibold flex items-center gap-2">
              <Bell className="h-4 w-4 text-amber-500" />
              Préférences & Planification
            </CardTitle>
            <Button
              size="sm"
              onClick={handleSave}
              disabled={saving || !settings || !adminToken.trim()}
              className="gap-1.5"
            >
              <Save className="h-3.5 w-3.5" />
              {saving ? "Sauvegarde..." : "Enregistrer"}
            </Button>
          </CardHeader>
          <CardContent className="space-y-4">
            {settings ? (
              <>
                <div className="space-y-2">
                  {toggleRows.map((item) => (
                    <label
                      key={item.key}
                      className="flex items-center justify-between rounded-md border border-border/60 px-3 py-2 text-xs cursor-pointer hover:bg-muted/30"
                    >
                      <span>{item.label}</span>
                      <input
                        type="checkbox"
                        checked={Boolean(settings[item.key])}
                        onChange={() => toggleField(item.key)}
                        className="h-4 w-4 accent-amber-500"
                      />
                    </label>
                  ))}
                </div>

                <div className="grid grid-cols-2 gap-3 text-xs">
                  <label className="space-y-1">
                    <span className="text-muted-foreground">Heure Rapport Quotidien</span>
                    <input
                      type="text"
                      value={settings.daily_report_time}
                      onChange={(e) =>
                        setSettings({ ...settings, daily_report_time: e.target.value })
                      }
                      className="w-full rounded border border-border bg-background px-2.5 py-1.5"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-muted-foreground">Heure Rapport Hebdo</span>
                    <input
                      type="text"
                      value={settings.weekly_report_time}
                      onChange={(e) =>
                        setSettings({ ...settings, weekly_report_time: e.target.value })
                      }
                      className="w-full rounded border border-border bg-background px-2.5 py-1.5"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-muted-foreground">Fuseau Horaire</span>
                    <input
                      type="text"
                      value={settings.timezone}
                      onChange={(e) =>
                        setSettings({ ...settings, timezone: e.target.value })
                      }
                      className="w-full rounded border border-border bg-background px-2.5 py-1.5"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-muted-foreground">Jour Hebdo</span>
                    <input
                      type="text"
                      value={settings.weekly_report_day}
                      onChange={(e) =>
                        setSettings({ ...settings, weekly_report_day: e.target.value })
                      }
                      className="w-full rounded border border-border bg-background px-2.5 py-1.5"
                    />
                  </label>
                  <label className="space-y-1 col-span-2">
                    <span className="text-muted-foreground">Chemin du Logo (optionnel)</span>
                    <input
                      type="text"
                      placeholder="ex: assets/logo.png"
                      value={settings.logo_path ?? ""}
                      onChange={(e) =>
                        setSettings({
                          ...settings,
                          logo_path: e.target.value.trim() || null,
                        })
                      }
                      className="w-full rounded border border-border bg-background px-2.5 py-1.5"
                    />
                  </label>
                </div>
              </>
            ) : (
              <p className="text-xs text-muted-foreground">Chargement...</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-3">
            <CardTitle className="text-sm font-semibold">
              Aperçu du Rapport
            </CardTitle>
            <div className="flex gap-1.5">
              <Button
                size="sm"
                variant={previewKind === "daily" ? "default" : "outline"}
                onClick={() => setPreviewKind("daily")}
              >
                Quotidien
              </Button>
              <Button
                size="sm"
                variant={previewKind === "weekly" ? "default" : "outline"}
                onClick={() => setPreviewKind("weekly")}
              >
                Hebdomadaire
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            {preview ? (
              <pre className="whitespace-pre-wrap rounded-md border border-border/60 bg-muted/30 p-3 text-xs font-mono max-h-[380px] overflow-y-auto">
                {preview.html.replace(/<[^>]+>/g, "")}
              </pre>
            ) : (
              <p className="text-xs text-muted-foreground">Chargement de l&apos;aperçu...</p>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Delivery History */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between pb-3">
          <CardTitle className="text-sm font-semibold">
            Historique d&apos;Envoi & Monitoring
          </CardTitle>
          <Button
            size="sm"
            variant="outline"
            onClick={() => loadAll(previewKind)}
            disabled={loading}
            className="gap-1.5"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Actualiser
          </Button>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-left text-muted-foreground">
                  <th className="py-2 pr-3">Type</th>
                  <th className="py-2 pr-3">Statut</th>
                  <th className="py-2 pr-3">Tentatives</th>
                  <th className="py-2 pr-3">Chat</th>
                  <th className="py-2 pr-3">Date</th>
                  <th className="py-2">Erreur</th>
                </tr>
              </thead>
              <tbody>
                {history.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-4 text-center text-muted-foreground">
                      Aucune notification enregistrée pour le moment.
                    </td>
                  </tr>
                ) : (
                  history.map((item) => (
                    <tr key={item.id} className="border-b border-border/40">
                      <td className="py-2 pr-3 font-medium">{item.event_type}</td>
                      <td className="py-2 pr-3">
                        <span
                          className={`inline-flex rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                            item.status === "SENT"
                              ? "bg-emerald-500/15 text-emerald-400"
                              : item.status === "FAILED"
                                ? "bg-rose-500/15 text-rose-400"
                                : "bg-amber-500/15 text-amber-400"
                          }`}
                        >
                          {item.status}
                        </span>
                      </td>
                      <td className="py-2 pr-3">{item.attempts}</td>
                      <td className="py-2 pr-3 font-mono">{item.chat_id}</td>
                      <td className="py-2 pr-3 text-muted-foreground">
                        {new Date(item.created_at).toLocaleString()}
                      </td>
                      <td className="py-2 text-rose-400 truncate max-w-[240px]">
                        {item.last_error ?? "—"}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
