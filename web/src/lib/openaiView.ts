import type { Locale } from "@/lib/format";

/** OpenAI daily buckets start at 00:00 UTC: label them in UTC or every bar shifts a day west of Greenwich. */
export function dayLabel(dayS: number, locale: Locale): string {
  return new Date(dayS * 1000).toLocaleDateString(locale, { day: "2-digit", month: "2-digit", timeZone: "UTC" });
}

export function perDay(total: number | null, days: number): number | null {
  return total === null || days <= 0 ? null : total / days;
}

export function cacheShare(keys: { inputTokens: number; cachedTokens: number }[]): number | null {
  const input = keys.reduce((a, k) => a + k.inputTokens, 0);
  if (input <= 0) return null;
  return keys.reduce((a, k) => a + k.cachedTokens, 0) / input;
}

/** A report still on screen from the previous period must not be labelled with the new one. */
export function isStale(report: { state: string; days?: number }, selected: number): boolean {
  return report.state === "ok" && report.days !== selected;
}

export type DailyRow = { day: number; value: number | null; partial: boolean };

/**
 * Daily cost rows for the chart. A closed day OpenAI answered without cost is a real 0; the day still
 * running is partial and, while empty, has no value at all (absence is never zero).
 */
export function dailyRows(daily: { day: number; cost: Record<string, number> }[], currency: string, nowS: number): DailyRow[] {
  return daily.map(({ day, cost }) => {
    const partial = day + 86400 > nowS;
    const value = cost[currency] ?? (partial ? null : 0);
    return { day, value, partial };
  });
}

/** Mean cost of the closed days: the running day would drag the average down. */
export function closedAverage(rows: DailyRow[]): number | null {
  const closed = rows.filter((r) => !r.partial && r.value !== null);
  return closed.length ? closed.reduce((a, r) => a + (r.value ?? 0), 0) / closed.length : null;
}
