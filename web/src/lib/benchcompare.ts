/**
 * Comparing two benchmark runs (ADR-025). Only comparable runs get regression flags: same workload
 * fingerprint, endpoint, streaming and client side. Different hardware becomes an environment
 * comparison. With fewer than 3 trials per level the threshold is a convention, not significance.
 */
import type { BenchPoint, BenchmarkRun } from "@/lib/benchtypes";

export const DEFAULT_THRESHOLD_PCT = 10;
export type CompareMetric = "output_token_throughput" | "tps_per_user_p50" | "tps_per_user_p5" | "ttft_p95" | "itl_p95" | "error_rate";
const HIGHER_IS_BETTER: Record<CompareMetric, boolean> = {
  output_token_throughput: true, tps_per_user_p50: true, tps_per_user_p5: true, ttft_p95: false, itl_p95: false, error_rate: false,
};
export const COMPARE_METRICS = Object.keys(HIGHER_IS_BETTER) as CompareMetric[];

export type Comparability = { comparable: boolean; regressionAllowed: boolean; blocking: string[]; warnings: string[] };
export type Delta = {
  concurrency: number; metric: CompareMetric; base: number | null; cand: number | null;
  deltaPct: number | null; worse: boolean; flagged: boolean; noiseEstimate: boolean;
};
export type Comparison = { comparability: Comparability; levels: number[]; deltas: Delta[]; kind: "regression" | "engines" | "environments" };

export function comparability(a: BenchmarkRun, b: BenchmarkRun): Comparability {
  const blocking: string[] = [];
  const warnings: string[] = [];
  if (a.workload.fingerprint !== b.workload.fingerprint) blocking.push("workload");
  if (a.boundary.endpoint_type !== b.boundary.endpoint_type || a.boundary.streaming !== b.boundary.streaming) blocking.push("endpoint");
  if (a.boundary.ttft_metric !== b.boundary.ttft_metric) blocking.push("ttft_metric");
  if (a.boundary.measured_from !== b.boundary.measured_from) blocking.push("client_side");
  if (a.tool.version !== b.tool.version) warnings.push("tool_version");
  const hardware = a.subject.gpu_count !== b.subject.gpu_count || a.subject.hardware_class !== b.subject.hardware_class;
  if (hardware) warnings.push("hardware");
  if (a.boundary.prefix_cache !== b.boundary.prefix_cache || a.boundary.prefix_cache === "unknown" || b.boundary.prefix_cache === "unknown") warnings.push("prefix_cache");
  return { comparable: blocking.length === 0, regressionAllowed: blocking.length === 0 && !hardware, blocking, warnings };
}

function value(p: BenchPoint, m: CompareMetric): number | null {
  switch (m) {
    case "output_token_throughput": return p.scalars.output_token_throughput ?? null;
    case "tps_per_user_p50": return p.metrics.output_token_throughput_per_user?.p50 ?? null;
    case "tps_per_user_p5": return p.metrics.output_token_throughput_per_user?.p5 ?? null;
    case "ttft_p95": return p.metrics.time_to_first_token?.p95 ?? null;
    case "itl_p95": return p.metrics.inter_token_latency?.p95 ?? null;
    case "error_rate": return p.scalars.request_error_rate ?? null;
  }
}

const mean = (xs: number[]) => xs.reduce((s, x) => s + x, 0) / xs.length;

export function compareRuns(base: BenchmarkRun, cand: BenchmarkRun, thresholdPct = DEFAULT_THRESHOLD_PCT): Comparison {
  const c = comparability(base, cand);
  const sameSubject = base.subject.engine === cand.subject.engine && base.subject.model_alias === cand.subject.model_alias;
  const kind = !c.regressionAllowed ? "environments" : sameSubject ? "regression" : "engines";
  const levelsOf = (r: BenchmarkRun) => new Set(r.points.map((p) => p.concurrency));
  const candLevels = levelsOf(cand);
  const levels = [...levelsOf(base)].filter((l) => candLevels.has(l)).sort((x, y) => x - y);
  const deltas: Delta[] = [];
  for (const level of levels) {
    for (const m of COMPARE_METRICS) {
      const bv = base.points.filter((p) => p.concurrency === level).map((p) => value(p, m)).filter((v): v is number => v !== null);
      const cv = cand.points.filter((p) => p.concurrency === level).map((p) => value(p, m)).filter((v): v is number => v !== null);
      if (!bv.length || !cv.length) {
        deltas.push({ concurrency: level, metric: m, base: bv.length ? mean(bv) : null, cand: cv.length ? mean(cv) : null,
          deltaPct: null, worse: false, flagged: false, noiseEstimate: false });
        continue;
      }
      const b = mean(bv), x = mean(cv);
      const deltaPct = b === 0 ? (x === 0 ? 0 : null) : ((x - b) / Math.abs(b)) * 100;
      const hib = HIGHER_IS_BETTER[m];
      const worse = m === "error_rate" ? x > b : hib ? x < b : x > b;
      const beyond = m === "error_rate" ? x > b : deltaPct !== null && Math.abs(deltaPct) > thresholdPct;
      const noiseEstimate = bv.length >= 3 && cv.length >= 3;
      const separated = !noiseEstimate || (hib ? Math.max(...cv) < Math.min(...bv) : Math.min(...cv) > Math.max(...bv));
      deltas.push({ concurrency: level, metric: m, base: b, cand: x, deltaPct, worse,
        flagged: kind === "regression" && worse && beyond && separated, noiseEstimate });
    }
  }
  return { comparability: c, levels, deltas, kind };
}
