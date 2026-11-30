/**
 * Closed catalog of PromQL the console may run. The browser asks for queries by id; it can never
 * send PromQL. Same honesty rules as the generated Grafana boards: one source_kind at a time, no
 * zero-filling (a measured zero is only derived from series that exist).
 */

export const SOURCE_KINDS = ["native", "synthetic", "probe", "benchmark"] as const;
export type SourceKind = (typeof SOURCE_KINDS)[number];

export type QueryDef = {
  id: string;
  /** Template: {SK} = source_kind matcher value, {RANGE} = lookback duration. */
  promql: string;
  /** Range charts only: how each chart bucket is aggregated (default avg). */
  bucket?: "avg" | "min" | "max";
};

export type RenderOptions = { sourceKind: string; range: string };

const OUT_RATE = '{__name__=~"inferenceops:(vllm_)?output_tokens_per_second:rate1m",source_kind="{SK}"}';
const IN_RATE = '{__name__=~"inferenceops:(vllm_)?prompt(_processed)?_tokens_per_second:rate5m",source_kind="{SK}"}';
const IN_FLIGHT = '{__name__=~"inferenceops:(requests_active|vllm_requests_running)",source_kind="{SK}"}';
const WAITING = '{__name__=~"inferenceops:(requests_waiting|vllm_requests_waiting)",source_kind="{SK}"}';
const UP = 'up{job=~"inferenceops-.*",engine!="",source_kind="{SK}"}';
const TOKEN_COUNTERS = [
  "llamacpp:prompt_tokens_total", "llamacpp:tokens_predicted_total",
  "vllm:prompt_tokens_total", "vllm:generation_tokens_total",
];
/** increase() drops __name__; label each counter before `or` so series never collide. */
const TOKENS_INCREASE = "(" + TOKEN_COUNTERS.map(
  (n) => `label_replace(increase(${n}{source_kind="{SK}"}[{RANGE}]), "counter", "${n}", "", "")`,
).join(" or ") + ")";
const TRAFFIC = `sum by (engine_instance_id) ${TOKENS_INCREASE}`;
const GPU = (record: string) => `max by (gpu, gpu_uuid) (inferenceops:${record}{source_kind="{SK}"})`;

export const QUERIES: QueryDef[] = [
  { id: "outputTokensPerSecond", promql: `sum(${OUT_RATE})` },
  { id: "inputTokensPerSecond", promql: `sum(${IN_RATE})` },
  { id: "outputTokensByModel", promql: `sum by (model_alias) (${OUT_RATE})` },
  { id: "tokensServed", promql: `sum(${TOKENS_INCREASE})` },
  { id: "tokensByModel", promql: `sum by (model_alias) ${TOKENS_INCREASE}` },
  { id: "servicesOnline", promql: `count(${UP} == 1)` },
  { id: "servicesExpected", promql: 'count(inferenceops:target_expected{engine!="",source_kind="{SK}"})' },
  { id: "serviceStatus", promql: `max by (model_alias, engine, engine_instance_id) (${UP})` },
  { id: "servicesUsed", promql: `count(${TRAFFIC} > 0) or on() (0 * count(${TRAFFIC}))` },
  { id: "requestsInFlight", promql: `sum(${IN_FLIGHT})` },
  { id: "requestsWaiting", promql: `sum(${WAITING})` },
  { id: "ttftP95ByModel", promql: 'max by (model_alias) (inferenceops:vllm_ttft_seconds:p95{source_kind="{SK}"})' },
  { id: "kvCacheByModel", promql: 'max by (model_alias) (inferenceops:vllm_kv_cache_usage_ratio{source_kind="{SK}"})' },
  { id: "gpuMemoryUsedRatio", promql: GPU("gpu_memory_used_ratio") },
  { id: "gpuMemoryUsedBytes", promql: GPU("gpu_memory_used_bytes") },
  { id: "gpuUtilization", promql: GPU("gpu_utilization_ratio") },
  { id: "gpuTemperature", promql: GPU("gpu_temperature_celsius") },
  { id: "gpuPower", promql: GPU("gpu_power_watts") },
  { id: "gpuXidWindow", promql: GPU("gpu_xid_errors_window") },
  { id: "gpuExpected", promql: 'count(inferenceops:gpu_expected{source_kind="{SK}"})' },
  { id: "gpuBindings", promql: 'max by (gpu_uuid, model_alias) (inferenceops:gpu_binding{source_kind="{SK}"})' },
  { id: "alertsFiring", promql: 'max by (alertname, severity, target_id, gpu) (ALERTS{alertstate="firing",source_kind="{SK}"})' },
];

/** Range (time series) queries for charts. */
export const RANGE_QUERIES: QueryDef[] = [
  { id: "outputTokensByModel", promql: `sum by (model_alias) (${OUT_RATE})` },
  { id: "requestsInFlight", promql: `sum(${IN_FLIGHT})` },
  { id: "requestsWaiting", promql: `sum(${WAITING})`, bucket: "max" },
  { id: "serviceStatus", promql: `max by (model_alias) (${UP})`, bucket: "min" },
  { id: "gpuMemoryUsedRatio", promql: GPU("gpu_memory_used_ratio") },
];

const RANGE_RE = /^[1-9][0-9]{0,3}[smhd]$/;

export function renderQuery(q: QueryDef, opts: RenderOptions): string {
  if (!(SOURCE_KINDS as readonly string[]).includes(opts.sourceKind)) {
    throw new Error(`invalid source_kind: ${JSON.stringify(opts.sourceKind)}`);
  }
  if (!RANGE_RE.test(opts.range)) throw new Error(`invalid range: ${JSON.stringify(opts.range)}`);
  return q.promql.replaceAll("{SK}", opts.sourceKind).replaceAll("{RANGE}", opts.range);
}

export function findQuery(catalog: QueryDef[], id: string): QueryDef | undefined {
  return catalog.find((q) => q.id === id);
}

/**
 * Range-chart expression: aggregate the series over each step so events shorter than the step
 * (e.g. a 1m rate spike on a 24h chart with 12m steps) are never skipped between sample points.
 */
export function rangeExpr(q: QueryDef, opts: RenderOptions, stepSeconds: number): string {
  if (!Number.isInteger(stepSeconds) || stepSeconds <= 0) throw new Error(`invalid step: ${stepSeconds}`);
  return `${q.bucket ?? "avg"}_over_time((${renderQuery(q, opts)})[${stepSeconds}s:])`;
}
