import "server-only";
import { configFromEnv, instantQuery } from "@/lib/prometheus";
import { buildSnapshot, type Snapshot } from "@/lib/snapshot";
import { SOURCE_KINDS } from "@/lib/queries";

export const WINDOWS = { "15m": 15 * 60, "1h": 3600, "6h": 6 * 3600, "24h": 24 * 3600, "7d": 7 * 86400 } as const;
export type WindowKey = keyof typeof WINDOWS;

export type Params = { sourceKind: string; window: WindowKey };

/** Validates query-string parameters against allowlists; anything else falls back to defaults. */
export function parseParams(url: URL): Params {
  const sk = url.searchParams.get("sk") ?? process.env.CONSOLE_DEFAULT_SOURCE_KIND ?? "native";
  const w = url.searchParams.get("window") ?? "24h";
  return {
    sourceKind: (SOURCE_KINDS as readonly string[]).includes(sk) ? sk : "native",
    window: (w in WINDOWS ? w : "24h") as WindowKey,
  };
}

export function snapshotFor(p: Params): Promise<Snapshot> {
  const cfg = configFromEnv();
  return buildSnapshot((promql) => instantQuery(cfg, promql), { sourceKind: p.sourceKind, range: p.window });
}
