"use client";

import * as React from "react";
import {
  LayoutDashboard,
  Activity,
  Radio,
  History,
  BrainCircuit,
  TrendingUp,
  FileText,
  CalendarRange,
  ShieldAlert,
  Sliders,
  Newspaper,
  Bell,
  Terminal,
  Settings,
  Search,
  ChevronRight,
  X,
} from "lucide-react";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";
import { NavSection, useDashboardStore } from "@/store/dashboard-store";

export interface NavItem {
  id: NavSection;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  badge?: string;
}

export const NAV_GROUPS: { title: string; items: NavItem[] }[] = [
  {
    title: "MAIN",
    items: [
      { id: "overview", label: "Overview", icon: LayoutDashboard },
      { id: "live-trading", label: "Live Trading", icon: Activity },
      { id: "signals", label: "Trading Signals", icon: Radio },
      { id: "trades", label: "Trade History", icon: History },
      { id: "ai-consensus", label: "AI Consensus", icon: BrainCircuit },
    ],
  },
  {
    title: "ANALYTICS",
    items: [
      { id: "performance", label: "Performance Analytics", icon: TrendingUp },
      { id: "daily-reports", label: "Daily Reports", icon: FileText },
      { id: "weekly-reports", label: "Weekly Reports", icon: CalendarRange },
      { id: "risk-management", label: "Risk Management", icon: ShieldAlert },
    ],
  },
  {
    title: "SYSTEM",
    items: [
      { id: "ai-config", label: "AI Configuration", icon: Sliders },
      { id: "news", label: "News & Calendar", icon: Newspaper },
      { id: "notifications", label: "Telegram Notifications", icon: Bell },
      { id: "monitoring", label: "System Monitoring", icon: Terminal },
      { id: "settings", label: "Settings", icon: Settings },
    ],
  },
];

interface SidebarInnerProps {
  openTradesCount: number;
  activeSignalsCount: number;
  onSelect?: () => void;
}

function SidebarInner({
  openTradesCount,
  activeSignalsCount,
  onSelect,
}: SidebarInnerProps) {
  const { activeSection, setActiveSection, sidebarSearch, setSidebarSearch } =
    useDashboardStore();
  const searchInputRef = React.useRef<HTMLInputElement>(null);

  React.useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        searchInputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const query = sidebarSearch.trim().toLowerCase();

  return (
    <div className="flex h-full flex-col bg-sidebar text-sidebar-foreground">
      {/* Brand Header */}
      <div className="flex items-center justify-between px-5 pt-5 pb-4">
        <div className="flex items-center gap-2.5">
          <div className="size-8 rounded-lg overflow-hidden border border-border bg-card flex items-center justify-center shrink-0">
            <img
              src="/logo.png"
              alt="PRINTFOREX Logo"
              className="size-full object-cover"
            />
          </div>
          <div className="min-w-0">
            <p className="text-sm font-semibold tracking-tight leading-none">
              PRINTFOREX
            </p>
            <p className="text-[11px] text-muted-foreground mt-1 leading-none">
              XAUUSD Intelligence
            </p>
          </div>
        </div>
        <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[10px] font-semibold text-amber-600 dark:text-amber-400">
          GOLD
        </span>
      </div>

      {/* Search Bar */}
      <div className="px-4 pb-3">
        <div className="relative">
          <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 size-3.5 text-muted-foreground" />
          <Input
            ref={searchInputRef}
            value={sidebarSearch}
            onChange={(e) => setSidebarSearch(e.target.value)}
            placeholder="Navigate..."
            aria-label="Filter navigation"
            className="h-8 pl-8 pr-12 text-xs bg-background"
          />
          {sidebarSearch ? (
            <button
              type="button"
              onClick={() => setSidebarSearch("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              aria-label="Clear search"
            >
              <X className="size-3.5" />
            </button>
          ) : (
            <kbd className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 rounded bg-muted px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground">
              ⌘K
            </kbd>
          )}
        </div>
      </div>

      {/* Navigation Groups */}
      <nav
        aria-label="Main navigation"
        className="flex-1 overflow-y-auto px-3 pb-4 space-y-5 table-scrollbar"
      >
        {NAV_GROUPS.map((group) => {
          const filtered = group.items.filter((item) =>
            query ? item.label.toLowerCase().includes(query) : true
          );
          if (filtered.length === 0) return null;

          return (
            <div key={group.title}>
              <p className="px-2.5 mb-1.5 text-[10px] font-semibold tracking-wider text-muted-foreground uppercase">
                {group.title}
              </p>
              <ul className="space-y-0.5">
                {filtered.map((item) => {
                  const isActive = activeSection === item.id;
                  const Icon = item.icon;
                  let badgeValue: string | null = null;
                  if (item.id === "live-trading" && openTradesCount > 0) {
                    badgeValue = String(openTradesCount);
                  } else if (item.id === "signals" && activeSignalsCount > 0) {
                    badgeValue = String(activeSignalsCount);
                  }

                  return (
                    <li key={item.id}>
                      <button
                        type="button"
                        onClick={() => {
                          setActiveSection(item.id);
                          onSelect?.();
                        }}
                        aria-current={isActive ? "page" : undefined}
                        className={cn(
                          "w-full flex items-center gap-2.5 rounded-lg px-2.5 h-9 text-sm transition-colors text-left",
                          isActive
                            ? "bg-sidebar-accent text-sidebar-accent-foreground font-medium"
                            : "text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground"
                        )}
                      >
                        <Icon className="size-4 shrink-0" />
                        <span className="flex-1 truncate">{item.label}</span>
                        {badgeValue && (
                          <span className="rounded-full bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 px-1.5 py-0.5 text-[10px] font-semibold">
                            {badgeValue}
                          </span>
                        )}
                        {isActive && (
                          <ChevronRight className="size-3.5 text-muted-foreground opacity-70 shrink-0" />
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
      </nav>

      {/* Footer Status */}
      <div className="p-4 border-t border-sidebar-border">
        <div className="rounded-lg border bg-card p-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium">XAUUSD Engine</span>
            <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-emerald-600 dark:text-emerald-400">
              <span className="size-1.5 rounded-full bg-emerald-500 animate-pulse" />
              Active
            </span>
          </div>
          <p className="text-[11px] text-muted-foreground mt-1">
            M15 / H1 Signal Pipeline
          </p>
        </div>
      </div>
    </div>
  );
}

export function DashboardSidebar({
  openTradesCount,
  activeSignalsCount,
}: {
  openTradesCount: number;
  activeSignalsCount: number;
}) {
  const { mobileSidebarOpen, setMobileSidebarOpen } = useDashboardStore();

  return (
    <>
      <aside className="hidden lg:block w-64 shrink-0 border-r border-sidebar-border bg-sidebar">
        <SidebarInner
          openTradesCount={openTradesCount}
          activeSignalsCount={activeSignalsCount}
        />
      </aside>

      <Sheet open={mobileSidebarOpen} onOpenChange={setMobileSidebarOpen}>
        <SheetContent side="left" className="w-72 p-0 bg-sidebar">
          <SidebarInner
            openTradesCount={openTradesCount}
            activeSignalsCount={activeSignalsCount}
            onSelect={() => setMobileSidebarOpen(false)}
          />
        </SheetContent>
      </Sheet>
    </>
  );
}
