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

## Configuration (environment)

| Variable | Purpose |
|---|---|
| `PROMETHEUS_URL` | e.g. `http://127.0.0.1:9091` (required) |
| `PROMETHEUS_USERNAME` / `PROMETHEUS_PASSWORD` | Prometheus basic auth, if enabled |
| `CONSOLE_USERNAME` / `CONSOLE_PASSWORD_SHA256` | Console login; **without them every request is refused** |
| `CONSOLE_AUTH_DISABLED=1` | Local development only (ignored when `NODE_ENV=production`) |
| `CONSOLE_STREAM_INTERVAL_MS` | SSE interval (default 15000) |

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
- [ ] Engine detail (llama.cpp, vLLM): latency histograms (TTFT/ITL/TPOT), KV and prefix cache
- [ ] Telemetry & compatibility matrix (capabilities per profile, scrape freshness)
- [ ] Host operations (node exporter) and GPU history charts
- [ ] Benchmark/experiment reports
- [ ] Deployment on the monitoring host (standalone Node, non-root, like `deploy/standalone`)
