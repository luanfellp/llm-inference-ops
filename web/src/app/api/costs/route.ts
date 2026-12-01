import { connection } from "next/server";
import { COST_WINDOWS, compareCosts, costQueries, localCostConfigFromEnv, type LocalUsage } from "@/lib/localcost";
import { openAiReportCached } from "@/lib/openaiCache";
import { configFromEnv, instantQuery } from "@/lib/prometheus";
import { scalar } from "@/lib/format";

/** Local inference cost vs OpenAI effective rate (ADR-023). Window = 1, 7 or 30 days. */
export async function GET(request: Request) {
  await connection();
  const raw = Number(new URL(request.url).searchParams.get("days") ?? 7);
  if (!(COST_WINDOWS as readonly number[]).includes(raw)) {
    return Response.json({ state: "error", message: "days must be 1, 7 or 30" }, { status: 400 });
  }
  let cfg;
  try {
    cfg = localCostConfigFromEnv();
  } catch (err) {
    return Response.json({ state: "invalid", message: err instanceof Error ? err.message : "invalid cost config" });
  }
  const prom = configFromEnv();
  const q = costQueries(raw);
  const [energy, covered, input, output, openai] = await Promise.all([
    instantQuery(prom, q.energyJoules), instantQuery(prom, q.coveredMinutes),
    instantQuery(prom, q.inputTokens), instantQuery(prom, q.outputTokens), openAiReportCached(raw),
  ]);
  const failed = [energy, covered, input, output].find((r) => r.state === "error");
  if (failed && failed.state === "error") return Response.json({ state: "error", message: failed.message });
  const usage: LocalUsage = { energyJoules: scalar(energy), coveredMinutes: scalar(covered), inputTokens: scalar(input), outputTokens: scalar(output) };
  return Response.json({ state: "ok", declared: cfg, ...compareCosts(cfg, usage, raw, openai.report) },
    { headers: { "Cache-Control": "no-store" } });
}
