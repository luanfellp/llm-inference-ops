import "server-only";
import { configFromEnv, instantQuery } from "@/lib/prometheus";

/** Closed query: the first-content objective declared on the probe of the same model and engine. */
export const PROBE_OBJECTIVE_QUERY = "max by (model_alias, engine) (inferenceops:probe_first_content_objective_seconds)";

export async function probeObjective(model: string, engine: string): Promise<number | null> {
  try {
    const r = await instantQuery(configFromEnv(), PROBE_OBJECTIVE_QUERY);
    if (r.state !== "ok") return null;
    return r.series.find((s) => s.labels.model_alias === model && s.labels.engine === engine)?.value ?? null;
  } catch {
    return null;
  }
}
