import { configFromEnv, rangeQuery } from "@/lib/prometheus";
import { ENGINE_RANGE_QUERIES, GPU_RANGE_QUERIES, RANGE_QUERIES, findQuery, rangeExpr } from "@/lib/queries";
import { WINDOWS, parseParams } from "@/lib/server";

const POINTS = 120;

export async function GET(request: Request) {
  const url = new URL(request.url);
  const id = url.searchParams.get("id") ?? "";
  const q = findQuery(RANGE_QUERIES, id) ?? findQuery(ENGINE_RANGE_QUERIES, id) ?? findQuery(GPU_RANGE_QUERIES, id);
  if (!q) return Response.json({ state: "error", message: "unknown series" }, { status: 400 });
  const p = parseParams(url);
  const end = Math.floor(Date.now() / 1000);
  const span = WINDOWS[p.window];
  const step = Math.max(15, Math.floor(span / POINTS));
  let expr: string;
  try {
    expr = rangeExpr(q, { sourceKind: p.sourceKind, range: "5m", model: url.searchParams.get("model") ?? undefined }, step);
  } catch {
    return Response.json({ state: "error", message: "invalid parameters" }, { status: 400 });
  }
  const result = await rangeQuery(configFromEnv(), expr, end - span, end, step);
  return Response.json({ id: q.id, window: p.window, step, ...result }, { headers: { "Cache-Control": "no-store" } });
}
