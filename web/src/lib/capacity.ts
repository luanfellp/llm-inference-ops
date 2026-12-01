/**
 * Capacity from a benchmark curve (CAPACITY-01, ADR-025) without inventing numbers: each tested
 * concurrency level passes or fails the objective; the answer is a bracket between the highest
 * level that passes (with every level below it) and the first that fails. No interpolation.
 * Capacity is sustained concurrency of one target under that workload, not a number of users.
 */
import type { BenchPoint, BenchmarkRun } from "@/lib/benchtypes";

export const MIN_COUNT = 20; // below this a p95 is not evaluated
export const LOW_CONFIDENCE = 100;
export const MIN_EFFECTIVE_RATIO = 0.9;

export type Objective = {
  ttftP95Seconds: number | null;
  minTpsPerUserP5: number | null;
  maxErrorRatePct: number;
  source: "run" | "probe" | "none";
};
export type Reason = "incomplete" | "small_sample" | "low_effective_concurrency" | "errors" |
  "ttft_p95" | "tps_per_user_p5" | "missing_metric";
export type Status = "pass" | "fail" | "insufficient";
export type PointVerdict = { concurrency: number; trial: number; status: Status; reasons: Reason[]; lowConfidence: boolean };
export type LevelVerdict = { concurrency: number; status: Status; reasons: Reason[]; lowConfidence: boolean; trials: number };
export type Capacity = {
  state: "bracket" | "all_pass" | "none_pass" | "inconclusive" | "no_objective" | "insufficient";
  maxOk: number | null;
  firstFail: number | null;
  objective: Objective;
  levels: LevelVerdict[];
};

export function objectiveFor(run: BenchmarkRun, probeTtftSeconds: number | null): Objective {
  const o = run.objectives;
  if (o && (o.ttft_p95_seconds !== null || o.min_output_tokens_per_second_per_user_p5 !== null)) {
    return { ttftP95Seconds: o.ttft_p95_seconds, minTpsPerUserP5: o.min_output_tokens_per_second_per_user_p5,
      maxErrorRatePct: o.max_error_rate_pct, source: "run" };
  }
  if (probeTtftSeconds !== null) return { ttftP95Seconds: probeTtftSeconds, minTpsPerUserP5: null, maxErrorRatePct: 0, source: "probe" };
  return { ttftP95Seconds: null, minTpsPerUserP5: null, maxErrorRatePct: 0, source: "none" };
}

export function evaluatePoint(p: BenchPoint, o: Objective): PointVerdict {
  const insufficient: Reason[] = [];
  const failed: Reason[] = [];
  const ttft = p.metrics.time_to_first_token;
  const count = ttft?.count ?? null;
  if (!p.complete || p.cancelled || p.partial) insufficient.push("incomplete");
  if (count === null || count < MIN_COUNT) insufficient.push("small_sample");
  const ec = p.effective_concurrency?.avg ?? null;
  if (ec !== null && ec < MIN_EFFECTIVE_RATIO * p.concurrency) insufficient.push("low_effective_concurrency");
  const errRate = p.scalars.request_error_rate ?? null;
  if (errRate === null) insufficient.push("missing_metric");
  else if (errRate > o.maxErrorRatePct) failed.push("errors");
  if (o.ttftP95Seconds !== null) {
    if (ttft?.p95 == null) insufficient.push("missing_metric");
    else if (ttft.p95 / 1000 > o.ttftP95Seconds) failed.push("ttft_p95");
  }
  if (o.minTpsPerUserP5 !== null) {
    const p5 = p.metrics.output_token_throughput_per_user?.p5 ?? null;
    if (p5 === null) insufficient.push("missing_metric");
    else if (p5 < o.minTpsPerUserP5) failed.push("tps_per_user_p5");
  }
  const lowConfidence = count !== null && count < LOW_CONFIDENCE;
  // Errors are a measured fact even on a small sample; a latency percentile on too few samples is not.
  const status: Status = insufficient.includes("incomplete") ? "insufficient"
    : failed.includes("errors") ? "fail"
      : insufficient.length ? "insufficient"
        : failed.length ? "fail" : "pass";
  return { concurrency: p.concurrency, trial: p.trial, status, reasons: [...new Set([...failed, ...insufficient])], lowConfidence };
}

export function estimateCapacity(run: BenchmarkRun, o: Objective): Capacity {
  const byLevel = new Map<number, PointVerdict[]>();
  for (const p of run.points) {
    const v = evaluatePoint(p, o);
    byLevel.set(p.concurrency, [...(byLevel.get(p.concurrency) ?? []), v]);
  }
  const levels: LevelVerdict[] = [...byLevel.entries()].sort(([a], [b]) => a - b).map(([c, vs]) => ({
    concurrency: c,
    // worst case across trials: any fail fails the level; otherwise any insufficient
    status: vs.some((v) => v.status === "fail") ? "fail" : vs.some((v) => v.status === "insufficient") ? "insufficient" : "pass",
    reasons: [...new Set(vs.flatMap((v) => v.reasons))],
    lowConfidence: vs.some((v) => v.lowConfidence),
    trials: vs.length,
  }));
  const base = { objective: o, levels };
  if (o.ttftP95Seconds === null && o.minTpsPerUserP5 === null) return { state: "no_objective", maxOk: null, firstFail: null, ...base };
  let maxOk: number | null = null;
  for (const l of levels) {
    if (l.status !== "pass") break;
    maxOk = l.concurrency;
  }
  const firstFailIdx = levels.findIndex((l) => l.status === "fail");
  const firstFail = firstFailIdx >= 0 ? levels[firstFailIdx].concurrency : null;
  const decided = levels.filter((l) => l.status !== "insufficient").length;
  const insufficientBelow = levels.some((l, i) => l.status === "insufficient" && (firstFailIdx < 0 || i < firstFailIdx));
  if (levels[0]?.status === "fail") return { state: "none_pass", maxOk: null, firstFail, ...base };
  if (decided < 2 || insufficientBelow) return { state: "insufficient", maxOk, firstFail, ...base };
  if (firstFailIdx < 0) return { state: "all_pass", maxOk, firstFail: null, ...base };
  if (levels.slice(firstFailIdx + 1).some((l) => l.status === "pass")) return { state: "inconclusive", maxOk, firstFail, ...base };
  return { state: "bracket", maxOk, firstFail, ...base };
}
