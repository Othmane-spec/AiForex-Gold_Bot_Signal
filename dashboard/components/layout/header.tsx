"use client";

import * as React from "react";
import {
  PanelLeft,
  RefreshCw,
  Check,
  SlidersHorizontal,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { ThemeToggle } from "@/components/theme-toggle";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { NAV_GROUPS } from "@/components/layout/sidebar";
import { LayoutDensity, useDashboardStore } from "@/store/dashboard-store";

const densityLabels: Record<LayoutDensity, string> = {
  default: "Default",
  compact: "Compact",
  comfortable: "Comfortable",
};

interface DashboardHeaderProps {
  lastUpdated: string;
  isRefreshing: boolean;
  onRefresh: () => void;
  isTradingBlocked?: boolean;
}

export function DashboardHeader({
  lastUpdated,
  isRefreshing,
  onRefresh,
  isTradingBlocked,
}: DashboardHeaderProps) {
  const {
    activeSection,
    setMobileSidebarOpen,
    layoutDensity,
    setLayoutDensity,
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

  const currentNav = React.useMemo(() => {
    for (const g of NAV_GROUPS) {
      const found = g.items.find((i) => i.id === activeSection);
      if (found) return found;
    }
    return NAV_GROUPS[0].items[0];
  }, [activeSection]);

  const ActiveIcon = currentNav.icon;

  return (
    <header className="w-full flex items-center gap-3 px-4 sm:px-6 py-3.5 border-b bg-background shrink-0">
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className="lg:hidden size-9"
        onClick={() => setMobileSidebarOpen(true)}
        aria-label="Open navigation menu"
      >
        <PanelLeft className="size-5" />
      </Button>

      <ActiveIcon className="size-5 text-muted-foreground shrink-0" />
      <div className="flex-1 min-w-0">
        <h1 className="font-semibold text-base truncate">{currentNav.label}</h1>
      </div>

      <span className="hidden md:inline-flex items-center gap-1.5 rounded-md border bg-muted/40 px-2.5 py-1 text-xs font-medium">
        <span
          className={`size-1.5 rounded-full ${
            isTradingBlocked ? "bg-amber-500" : "bg-emerald-500"
          }`}
        />
        XAUUSD {isTradingBlocked ? "• News Blackout" : "• Live Feed"}
      </span>

      <span className="hidden sm:block text-xs text-muted-foreground">
        Updated {lastUpdated}
      </span>

      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={onRefresh}
        disabled={isRefreshing}
        className="gap-1.5 h-8"
      >
        <RefreshCw
          className={`size-3.5 ${isRefreshing ? "animate-spin" : ""}`}
        />
        <span className="hidden sm:inline">Refresh</span>
      </Button>

      <ThemeToggle />

      {activeSection === "overview" && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="hidden sm:flex gap-1.5 h-8"
            >
              <SlidersHorizontal className="size-3.5" />
              Edit Layout
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-56">
            <DropdownMenuLabel className="text-xs text-muted-foreground">
              Layout Density
            </DropdownMenuLabel>
            {(Object.keys(densityLabels) as LayoutDensity[]).map((key) => (
              <DropdownMenuItem
                key={key}
                onClick={() => setLayoutDensity(key)}
              >
                {densityLabels[key]}
                {layoutDensity === key && <Check className="size-4 ml-auto" />}
              </DropdownMenuItem>
            ))}

            <DropdownMenuSeparator />

            <DropdownMenuLabel className="text-xs text-muted-foreground">
              Show / Hide Sections
            </DropdownMenuLabel>
            <DropdownMenuCheckboxItem
              checked={showAlertBanner}
              onCheckedChange={setShowAlertBanner}
            >
              Status Banner
            </DropdownMenuCheckboxItem>
            <DropdownMenuCheckboxItem
              checked={showStatsCards}
              onCheckedChange={setShowStatsCards}
            >
              KPI Statistics Cards
            </DropdownMenuCheckboxItem>
            <DropdownMenuCheckboxItem
              checked={showChart}
              onCheckedChange={setShowChart}
            >
              Trading Performance Chart
            </DropdownMenuCheckboxItem>
            <DropdownMenuCheckboxItem
              checked={showTable}
              onCheckedChange={setShowTable}
            >
              Recent Trades Table
            </DropdownMenuCheckboxItem>

            <DropdownMenuSeparator />

            <DropdownMenuItem onClick={resetLayout}>
              <RefreshCw className="size-3.5 mr-2" />
              Reset to Default
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </header>
  );
}
