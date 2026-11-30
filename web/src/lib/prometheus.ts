import "server-only";

/**
 * Minimal Prometheus HTTP API client. Runs only on the server: credentials never reach the browser.
 * Every call returns an explicit state so the UI can tell "no data" apart from a measured zero.
 */

export type Labels = Record<string, string>;
export type Sample = { labels: Labels; value: number };
export type Point = [timestamp: number, value: number];
export type RangeSeries = { labels: Labels; points: Point[] };

export type InstantResult =
  | { state: "ok"; series: Sample[] }
  | { state: "absent" }
  | { state: "error"; message: string };

export type RangeResult =
  | { state: "ok"; series: RangeSeries[] }
  | { state: "absent" }
  | { state: "error"; message: string };

export type PrometheusConfig = {
  url: string;
  username?: string;
  password?: string;
  timeoutMs: number;
};

type Fetch = (input: string, init?: RequestInit) => Promise<Response>;

export function configFromEnv(env: NodeJS.ProcessEnv = process.env): PrometheusConfig {
  const url = env.PROMETHEUS_URL;
  if (!url) throw new Error("PROMETHEUS_URL is not set");
  return {
    url: url.replace(/\/+$/, ""),
    username: env.PROMETHEUS_USERNAME || undefined,
    password: env.PROMETHEUS_PASSWORD || undefined,
    timeoutMs: Number(env.PROMETHEUS_TIMEOUT_MS ?? 8000),
  };
}

function headers(cfg: PrometheusConfig): Record<string, string> {
  const h: Record<string, string> = { Accept: "application/json" };
  if (cfg.username && cfg.password) {
    h.Authorization = `Basic ${btoa(`${cfg.username}:${cfg.password}`)}`;
  }
  return h;
}

async function call(cfg: PrometheusConfig, path: string, params: Record<string, string>, fetchImpl: Fetch) {
  const qs = new URLSearchParams(params).toString();
  try {
    const res = await fetchImpl(`${cfg.url}${path}?${qs}`, {
      headers: headers(cfg),
      signal: AbortSignal.timeout(cfg.timeoutMs),
      cache: "no-store",
    });
    const body = (await res.json().catch(() => null)) as
      | { status: string; error?: string; data?: { result: unknown[] } }
      | null;
    if (!res.ok || !body || body.status !== "success" || !body.data) {
      // Never echo the request (it carries the Authorization header) or the URL with credentials.
      return { ok: false as const, message: `prometheus ${res.status}: ${body?.error ?? "unexpected response"}` };
    }
    return { ok: true as const, result: body.data.result };
  } catch (err) {
    const name = err instanceof Error ? err.name : "Error";
    return { ok: false as const, message: name === "TimeoutError" ? "prometheus timeout" : "prometheus unreachable" };
  }
}

const finite = (raw: string) => {
  const n = Number(raw);
  return Number.isFinite(n) ? n : null;
};

export async function instantQuery(cfg: PrometheusConfig, promql: string, fetchImpl: Fetch = fetch): Promise<InstantResult> {
  const r = await call(cfg, "/api/v1/query", { query: promql }, fetchImpl);
  if (!r.ok) return { state: "error", message: r.message };
  const series: Sample[] = [];
  for (const item of r.result as { metric: Labels; value: [number, string] }[]) {
    const v = finite(item.value[1]);
    if (v !== null) series.push({ labels: item.metric, value: v });
  }
  return series.length ? { state: "ok", series } : { state: "absent" };
}

export async function rangeQuery(
  cfg: PrometheusConfig, promql: string, startS: number, endS: number, stepS: number, fetchImpl: Fetch = fetch,
): Promise<RangeResult> {
  const r = await call(cfg, "/api/v1/query_range",
    { query: promql, start: String(startS), end: String(endS), step: String(stepS) }, fetchImpl);
  if (!r.ok) return { state: "error", message: r.message };
  const series: RangeSeries[] = [];
  for (const item of r.result as { metric: Labels; values: [number, string][] }[]) {
    const points = item.values
      .map(([t, raw]) => [t, finite(raw)] as const)
      .filter((p): p is readonly [number, number] => p[1] !== null)
      .map(([t, v]) => [t, v] as Point);
    if (points.length) series.push({ labels: item.metric, points });
  }
  return series.length ? { state: "ok", series } : { state: "absent" };
}
