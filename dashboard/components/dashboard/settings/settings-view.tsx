"use client";

import * as React from "react";
import { Monitor, Moon, Sun, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useTheme, ThemePreference } from "@/components/theme-provider";
import { LayoutDensity, useDashboardStore } from "@/store/dashboard-store";

export function SettingsView() {
  const { preference, resolvedTheme, setPreference } = useTheme();
  const {
    layoutDensity,
    setLayoutDensity,
    refreshIntervalSec,
    setRefreshIntervalSec,
    showAlertBanner,
    setShowAlertBanner,
    showStatsCards,
    setShowStatsCards,
    showChart,
    setShowChart,
    showTable,
    setShowTable,
    resetLayout,
  } = useDashboardStore();

  const themeOptions: {
    value: ThemePreference;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
  }[] = [
    {
      value: "system",
      label: `System (${resolvedTheme === "dark" ? "Currently Dark" : "Currently Light"})`,
      icon: Monitor,
    },
    { value: "light", label: "Light", icon: Sun },
    { value: "dark", label: "Dark", icon: Moon },
  ];

  return (
    <div className="space-y-6 max-w-3xl">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Appearance &amp; Theme</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2.5">
          {themeOptions.map((opt) => {
            const Icon = opt.icon;
            const active = preference === opt.value;
            return (
              <Button
                key={opt.value}
                type="button"
                variant={active ? "default" : "outline"}
                size="sm"
                onClick={() => setPreference(opt.value)}
                className="gap-2"
              >
                <Icon className="size-4" />
                {opt.label}
              </Button>
            );
          })}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Layout Density</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2.5">
          {(["compact", "default", "comfortable"] as LayoutDensity[]).map(
            (density) => (
              <Button
                key={density}
                type="button"
                variant={layoutDensity === density ? "default" : "outline"}
                size="sm"
                onClick={() => setLayoutDensity(density)}
                className="capitalize"
              >
                {density}
              </Button>
            )
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Auto-Refresh Interval</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2.5">
          {[15, 30, 60, 0].map((sec) => (
            <Button
              key={sec}
              type="button"
              variant={refreshIntervalSec === sec ? "default" : "outline"}
              size="sm"
              onClick={() => setRefreshIntervalSec(sec)}
            >
              {sec === 0 ? "Manual Only" : `Every ${sec}s`}
            </Button>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-base">Overview Sections</CardTitle>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={resetLayout}
            className="gap-1.5 text-xs"
          >
            <RefreshCw className="size-3.5" />
            Reset
          </Button>
        </CardHeader>
        <CardContent className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
          {[
            {
              label: "Status Banner",
              checked: showAlertBanner,
              toggle: setShowAlertBanner,
            },
            {
              label: "KPI Statistics Cards",
              checked: showStatsCards,
              toggle: setShowStatsCards,
            },
            {
              label: "Trading Performance Chart",
              checked: showChart,
              toggle: setShowChart,
            },
            {
              label: "Recent Trades Table",
              checked: showTable,
              toggle: setShowTable,
            },
          ].map((item) => (
            <label
              key={item.label}
              className="flex items-center justify-between rounded-lg border p-3 cursor-pointer"
            >
              <span>{item.label}</span>
              <input
                type="checkbox"
                checked={item.checked}
                onChange={(e) => item.toggle(e.target.checked)}
                className="size-4 accent-primary"
              />
            </label>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
