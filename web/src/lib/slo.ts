/**
 * Probe SLO view model (PROBE-01, ADR-024). Closed query catalog: the browser never sends PromQL.
 * Every number keeps its absence: a probe without attempts in a window has null, never 0 or 100%.
 */
import type { InstantResult, RangeResult } from "@/lib/prometheus";

const BY = "probe_id";
export const SLO_INSTANT = {
  probes: "max by (probe_id, model_alias, engine, workload, probed_target_id) (inferenceops_probe_interval_seconds)",
  sli1h: `max by (${BY}) (inferenceops:probe_sli_good_ratio:1h)`,
  sli1d: `max by (${BY}) (inferenceops:probe_sli_good_ratio:1d)`,
  sli7d: `max by (${BY}) (inferenceops:probe_sli_good_ratio:7d)`,
  budget: `max by (${BY}) (inferenceops:probe_error_budget_remaining_ratio)`,
  burn1h: `max by (${BY}) (inferenceops:probe_error_budget_burn:1h)`,
  burn6h: `max by (${BY}) (inferenceops:probe_error_budget_burn:6h)`,
  target: `max by (${BY}) (inferenceops:probe_slo_target_ratio)`,
  objective: `max by (${BY}) (inferenceops:probe_first_content_objective_seconds)`,
  p95: `max by (${BY}) (inferenceops:probe_first_content_seconds:p95_1h)`,
  attempts7d: `max by (${BY}) (inferenceops:probe_attempts:increase7d)`,
  consecutive: `max by (${BY}) (inferenceops_probe_consecutive_failures)`,
  lastRun: `max by (${BY}) (inferenceops_probe_last_run_timestamp_seconds)`,
  lastSuccess: `max by (${BY}) (inferenceops_probe_last_success_timestamp_seconds)`,
  results1d: `sum by (${BY}, result) (increase(inferenceops_probe_attempts_total[1d]))`,
  alerts: 'max by (probe_id, alertname, severity) (ALERTS{alertstate="firing",alertname=~"Probe.+|FirstContentDegraded"})',
} as const;
export const SLO_RANGE = {
  p95: `max by (${BY}) (inferenceops:probe_first_content_seconds:p95_1h)`,
  sli1h: `max by (${BY}) (inferenceops:probe_sli_good_ratio:1h)`,
} as const;
export const SLO_RANGE_SECONDS = 86400;
export const SLO_STEP_SECONDS = 600;

export type ProbeSlo = {
  id: string; model: string; engine: string; workload: string; target: string;
  intervalSeconds: number;
  sloTarget: number | null; objectiveSeconds: number | null;
  sli: { h1: number | null; d1: number | null; d7: number | null };
  budgetRemaining: number | null;
  burn: { h1: number | null; h6: number | null };
  p95Seconds: number | null;
  attempts7d: number | null;
  consecutiveFailures: number | null;
  lastRun: number | null; lastSuccess: number | null;
  results1d: Record<string, number>;
  alerts: { name: string; severity: string }[];
  series: { p95: [number, number][]; sli: [number, number][] };
};

export type SloView =
  | { state: "ok"; probes: ProbeSlo[]; generatedAt: number; step: number }
  | { state: "error"; message: string };

type Instant = Record<keyof typeof SLO_INSTANT, InstantResult>;
type Range = Record<keyof typeof SLO_RANGE, RangeResult>;

function perProbe(r: InstantResult): Record<string, number> {
  if (r.state !== "ok") return {};
  return Object.fromEntries(r.series.map((s) => [s.labels.probe_id ?? "", s.value]));
}

export function buildSloView(inst: Instant, range: Range, nowMs: number): SloView {
  const failed = [...Object.values(inst), ...Object.values(range)].find((r) => r.state === "error");
  if (failed?.state === "error") return { state: "error", message: failed.message };
  const m = Object.fromEntries(Object.entries(inst).map(([k, v]) => [k, perProbe(v)])) as Record<keyof Instant, Record<string, number>>;
  const get = (k: keyof Instant, id: string): number | null => (id in m[k] ? m[k][id] : null);
  const series = (k: keyof Range, id: string): [number, number][] =>
    range[k].state === "ok" ? range[k].series.find((s) => s.labels.probe_id === id)?.points ?? [] : [];
  const results = (id: string) => inst.results1d.state === "ok"
    ? Object.fromEntries(inst.results1d.series.filter((s) => s.labels.probe_id === id && s.value > 0)
      .map((s) => [s.labels.result ?? "?", s.value])) : {};
  const alerts = (id: string) => inst.alerts.state === "ok"
    ? inst.alerts.series.filter((s) => s.labels.probe_id === id).map((s) => ({ name: s.labels.alertname, severity: s.labels.severity ?? "" })) : [];
  const probes = (inst.probes.state === "ok" ? inst.probes.series : []).map((s): ProbeSlo => {
    const id = s.labels.probe_id ?? "?";
    return {
      id, model: s.labels.model_alias ?? "?", engine: s.labels.engine ?? "?", workload: s.labels.workload ?? "?",
      target: s.labels.probed_target_id ?? "", intervalSeconds: s.value,
      sloTarget: get("target", id), objectiveSeconds: get("objective", id),
      sli: { h1: get("sli1h", id), d1: get("sli1d", id), d7: get("sli7d", id) },
      budgetRemaining: get("budget", id),
      burn: { h1: get("burn1h", id), h6: get("burn6h", id) },
      p95Seconds: get("p95", id), attempts7d: get("attempts7d", id),
      consecutiveFailures: get("consecutive", id),
      lastRun: get("lastRun", id), lastSuccess: get("lastSuccess", id),
      results1d: results(id), alerts: alerts(id),
      series: { p95: series("p95", id), sli: series("sli1h", id) },
    };
  }).sort((a, b) => a.model.localeCompare(b.model) || a.id.localeCompare(b.id));
  return { state: "ok", probes, generatedAt: nowMs, step: SLO_STEP_SECONDS };
}

export type Health = "breached" | "at_risk" | "ok" | "no_data";
export function probeHealth(p: ProbeSlo): Health {
  if (p.sli.d7 === null) return "no_data";
  if (p.alerts.some((a) => a.severity === "critical") || (p.budgetRemaining !== null && p.budgetRemaining <= 0)) return "breached";
  if (p.alerts.length || (p.budgetRemaining !== null && p.budgetRemaining < 0.25)) return "at_risk";
  return "ok";
}
