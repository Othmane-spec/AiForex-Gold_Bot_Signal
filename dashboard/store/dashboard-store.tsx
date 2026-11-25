"use client";

import * as React from "react";

export type NavSection =
  | "overview"
  | "live-trading"
  | "signals"
  | "trades"
  | "ai-consensus"
  | "performance"
  | "daily-reports"
  | "weekly-reports"
  | "risk-management"
  | "ai-config"
  | "news"
  | "notifications"
  | "monitoring"
  | "settings";

export type LayoutDensity = "compact" | "default" | "comfortable";

interface DashboardStoreValue {
  activeSection: NavSection;
  setActiveSection: (section: NavSection) => void;
  mobileSidebarOpen: boolean;
  setMobileSidebarOpen: (open: boolean) => void;
  sidebarSearch: string;
  setSidebarSearch: (query: string) => void;
  layoutDensity: LayoutDensity;
  setLayoutDensity: (density: LayoutDensity) => void;
  showAlertBanner: boolean;
  setShowAlertBanner: (show: boolean) => void;
  showStatsCards: boolean;
  setShowStatsCards: (show: boolean) => void;
  showChart: boolean;
  setShowChart: (show: boolean) => void;
  showTable: boolean;
  setShowTable: (show: boolean) => void;
  refreshIntervalSec: number;
  setRefreshIntervalSec: (sec: number) => void;
  resetLayout: () => void;
}

const DashboardStoreContext = React.createContext<DashboardStoreValue | null>(
  null
);

export function DashboardStoreProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const [activeSection, setActiveSection] =
    React.useState<NavSection>("overview");
  const [mobileSidebarOpen, setMobileSidebarOpen] = React.useState(false);
  const [sidebarSearch, setSidebarSearch] = React.useState("");
  const [layoutDensity, setLayoutDensity] =
    React.useState<LayoutDensity>("default");
  const [showAlertBanner, setShowAlertBanner] = React.useState(true);
  const [showStatsCards, setShowStatsCards] = React.useState(true);
  const [showChart, setShowChart] = React.useState(true);
  const [showTable, setShowTable] = React.useState(true);
  const [refreshIntervalSec, setRefreshIntervalSec] = React.useState(30);

  const resetLayout = React.useCallback(() => {
    setLayoutDensity("default");
    setShowAlertBanner(true);
    setShowStatsCards(true);
    setShowChart(true);
    setShowTable(true);
  }, []);

  return (
    <DashboardStoreContext.Provider
      value={{
        activeSection,
        setActiveSection,
        mobileSidebarOpen,
        setMobileSidebarOpen,
        sidebarSearch,
        setSidebarSearch,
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
        refreshIntervalSec,
        setRefreshIntervalSec,
        resetLayout,
      }}
    >
      {children}
    </DashboardStoreContext.Provider>
  );
}

export function useDashboardStore() {
  const ctx = React.useContext(DashboardStoreContext);
  if (!ctx) {
    throw new Error(
      "useDashboardStore must be used within DashboardStoreProvider"
    );
  }
  return ctx;
}
