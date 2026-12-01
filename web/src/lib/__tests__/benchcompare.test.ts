import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { compareRuns, comparability } from "@/lib/benchcompare";
import type { BenchmarkRun } from "@/lib/benchtypes";

const FIX = path.resolve(__dirname, "../../../../fixtures/benchmarks");
const load = (name: string) => JSON.parse(readFileSync(path.join(FIX, name), "utf8")) as BenchmarkRun;
const base = load("synthetic-baseline.json");
const cand = load("synthetic-candidate.json");

describe("compareRuns", () => {
  it("flags regressions on common levels of comparable runs", () => {
    const c = compareRuns(base, cand);
    expect(c.kind).toBe("regression");
    expect(c.levels).toEqual([1, 2, 4, 8, 16]);
    const ttft8 = c.deltas.find((d) => d.concurrency === 8 && d.metric === "ttft_p95")!;
    expect(ttft8).toMatchObject({ worse: true, flagged: true, noiseEstimate: false });
    expect(ttft8.deltaPct).toBeCloseTo((1300 - 640) / 640 * 100);
    const ttft1 = c.deltas.find((d) => d.concurrency === 1 && d.metric === "ttft_p95")!;
    expect(ttft1.flagged).toBe(false); // +4%: below the threshold
  });

  it("blocks different workloads and turns different hardware into an environment comparison", () => {
    const other = { ...cand, workload: { ...cand.workload, fingerprint: "0".repeat(16) } };
    expect(comparability(base, other)).toMatchObject({ comparable: false, regressionAllowed: false, blocking: ["workload"] });
    const hw = { ...cand, subject: { ...cand.subject, gpu_count: 8 } };
    const c = compareRuns(base, hw);
    expect(c.kind).toBe("environments");
    expect(c.deltas.some((d) => d.flagged)).toBe(false);
  });

  it("any new error is a regression; disjoint levels compare nothing", () => {
    const errs = { ...cand, points: cand.points.map((p) => ({ ...p, scalars: { ...p.scalars, request_error_rate: 0.5 } })) };
    expect(compareRuns(base, errs).deltas.filter((d) => d.metric === "error_rate").every((d) => d.flagged)).toBe(true);
    const disjoint = { ...cand, points: cand.points.map((p) => ({ ...p, concurrency: p.concurrency + 100 })) };
    expect(compareRuns(base, disjoint).levels).toEqual([]);
  });

  it("with 3+ trials on both sides, overlapping ranges are not flagged", () => {
    const trials = (r: BenchmarkRun, ms: number[]) => ({ ...r, points: ms.map((v, i) => ({ ...r.points[0], trial: i,
      metrics: { ...r.points[0].metrics, time_to_first_token: { ...r.points[0].metrics.time_to_first_token!, p95: v } } })) });
    const c = compareRuns(trials(base, [100, 150, 200]), trials(base, [140, 190, 240]));
    const d = c.deltas.find((x) => x.metric === "ttft_p95")!;
    expect(d).toMatchObject({ worse: true, noiseEstimate: true, flagged: false });
  });
});
