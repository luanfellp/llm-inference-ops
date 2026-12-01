/** BenchmarkRun as written by `inferenceops bench import` (config/schemas/benchmark-run.schema.json). */

export type Stat = {
  unit: string; count: number | null;
  avg: number | null; p5: number | null; p50: number | null; p90: number | null; p95: number | null;
  p99: number | null; min: number | null; max: number | null; std: number | null;
};
export type MetricId = "time_to_first_token" | "inter_token_latency" | "request_latency" |
  "output_token_throughput_per_user" | "time_to_first_output_token";
export type ScalarId = "output_token_throughput" | "request_throughput" | "request_error_rate" |
  "completed_request_count" | "benchmark_duration";

export type BenchPoint = {
  concurrency: number; trial: number; aiperf_benchmark_id: string;
  phases: {
    warmup: { requests: number; successful: number; errors: number } | null;
    profiling: { requests: number; successful: number; errors: number; start_ns: number; end_ns: number };
  };
  complete: boolean; cancelled: boolean; partial: boolean; invalid_reasons: string[];
  effective_concurrency: { avg: number | null; p50: number | null; min: number | null; max: number | null } | null;
  duration_seconds: number | null;
  metrics: Partial<Record<MetricId, Stat>>;
  scalars: Partial<Record<ScalarId, number | null>>;
  errors: { code: number | null; type: string | null; count: number }[];
};

export type BenchmarkRun = {
  schema_version: "1.0";
  run_id: string;
  source_kind: "benchmark" | "synthetic";
  imported_at: string;
  label: string | null;
  subject: {
    target_id: string; engine: string; engine_revision: string; compatibility_profile: string;
    model_alias: string; quantization: string | null; gpu_count: number;
    gpu_relation: "exclusive" | "shared" | "mixed" | "none"; hardware_class: string | null;
  };
  boundary: {
    measured_from: "same_host" | "remote_host"; endpoint_type: string; streaming: boolean;
    ttft_metric: "time_to_first_token"; prefix_cache: "enabled" | "disabled" | "unknown";
    cache_isolation: "fresh_seed_per_level" | "same_seed" | "server_restarted" | "unknown";
  };
  workload: {
    name: string; dataset_type: string; isl_mean: number | null; isl_stddev: number | null;
    osl_mean: number | null; osl_stddev: number | null; ignore_eos: boolean | null;
    random_seed: number | null; fingerprint: string;
  };
  tool: { name: "aiperf"; version: string; export_schema_version: string };
  objectives: { ttft_p95_seconds: number | null; min_output_tokens_per_second_per_user_p5: number | null; max_error_rate_pct: number } | null;
  points: BenchPoint[];
};

export type RunSummary = {
  run_id: string; source_kind: string; label: string | null; target_id: string; engine: string;
  engine_revision: string; model_alias: string; workload: string; started_at: string;
  levels: number[]; tool: string;
};

const isObj = (x: unknown): x is Record<string, unknown> => typeof x === "object" && x !== null && !Array.isArray(x);

/** Runtime guard for files read from disk: shape only, the Python side validated the content. */
export function isBenchmarkRun(x: unknown): x is BenchmarkRun {
  if (!isObj(x) || x.schema_version !== "1.0" || typeof x.run_id !== "string") return false;
  if (x.source_kind !== "benchmark" && x.source_kind !== "synthetic") return false;
  for (const k of ["subject", "boundary", "workload", "tool"]) if (!isObj(x[k])) return false;
  if (!Array.isArray(x.points) || x.points.length === 0) return false;
  return x.points.every((p) => isObj(p) && typeof p.concurrency === "number" && isObj(p.metrics)
    && isObj(p.scalars) && isObj(p.phases) && isObj((p.phases as Record<string, unknown>).profiling));
}

export function summarize(run: BenchmarkRun): RunSummary {
  const start = Math.min(...run.points.map((p) => p.phases.profiling.start_ns));
  return {
    run_id: run.run_id, source_kind: run.source_kind, label: run.label,
    target_id: run.subject.target_id, engine: run.subject.engine, engine_revision: run.subject.engine_revision,
    model_alias: run.subject.model_alias, workload: run.workload.name,
    started_at: new Date(start / 1e6).toISOString(),
    levels: [...new Set(run.points.map((p) => p.concurrency))].sort((a, b) => a - b),
    tool: `${run.tool.name} ${run.tool.version}`,
  };
}
