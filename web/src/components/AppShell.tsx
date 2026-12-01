"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useEffect, useState, useSyncExternalStore, type ReactNode } from "react";
import type { LinkState } from "@/components/useSnapshot";
import type { Locale } from "@/lib/format";
import { DICTS, type Dict } from "@/lib/i18n";

type Theme = "system" | "light" | "dark";
type AppState = {
  locale: Locale; setLocale: (l: Locale) => void;
  theme: Theme; setTheme: (t: Theme) => void;
  window: string; setWindow: (w: string) => void;
  t: Dict;
};

const AppContext = createContext<AppState | null>(null);

const PREF_EVENT = "io-pref";

function read(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
function remember(key: string, value: string) {
  try { localStorage.setItem(key, value); } catch { /* storage unavailable: preference lasts this visit */ }
  window.dispatchEvent(new Event(PREF_EVENT));
}
function subscribe(cb: () => void) {
  window.addEventListener("storage", cb);
  window.addEventListener(PREF_EVENT, cb);
  return () => { window.removeEventListener("storage", cb); window.removeEventListener(PREF_EVENT, cb); };
}
/** Browser preference with a fixed server value, so prerendered HTML and hydration agree. */
function usePref<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  const v = useSyncExternalStore(subscribe, () => read(key), () => null);
  return v && (allowed as readonly string[]).includes(v) ? (v as T) : fallback;
}

export function AppProvider({ children }: { children: ReactNode }) {
  const locale = usePref<Locale>("io.locale", ["pt-BR", "en"], "pt-BR");
  const theme = usePref<Theme>("io.theme", ["system", "light", "dark"], "system");
  const [window, setWindow] = useState("24h");

  useEffect(() => {
    // Sync the document with preferences (external system), no React state involved.
    if (theme === "system") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", theme);
    document.documentElement.lang = locale;
  }, [theme, locale]);

  const value: AppState = {
    locale, theme, window, setWindow, t: DICTS[locale],
    setLocale: (l) => remember("io.locale", l),
    setTheme: (th) => remember("io.theme", th),
  };
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppState {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used inside AppProvider");
  return ctx;
}

const WINDOWS = ["1h", "6h", "24h"] as const;

export function TopBar({ title, subtitle, link, age, showWindow = true, controls }: {
  title: string; subtitle: string; link?: LinkState; age?: number | null; showWindow?: boolean;
  controls?: ReactNode; // page-specific controls, placed before locale/theme
}) {
  const { t, locale, setLocale, theme, setTheme, window, setWindow } = useApp();
  const path = usePathname();
  const live = link === "live" && age !== null && age !== undefined && age < 60;
  const color = live ? "var(--ok)" : link === "connecting" ? "var(--ink-2)" : "var(--warn)";
  const status = link === "connecting" ? t.connecting : live ? t.live : t.stale;
  const nav = [{ href: "/", label: t.navOverview }, { href: "/engines", label: t.navEngines }, { href: "/gpus", label: t.navGpus }, { href: "/openai", label: t.navOpenai }, { href: "/costs", label: t.navCosts }, { href: "/slo", label: t.navSlo }, { href: "/benchmarks", label: t.navBench }];
  return (
    <header className="mb-6">
      <nav aria-label="InferenceOps" className="flex flex-wrap items-center gap-1 mb-5">
        <span className="label mr-3" style={{ color: "var(--brand)" }}>InferenceOps</span>
        {nav.map((n) => {
          const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
          return (
            <Link key={n.href} href={n.href} aria-current={active ? "page" : undefined}
              className="px-3 py-1.5 rounded-lg text-sm font-semibold transition-colors"
              style={active ? { background: "var(--brand-soft)", color: "var(--brand)" } : { color: "var(--ink-2)" }}>
              {n.label}
            </Link>
          );
        })}
      </nav>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-semibold tracking-tight" style={{ fontSize: "clamp(1.8rem, 1.2rem + 2vw, 2.8rem)" }}>{title}</h1>
          <p style={{ color: "var(--ink-2)" }}>{subtitle}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {link && (
            <span className="inline-flex items-center gap-2 rounded-full px-3 py-1.5 text-sm font-semibold card" style={{ color }} aria-live="polite">
              <span className={`h-2.5 w-2.5 rounded-full ${live ? "pulse" : ""}`} style={{ background: color }} />
              {status}{age !== null && age !== undefined && <span className="num font-normal" style={{ color: "var(--ink-2)" }}>· {t.updated} {age}{t.seconds}</span>}
            </span>
          )}
          {showWindow && (
            <div role="group" aria-label={t.window} className="card inline-flex p-1 gap-1">
              {WINDOWS.map((w) => (
                <button key={w} type="button" onClick={() => setWindow(w)} aria-pressed={window === w}
                  className="num px-3 py-1 rounded-lg text-sm transition-colors"
                  style={window === w ? { background: "var(--ink)", color: "var(--bg)" } : { color: "var(--ink-2)" }}>{w}</button>
              ))}
            </div>
          )}
          {controls}
          <button type="button" className="card px-3 py-1.5 text-sm font-semibold"
            onClick={() => setLocale(locale === "pt-BR" ? "en" : "pt-BR")}>{locale === "pt-BR" ? "EN" : "PT"}</button>
          <button type="button" className="card px-3 py-1.5 text-sm" aria-label="theme"
            onClick={() => setTheme(theme === "system" ? "dark" : theme === "dark" ? "light" : "system")}>
            {theme === "dark" ? "◐" : theme === "light" ? "○" : "◑"}
          </button>
        </div>
      </div>
    </header>
  );
}
