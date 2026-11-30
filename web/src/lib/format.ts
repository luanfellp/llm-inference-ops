import type { InstantResult } from "@/lib/prometheus";

export type Locale = "pt-BR" | "en";

/** Single value of a result, or null when absent/error. A measured 0 stays 0. */
export function scalar(r: InstantResult | undefined): number | null {
  return r?.state === "ok" ? r.series[0]?.value ?? null : null;
}

/** label value → sample value. Empty object when absent/error. */
export function byLabel(r: InstantResult | undefined, label: string): Record<string, number> {
  if (r?.state !== "ok") return {};
  return Object.fromEntries(r.series.map((s) => [s.labels[label] ?? "", s.value]));
}

export const DASH = "—";

export function fmtNumber(v: number | null, locale: Locale, digits = 0): string {
  if (v === null) return DASH;
  return new Intl.NumberFormat(locale, { maximumFractionDigits: digits, minimumFractionDigits: digits }).format(v);
}

export function fmtCompact(v: number | null, locale: Locale): string {
  if (v === null) return DASH;
  return new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 1 }).format(v);
}

export function fmtPercent(v: number | null, locale: Locale): string {
  if (v === null) return DASH;
  return new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 }).format(v);
}

export function fmtBytes(v: number | null, locale: Locale): string {
  if (v === null) return DASH;
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let i = 0;
  let n = v;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return `${fmtNumber(n, locale, n >= 100 || i === 0 ? 0 : 1)} ${units[i]}`;
}
