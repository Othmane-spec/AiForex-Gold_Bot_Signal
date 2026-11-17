"use client";

import React from "react";
import { Moon, Sun, Activity } from "lucide-react";
import { Button } from "@/components/ui/button";

interface DashboardHeaderProps {
  botStatus?: "online" | "offline" | "unknown";
}

export function DashboardHeader({ botStatus = "unknown" }: DashboardHeaderProps) {
  const [isDark, setIsDark] = React.useState(true);

  React.useEffect(() => {
    const root = document.documentElement;
    if (isDark) {
      root.classList.remove("light");
    } else {
      root.classList.add("light");
    }
  }, [isDark]);

  return (
    <header className="sticky top-0 z-40 border-b border-border/80 bg-background/80 backdrop-blur-lg">
      <div className="container flex h-14 items-center justify-between px-4">
        {/* Left: Logo + Title */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5">
            <Activity className="h-5 w-5 text-primary" />
            <h1 className="text-sm font-bold tracking-tight text-foreground">
              XAUUSD Trading Bot
            </h1>
          </div>
          <span className="hidden sm:inline-flex text-[10px] font-semibold tracking-wider text-primary uppercase bg-primary/10 border border-primary/20 rounded-full px-2 py-0.5">
            Gold Signal Engine
          </span>
        </div>

        {/* Right: Status + Theme Toggle */}
        <div className="flex items-center gap-3">
          {/* Bot Status */}
          <div className="flex items-center gap-1.5 text-xs">
            <span className="relative flex h-2 w-2">
              {botStatus === "online" ? (
                <>
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
                  <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
                </>
              ) : (
                <span className="relative inline-flex rounded-full h-2 w-2 bg-slate-500"></span>
              )}
            </span>
            <span
              className={`font-medium ${
                botStatus === "online" ? "text-emerald-400" : "text-muted-foreground"
              }`}
            >
              {botStatus === "online" ? "Bot Actif" : "Bot Hors-Ligne"}
            </span>
          </div>

          {/* Theme Toggle */}
          <Button
            variant="ghost"
            size="icon"
            className="h-8 w-8"
            onClick={() => setIsDark(!isDark)}
          >
            {isDark ? (
              <Sun className="h-4 w-4 text-amber-400" />
            ) : (
              <Moon className="h-4 w-4 text-primary" />
            )}
            <span className="sr-only">Changer le thème</span>
          </Button>
        </div>
      </div>
    </header>
  );
}
