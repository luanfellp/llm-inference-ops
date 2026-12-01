import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import type { BenchmarkRun, BenchPoint } from "@/lib/benchtypes";
import { estimateCapacity, evaluatePoint, objectiveFor, type Objective } from "@/lib/capacity";

const FIX = path.resolve(__dirname, "../../../../fixtures/benchmarks");
const load = (name: string) => JSON.parse(readFileSync(path.join(FIX, name), "utf8")) as BenchmarkRun;
const base = load("synthetic-baseline.json");

const ttft = (seconds: number): Objective => ({ ttftP95Seconds: seconds, minTpsPerUserP5: null, maxErrorRatePct: 0, source: "run" });
function withPoints(run: BenchmarkRun, edit: (p: BenchPoint) => BenchPoint): BenchmarkRun {
  return { ...run, points: run.points.map(edit) };
}

describe("estimateCapacity", () => {
  it("brackets the limit between the last passing and the first failing level", () => {
    // fixture ttft p95 ms per level: 120, 150, 260, 640, 1900
    const c = estimateCapacity(base, ttft(1.0));
    expect(c).toMatchObject({ state: "bracket", maxOk: 8, firstFail: 16 });
    expect(c.levels.map((l) => l.status)).toEqual(["pass", "pass", "pass", "pass", "fail"]);
  });

  it("reports all_pass and none_pass without inventing a limit", () => {
    expect(estimateCapacity(base, ttft(5))).toMatchObject({ state: "all_pass", maxOk: 16, firstFail: null });
    expect(estimateCapacity(base, ttft(0.05))).toMatchObject({ state: "none_pass", maxOk: null, firstFail: 1 });
  });

  it("is inconclusive when a level passes after a failure", () => {
    const run = withPoints(base, (p) => p.concurrency === 4
      ? { ...p, metrics: { ...p.metrics, time_to_first_token: { ...p.metrics.time_to_first_token!, p95: 5000 } } } : p);
    expect(estimateCapacity(run, ttft(1.0)).state).toBe("inconclusive");
  });

  it("fails a level with errors even when latency is good", () => {
    const run = withPoints(base, (p) => p.concurrency >= 2 ? { ...p, scalars: { ...p.scalars, request_error_rate: 1.5 } } : p);
    expect(estimateCapacity(run, ttft(5))).toMatchObject({ state: "bracket", maxOk: 1, firstFail: 2 });
  });

  it("does not evaluate p95 on tiny samples or under-driven levels", () => {
    const small = withPoints(base, (p) => p.concurrency === 4
      ? { ...p, metrics: { ...p.metrics, time_to_first_token: { ...p.metrics.time_to_first_token!, count: 10 } } } : p);
    const c = estimateCapacity(small, ttft(1.0));
    expect(c.levels[2]).toMatchObject({ status: "insufficient", reasons: ["small_sample"] });
    expect(c.state).toBe("insufficient");
    const low = withPoints(base, (p) => p.concurrency === 8 ? { ...p, effective_concurrency: { ...p.effective_concurrency!, avg: 5 } } : p);
    expect(estimateCapacity(low, ttft(1.0)).levels[3].reasons).toContain("low_effective_concurrency");
  });

  it("uses the worst trial of a level", () => {
    const extra = { ...base.points[3], trial: 1, metrics: { ...base.points[3].metrics,
      time_to_first_token: { ...base.points[3].metrics.time_to_first_token!, p95: 9000 } } };
    const run = { ...base, points: [...base.points.slice(0, 4), extra, base.points[4]] };
    expect(estimateCapacity(run, ttft(1.0))).toMatchObject({ state: "bracket", maxOk: 4, firstFail: 8 });
  });

  it("needs an objective and treats a missing per-user p5 as insufficient", () => {
    const none = objectiveFor({ ...base, objectives: null }, null);
    expect(estimateCapacity({ ...base, objectives: null }, none).state).toBe("no_objective");
    const p = { ...base.points[0], metrics: { ...base.points[0].metrics, output_token_throughput_per_user: undefined } };
    expect(evaluatePoint(p, { ttftP95Seconds: null, minTpsPerUserP5: 10, maxErrorRatePct: 0, source: "run" }).status).toBe("insufficient");
  });

  it("prefers the run objective and falls back to the probe objective", () => {
    expect(objectiveFor(base, 3).source).toBe("run");
    expect(objectiveFor({ ...base, objectives: null }, 3)).toMatchObject({ source: "probe", ttftP95Seconds: 3 });
  });
});
