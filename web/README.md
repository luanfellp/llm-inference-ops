# InferenceOps Console (web)

Real-time web console for LLM inference serving, replacing Grafana as the interface (ADR-020).
Next.js (App Router) full stack. **Prometheus stays the only data source**; the console never stores
metrics and never sends PromQL from the browser.

## Architecture

```
browser ──(Basic auth)──> Next.js proxy.ts ──> pages + /api/*
                                                 │  closed query catalog (src/lib/queries.ts)
                                                 ▼
                                   Prometheus HTTP API (credentials server-side only)
```

- `/api/stream` — Server-Sent Events: one full snapshot every 15 s (scrape interval).
- `/api/snapshot` — the same snapshot once (JSON).
- `/api/series?id=…&window=1h|6h|24h` — chart series from an allowlisted catalog. Each chart bucket
  is aggregated (`avg/min/max_over_time`) so short events are never skipped between steps.
- Results are explicit: `ok`, `absent` (no data — rendered hatched, never as 0) or `error`.
- One `source_kind` per view (default `native`); synthetic and production data never mix.
- Charts break lines where samples are missing (no line is drawn through absent data); sparse
  series show markers so an isolated measurement stays visible.

## Pages

- **Overview** (`/`): throughput, tokens, services, queue, per-model share, 8-GPU grid, alerts.
- **Engines** (`/engines`): per service — throughput, running/waiting, TTFT/ITL/TPOT p50/p95/p99,
  KV and prefix cache, completions by finish reason, preemptions. Panels the engine profile does not
  expose say so (with the profile's own limitation text) instead of showing an empty chart.
- **OpenAI** (`/openai`): usage and costs per API key from the OpenAI organization Admin API
  (ADR-021): cost per day, requests and tokens per key, models per key, last use, idle keys,
  cost not attributed to a key. Cached 5 minutes server-side; the admin key never reaches the browser.
- **GPUs** (`/gpus`): per-GPU VRAM, utilization, temperature, power and XID history (1h to 7d), plus
  *Allocation now*: free, serving, declared-use or undeclared memory per GPU (ADR-026).
- **Costs** (`/costs`): local cost per 1M tokens (measured GPU energy x declared tariff) against the
  effective OpenAI price over the same days (ADR-023).
- **SLO** (`/slo`): client-side probe first-content SLO, error budget and burn rate (ADR-024).
- **Benchmarks** (`/benchmarks`): imported AIPerf runs, curve per concurrency, capacity bracket and
  run comparison (ADR-025).

## Configuration (environment)

| Variable | Purpose |
|---|---|
| `PROMETHEUS_URL` | e.g. `http://127.0.0.1:9091` (required) |
| `PROMETHEUS_USERNAME` / `PROMETHEUS_PASSWORD` | Prometheus basic auth, if enabled |
| `CONSOLE_USERNAME` / `CONSOLE_PASSWORD_SHA256` | Console login; **without them every request is refused** |
| `CONSOLE_AUTH_DISABLED=1` | Local development only (ignored when `NODE_ENV=production`) |
| `CONSOLE_STREAM_INTERVAL_MS` | SSE interval (default 15000) |
| `OPENAI_ADMIN_KEY` | Optional. OpenAI **Admin** API key for the OpenAI page (usage and costs per API key). Without it the page says "not configured" |
| `OPENAI_MONTHLY_BUDGET` | Optional. Monthly OpenAI budget (number). Enables the budget card and the `/api/metrics` export for budget alerts (ADR-022) |
| `OPENAI_BUDGET_CURRENCY` | Optional, default `usd`. ISO-4217 currency of the budget |
| `LOCAL_ENERGY_PRICE_PER_KWH` | Optional. Energy tariff per kWh for the Costs page (ADR-023) |
| `LOCAL_ENERGY_OVERHEAD` | Optional, default `1` (GPU boards only). Multiplier for CPU, cooling and PSU losses, e.g. `1.4` |
| `LOCAL_FIXED_MONTHLY_COST` | Optional. Hardware amortization + hosting per month, prorated to the covered time |
| `LOCAL_COST_CURRENCY` | Optional, default `usd`. Must match the OpenAI currency to be compared |
| `BENCHMARK_RESULTS_DIR` | Optional. Directory with `BenchmarkRun` JSON files from `inferenceops bench import` (ADR-025). Without it the Benchmarks page says "not configured" |

Generate the password hash: `printf '%s' 'your-password' | sha256sum`.

## Develop

```bash
cd web && npm ci && npm test && npm run lint
```

```bash
npm run build && PROMETHEUS_URL=http://127.0.0.1:19090 CONSOLE_USERNAME=me CONSOLE_PASSWORD_SHA256=<hash> npx next start -p 3000
```

## Parity checklist before retiring Grafana

- [x] Executive view: throughput, tokens, services online/used, queue, per-model share (live)
- [x] Services with status and first-token latency (where the engine measures it)
- [x] GPUs: VRAM, usage, temperature, power, XID health, model bindings
- [x] Active alerts
- [x] Engine detail (llama.cpp, vLLM): latency quantiles (TTFT/ITL/TPOT), KV and prefix cache, finish reasons, preemptions
- [ ] Telemetry & compatibility matrix (capabilities per profile, scrape freshness)
- [x] GPU history charts (VRAM, utilization, temperature, power per GPU, XID timeline; 1h to 7d)
- [ ] Host operations (node exporter)
- [x] Benchmark/experiment reports (AIPerf import, capacity bracket, run comparison)
- [x] Deployment on the monitoring host (standalone Node, non-root, like `deploy/standalone`)
