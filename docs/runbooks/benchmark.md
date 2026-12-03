# Runbook: benchmarks and capacity

Console page: **Benchmarks** (ADR-025). AIPerf generates the load; InferenceOps imports and reports.

## Before running a benchmark

A benchmark sends real load. Run it only with explicit authorization, in an agreed window, against
a dedicated instance or with the service owners aware of the impact. Nothing in CI runs benchmarks.

For results that can be compared and trusted:

- At least **100 requests per concurrency level** (p95 on fewer is marked low confidence; below 20
  it is not evaluated).
- A **different random seed per level**, or prefix cache disabled, or a server restart between
  levels. Reusing prompts lets later levels hit cached prefixes and look faster than they are.
- A warmup phase (AIPerf keeps it separate; the importer never mixes it into the results).
- Levels fine enough around the expected limit (e.g. 8, 10, 12, 14, 16 instead of 8, 16).

## Import

One AIPerf output directory per concurrency level, all with the same workload:

```bash
uv run inferenceops bench import --config config/real.yaml --target <target_id> \
  --engine-revision <version> --workload isl512-osl256 --measured-from same_host \
  --prefix-cache unknown --cache-isolation same_seed \
  [--gpu-count 1] [--ttft-p95-objective 2.0] [--label "..."] \
  --out artifacts/benchmarks <run-dir-c1> <run-dir-c2> ...
```

- Engine version and GPU count describe the **measured instance**; the import fails if the version
  differs from the inventory unless `--allow-revision-mismatch`.
- Incomplete, cancelled or partial levels are refused unless `--allow-partial` (then not evaluated).
- URLs, the CLI command, model and tokenizer names, prompts and error messages are dropped; the
  import refuses to write if any URL or IP address survives.
- Re-importing the same directories is a no-op.

Copy the resulting JSON to the console host's `BENCHMARK_RESULTS_DIR` (mode 700 directory, 600 files).

## Reading the results

- **Capacity** is a bracket: "meets the objective up to c = A (tested), fails at c = B". The real
  limit is between A and B and was not measured. It is sustained concurrency of one target under that
  workload, not a number of users.
- The objective comes from the run (`--ttft-p95-objective`, `--min-tps-per-user-p5`) or, with a
  warning, from the probe objective of the same model: the probe measures a short chat, the
  benchmark usually a longer workload, so treat that verdict as indicative.
- **Comparison** flags regressions only between comparable runs (same workload, endpoint, client
  side and hardware) of the same model and engine. Engines or environments that differ show deltas
  without a regression label. With one run per level the 10% threshold is a convention, not
  statistical significance.

## Regression gate in CI

`inferenceops bench compare` applies the console's comparison rules (same comparability checks, per-level
mean over trials, same flag logic) to two `BenchmarkRun` files, so the CLI and the **Benchmarks** page
never disagree. It reads files only; it never runs a benchmark.

```bash
uv run inferenceops bench compare baseline.json candidate.json [--threshold-pct 10] \
  [--metrics ttft_p95,error_rate] [--format text|json]
```

| Exit | Meaning |
|---|---|
| 0 | Comparable, no flagged regression |
| 1 | At least one flagged regression |
| 2 | No regression verdict: blocking difference (workload, endpoint, client side), different hardware, or different engine/model |
| 3 | Input error: unreadable file, schema validation failure, bad argument |

Metrics: `output_token_throughput`, `tps_per_user_p50`, `tps_per_user_p5`, `ttft_p95`, `itl_p95`,
`error_rate`. Only concurrency levels present on both sides are compared; levels on one side are listed.
A metric absent on either side is reported as "no data" (null in JSON), never as 0 or as a pass. With
fewer than 3 trials per level the threshold is a convention, not statistical significance.

Example CI step (the two files come from earlier `bench import` runs kept outside the repository; exit 1
fails the job, exit 2 means the pair cannot be judged and should be investigated, not ignored):

```yaml
- name: Benchmark regression gate
  run: |
    uv run inferenceops bench compare baseline.json candidate.json \
      --threshold-pct 10 --format json | tee compare.json
```
