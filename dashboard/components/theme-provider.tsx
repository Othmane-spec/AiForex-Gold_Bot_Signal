"use client";

import * as React from "react";

export type ThemePreference = "system" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";

interface ThemeContextValue {
  preference: ThemePreference;
  resolvedTheme: ResolvedTheme;
  setPreference: (pref: ThemePreference) => void;
  toggleRenderedTheme: () => void;
}

const ThemeContext = React.createContext<ThemeContextValue | null>(null);

const STORAGE_KEY = "color-scheme";

function getSystemTheme(): ResolvedTheme {
  if (typeof window === "undefined") return "dark";
  return window.matchMedia("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

function applyThemeToDom(pref: ThemePreference, resolved: ResolvedTheme) {
  if (typeof document === "undefined") return;
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta) {
    meta.setAttribute("content", pref === "system" ? "light dark" : pref);
  }
  const root = document.documentElement;
  root.classList.remove("light", "dark");
  root.classList.add(resolved);
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [preference, setPreferenceState] =
    React.useState<ThemePreference>("system");
  const [systemTheme, setSystemTheme] = React.useState<ResolvedTheme>("dark");

  React.useEffect(() => {
    let stored: string | null = null;
    try {
      stored = localStorage.getItem(STORAGE_KEY);
    } catch {
      stored = null;
    }
    const initialPref: ThemePreference =
      stored === "light" || stored === "dark" ? stored : "system";
    const sys = getSystemTheme();
    setPreferenceState(initialPref);
    setSystemTheme(sys);
    applyThemeToDom(initialPref, initialPref === "system" ? sys : initialPref);

    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const onMediaChange = (e: MediaQueryListEvent) => {
      const nextSys: ResolvedTheme = e.matches ? "dark" : "light";
      setSystemTheme(nextSys);
      let currentStored: string | null = null;
      try {
        currentStored = localStorage.getItem(STORAGE_KEY);
      } catch {
        currentStored = null;
      }
      if (currentStored !== "light" && currentStored !== "dark") {
        applyThemeToDom("system", nextSys);
      }
    };
    const onStorageChange = (e: StorageEvent) => {
      if (e.key !== STORAGE_KEY) return;
      const nextPref: ThemePreference =
        e.newValue === "light" || e.newValue === "dark"
          ? e.newValue
          : "system";
      const sysNow = getSystemTheme();
      setPreferenceState(nextPref);
      setSystemTheme(sysNow);
      applyThemeToDom(nextPref, nextPref === "system" ? sysNow : nextPref);
    };

    media.addEventListener("change", onMediaChange);
    window.addEventListener("storage", onStorageChange);
    return () => {
      media.removeEventListener("change", onMediaChange);
      window.removeEventListener("storage", onStorageChange);
    };
  }, []);

  const resolvedTheme: ResolvedTheme =
    preference === "system" ? systemTheme : preference;

  const setPreference = React.useCallback((pref: ThemePreference) => {
    try {
      if (pref === "system") {
        localStorage.removeItem(STORAGE_KEY);
      } else {
        localStorage.setItem(STORAGE_KEY, pref);
      }
    } catch {
      // Ignore storage errors in restricted contexts
    }
    const sys = getSystemTheme();
    setPreferenceState(pref);
    setSystemTheme(sys);
    applyThemeToDom(pref, pref === "system" ? sys : pref);
  }, []);

  const toggleRenderedTheme = React.useCallback(() => {
    const sys = getSystemTheme();
    const currentResolved = preference === "system" ? sys : preference;
    const target: ResolvedTheme = currentResolved === "dark" ? "light" : "dark";
    if (target === sys) {
      setPreference("system");
    } else {
      setPreference(target);
    }
  }, [preference, setPreference]);

  return (
    <ThemeContext.Provider
      value={{ preference, resolvedTheme, setPreference, toggleRenderedTheme }}
    >
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  const ctx = React.useContext(ThemeContext);
  if (!ctx) {
    throw new Error("useTheme must be used within ThemeProvider");
  }
  return ctx;
}
