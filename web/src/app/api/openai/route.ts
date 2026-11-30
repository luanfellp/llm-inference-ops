import { PERIODS, buildOpenAiReport, openAiConfigFromEnv, type OpenAiReport } from "@/lib/openai";

/** Admin endpoints are rate limited and daily-bucketed: cache each period for 5 minutes. */
const TTL_MS = 5 * 60 * 1000;
const cache = new Map<number, { at: number; report: OpenAiReport }>();

export async function GET(request: Request) {
  const raw = Number(new URL(request.url).searchParams.get("days") ?? 7);
  const days = (PERIODS as readonly number[]).includes(raw) ? raw : 7;
  const hit = cache.get(days);
  const now = Date.now();
  if (hit && now - hit.at < TTL_MS) {
    return Response.json({ ...hit.report, cachedAt: hit.at }, { headers: { "Cache-Control": "no-store" } });
  }
  const report = await buildOpenAiReport(openAiConfigFromEnv(), days, Math.floor(now / 1000));
  if (report.state === "ok") cache.set(days, { at: now, report });
  return Response.json({ ...report, cachedAt: now }, { headers: { "Cache-Control": "no-store" } });
}
