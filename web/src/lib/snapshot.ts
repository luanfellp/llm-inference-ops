import type { InstantResult } from "@/lib/prometheus";
import { QUERIES, renderQuery, type RenderOptions } from "@/lib/queries";

export type Snapshot = {
  generatedAt: number;
  sourceKind: string;
  range: string;
  results: Record<string, InstantResult>;
};

export type Runner = (promql: string) => Promise<InstantResult>;

/** Runs the whole catalog in parallel. One failing query never hides the others. */
export async function buildSnapshot(run: Runner, opts: RenderOptions, now: () => number = Date.now): Promise<Snapshot> {
  const entries = await Promise.all(QUERIES.map(async (q) => {
    try {
      return [q.id, await run(renderQuery(q, opts))] as const;
    } catch {
      return [q.id, { state: "error", message: "query failed" } as InstantResult] as const;
    }
  }));
  return { generatedAt: now(), sourceKind: opts.sourceKind, range: opts.range, results: Object.fromEntries(entries) };
}
