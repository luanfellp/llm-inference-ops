import { connection } from "next/server";
import { getRun, resultsDirFromEnv } from "@/lib/benchmarks";
import { probeObjective } from "@/lib/benchserver";
import { estimateCapacity, objectiveFor } from "@/lib/capacity";

export async function GET(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  await connection();
  const { id } = await params;
  const run = await getRun(resultsDirFromEnv(), id);
  if (!run) return Response.json({ state: "error", message: "unknown run" }, { status: 404 });
  const needsProbe = !run.objectives || (run.objectives.ttft_p95_seconds === null && run.objectives.min_output_tokens_per_second_per_user_p5 === null);
  const probe = needsProbe ? await probeObjective(run.subject.model_alias, run.subject.engine) : null;
  const capacity = estimateCapacity(run, objectiveFor(run, probe));
  return Response.json({ state: "ok", run, capacity }, { headers: { "Cache-Control": "no-store" } });
}
