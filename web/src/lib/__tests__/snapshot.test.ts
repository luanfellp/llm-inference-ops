import { describe, expect, it, vi } from "vitest";
import { buildSnapshot } from "@/lib/snapshot";
import type { InstantResult } from "@/lib/prometheus";

describe("buildSnapshot", () => {
  it("runs every catalog query and keeps each result state", async () => {
    const run = vi.fn(async (promql: string): Promise<InstantResult> =>
      promql.includes("gpu_xid") ? { state: "absent" } : { state: "ok", series: [{ labels: {}, value: 1 }] });
    const snap = await buildSnapshot(run, { sourceKind: "native", range: "1h" }, () => 1000);
    expect(snap.generatedAt).toBe(1000);
    expect(snap.sourceKind).toBe("native");
    expect(snap.results.gpuXidWindow).toEqual({ state: "absent" });
    expect(snap.results.outputTokensPerSecond.state).toBe("ok");
    expect(run).toHaveBeenCalledTimes(Object.keys(snap.results).length);
  });

  it("turns a thrown query into an error result instead of failing the snapshot", async () => {
    const run = vi.fn(async (): Promise<InstantResult> => { throw new Error("boom"); });
    const snap = await buildSnapshot(run, { sourceKind: "native", range: "1h" }, () => 1);
    expect(Object.values(snap.results).every((r) => r.state === "error")).toBe(true);
  });
});
