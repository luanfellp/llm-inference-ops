# Synthetic vLLM V1 Fixtures

- Provenance: **synthetic** (generated deterministically by `VllmSimulator`, no real server data).
- Upstream reference: `vllm` tag `v0.11.2` (commit `275de34170654274616082721348b7edd9741d32`, `vllm/v1/metrics/loggers.py`).
- Positive: `healthy.prom`.
- Negative cases:
  - `v0_legacy_names.prom`: deprecated V0 / pre-0.11 names (`gpu_cache_usage_perc`, `time_per_output_token_seconds`, `gpu_prefix_cache_*`).
  - `missing_inf_bucket.prom`: TTFT histogram missing `le="+Inf"`.
  - `incomplete_histogram.prom`: TTFT histogram missing `_count`.
  - `non_monotonic_buckets.prom`: cumulative bucket count decreases (`le="0.5" < le="0.25"`).
  - `bucket_boundary_drift.prom`: TTFT bucket boundary `0.25` mutated to `0.3`.
  - `duplicate_worker_series.prom`: duplicate sample with identical label set.
