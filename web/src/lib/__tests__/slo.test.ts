import { describe, expect, it } from "vitest";
import { SLO_INSTANT, SLO_RANGE, buildSloView, probeHealth } from "@/lib/slo";
import type { InstantResult, RangeResult } from "@/lib/prometheus";

const absent: InstantResult = { state: "absent" };
const one = (labels: Record<string, string>, value: number): InstantResult => ({ state: "ok", series: [{ labels, value }] });
const inst = (over: Partial<Record<keyof typeof SLO_INSTANT, InstantResult>>) =>
  Object.fromEntries(Object.keys(SLO_INSTANT).map((k) => [k, over[k as keyof typeof SLO_INSTANT] ?? absent])) as Record<keyof typeof SLO_INSTANT, InstantResult>;
const rng = Object.fromEntries(Object.keys(SLO_RANGE).map((k) => [k, { state: "absent" } as RangeResult])) as Record<keyof typeof SLO_RANGE, RangeResult>;
const P = { probe_id: "p1", model_alias: "m", engine: "vllm", workload: "chat-short", probed_target_id: "t1" };

describe("buildSloView", () => {
  it("keeps absence as null for a configured probe without attempts", () => {
    const v = buildSloView(inst({ probes: one(P, 300) }), rng, 0);
    if (v.state !== "ok") throw new Error();
    expect(v.probes[0]).toMatchObject({ id: "p1", intervalSeconds: 300, sli: { h1: null, d1: null, d7: null }, budgetRemaining: null, results1d: {} });
    expect(probeHealth(v.probes[0])).toBe("no_data");
  });

  it("maps values per probe and drops zero result counts", () => {
    const v = buildSloView(inst({
      probes: one(P, 300), sli7d: one({ probe_id: "p1" }, 0.995), budget: one({ probe_id: "p1" }, 0.5),
      results1d: { state: "ok", series: [{ labels: { probe_id: "p1", result: "success" }, value: 288 }, { labels: { probe_id: "p1", result: "timeout" }, value: 0 }] },
      alerts: one({ probe_id: "p1", alertname: "FirstContentDegraded", severity: "warning" }, 1),
    }), rng, 0);
    if (v.state !== "ok") throw new Error();
    expect(v.probes[0].sli.d7).toBe(0.995);
    expect(v.probes[0].results1d).toEqual({ success: 288 });
    expect(probeHealth(v.probes[0])).toBe("at_risk");
  });

  it("is breached when the budget is gone and surfaces query errors", () => {
    const v = buildSloView(inst({ probes: one(P, 300), sli7d: one({ probe_id: "p1" }, 0.9), budget: one({ probe_id: "p1" }, -2) }), rng, 0);
    if (v.state !== "ok") throw new Error();
    expect(probeHealth(v.probes[0])).toBe("breached");
    expect(buildSloView(inst({ probes: { state: "error", message: "prometheus 503" } }), rng, 0)).toEqual({ state: "error", message: "prometheus 503" });
  });
});
