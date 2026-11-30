import { configFromEnv, rangeQuery } from "@/lib/prometheus";
import { RANGE_QUERIES, findQuery, rangeExpr } from "@/lib/queries";
import { WINDOWS, parseParams } from "@/lib/server";

const POINTS = 120;

export async function GET(request: Request) {
  const url = new URL(request.url);
  const q = findQuery(RANGE_QUERIES, url.searchParams.get("id") ?? "");
  if (!q) return Response.json({ state: "error", message: "unknown series" }, { status: 400 });
  const p = parseParams(url);
  const end = Math.floor(Date.now() / 1000);
  const span = WINDOWS[p.window];
  const step = Math.max(15, Math.floor(span / POINTS));
  const result = await rangeQuery(configFromEnv(), rangeExpr(q, { sourceKind: p.sourceKind, range: "5m" }, step),
    end - span, end, step);
  return Response.json({ id: q.id, window: p.window, step, ...result }, { headers: { "Cache-Control": "no-store" } });
}
