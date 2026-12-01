# Runbook: probe SLO

Alerts: `ProbeFailure`, `FirstContentDegraded`, `ProbeErrorBudgetBurn`, `ProbeErrorBudgetExhausted`,
`ProbeStale` (ADR-024). Console page: **SLO**.

## What is measured

One short, artificial, OpenAI-compatible streaming chat request per probe and interval
(concurrency 1, no retries). A **good** attempt succeeds (stream reaches `[DONE]`) **and** its first
visible content arrives within the declared objective. The SLI is good / all attempts over 7 days.
This is the probe's own population: it does not represent all user traffic.

## Triage

1. Console **SLO** page: results in 24 h show *how* attempts fail.
   - `connection_error`: the engine is not listening (process down, port changed).
   - `http_error`: the engine answered with an error status (model name, overload, auth).
   - `timeout`: no bytes for `timeouts.read` or the attempt exceeded `timeouts.total`.
   - `stream_interrupted` / `stream_error`: the stream broke or reported an error mid-way.
   - `no_content`: the stream finished without visible text (e.g. a reasoning model spent all
     `max_output_tokens` thinking; check `chat_template_kwargs`).
2. Compare with the **Engines** page (queue, TTFT, KV cache) for the same model. A slow first
   content with a long queue points to saturation; with an empty queue, look at the path (network,
   proxy) or the engine itself. Do not assume a cause from one signal.
3. Runner logs (identifiers and timings only):

```bash
journalctl --user -u inferenceops-probe --since "-30min"
```

## `ProbeStale`

The runner is scraped but a probe stopped attempting: a measurement problem, not a success. Check
`systemctl --user status inferenceops-probe`. A runner that cannot be scraped at all shows up as
`MetricsScrapeFailed` for the probe target.

## Changing objectives

Objectives and targets are declared per probe in the inventory (`first_content_objective_seconds`,
`slo_target_ratio`). Re-render, then reinstall the runner (`deploy/probe/install.sh`). Revisit them
after the baseline period (PILOT-01) instead of tuning them to make alerts quiet.
