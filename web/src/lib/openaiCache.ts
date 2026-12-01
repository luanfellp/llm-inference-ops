import "server-only";
import { buildOpenAiReport, openAiConfigFromEnv, type OpenAiReport } from "@/lib/openai";

/** Admin endpoints are rate limited and daily-bucketed: one successful report per period per 5 min. */
const TTL_MS = 5 * 60 * 1000;
const cache = new Map<number, { at: number; report: OpenAiReport }>();

export async function openAiReportCached(days: number, nowMs: number = Date.now()): Promise<{ report: OpenAiReport; at: number }> {
  const hit = cache.get(days);
  if (hit && nowMs - hit.at < TTL_MS) return hit;
  const report = await buildOpenAiReport(openAiConfigFromEnv(), days, Math.floor(nowMs / 1000));
  if (report.state === "ok") cache.set(days, { at: nowMs, report });
  return { report, at: nowMs };
}
