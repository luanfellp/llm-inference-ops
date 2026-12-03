# InferenceOps

Observability package for LLM inference serving: **metric contracts per engine build, Prometheus
rules and alerts with tests, a real-time web console, provisioned Grafana dashboards, and a CPU-only
demo.** Engines covered today: llama.cpp (`llama-server`) and vLLM V1, both with production-observed
profiles, plus the NVIDIA DCGM Exporter for GPUs.

> **Status (2026-11-30):** P0 and P1 demo implemented and tested. Three profiles are now
> **production-observed** — `llama-cpp-b10864-v1`, `vllm-v1-0-21-0-v1` and `vllm-v1-0-33-0-v1` —
> checked against real `/metrics` expositions and kept as structure-only sanitized fixtures.
> Every number in the demo is still artificial. DCGM Exporter 4.9.0 (default counters) is
> production-observed; 4.8.4 and the demo 4.9.0 profile are synthetic. See
> [docs/compatibility.md](docs/compatibility.md).

## Why

"The model is slow" can mean queueing, prompt processing, generation, or the network path. A
dashboard that shows `0` when a scrape fails, sums duplicated workers, or labels a native gauge
as TTFT is worse than no dashboard. InferenceOps focuses on:

- **Contracts** — each native family has type, unit, scope, population, and aggregation rules
  (`contracts/`). Unsupported capabilities (e.g. TTFT on llama.cpp) are declared, not invented.
- **Absence ≠ zero** — no `or vector(0)`; "no data", "scrape failed", "not discovered" and
  "measured zero" are distinct.
- **Inventory as source of truth** — expected targets come from `config/*.yaml`, so a vanished
  target alerts even though `up` no longer exists.
- **Provenance** — `source_kind` (`native` / `synthetic` / `probe` / `benchmark`) is a
  single-select filter; synthetic and native data never sum together.

## Architecture

```mermaid
flowchart LR
  INV["config/*.yaml<br/>inventory"] --> R["inferenceops render"]
  CON["contracts/*/*.yaml"] --> R
  R --> PC["build/&lt;env&gt;/prometheus.yml<br/>+ generated rules"]
  F["fixture-server (demo)<br/>or engine /metrics<br/>(llama.cpp, vLLM, DCGM)"] -->|scrape| P["Prometheus"]
  PR["probe runner<br/>(source_kind=probe)"] -->|scrape| P
  CE["console /api/metrics<br/>(cost_exporters)"] -->|scrape| P
  PC --> P
  SR["monitoring/rules + alerts"] --> P
  P --> G["Grafana (provisioned)"]
  P --> W["Web console<br/>(Next.js, SSE)"]
  P --> A["Alertmanager"]
  A -->|notify| T["Telegram"]
  AI["AIPerf export"] --> BI["inferenceops bench import"]
  BI --> BR["BenchmarkRun JSON<br/>(outside Prometheus)"]
  BR --> W
  OA["OpenAI Admin API"] --> W
  W --> CE
```

The monitored application talks to the engine exactly as before; InferenceOps is never a proxy.

## Quickstart (no GPU, no model, no API key)

Requirements: Docker with Compose v2, GNU make, [uv](https://docs.astral.sh/uv/) ≥ 0.13, internet
on first run (images + Python packages).

```bash
make bootstrap
```

```bash
make test
```

```bash
make demo-up
```

| Service | URL |
|---|---|
| **Web console** (login demo/demo) | http://127.0.0.1:13001 |
| Grafana (anonymous viewer; admin/admin) | http://127.0.0.1:13000 |
| Prometheus | http://127.0.0.1:19090 |
| Alertmanager | http://127.0.0.1:19093 |
| Fixture control | http://127.0.0.1:18080/control/state |

Ports default to 1xxxx so they don't collide with an existing Grafana/Prometheus; override with
`INFERENCEOPS_{CONSOLE,GRAFANA,PROMETHEUS,ALERTMANAGER,FIXTURE}_PORT` (see `.env.example`).

The console opens on `source_kind=synthetic`. Overview, Engines, GPUs and Benchmarks (two synthetic
runs from `fixtures/benchmarks/`) have data; OpenAI, Costs and SLO honestly show "not configured" or
no data, because the demo has no Admin API key, no cost declarations and no probe. The demo
credentials are public and the port is bound to localhost only.

Switch scenarios (`healthy`, `idle`, `queue_pressure`, `scrape_failure`, `process_restart`,
`missing_metric`), optionally for one instance:

```bash
make demo-scenario SCENARIO=queue_pressure INSTANCE=01
```

```bash
make test-integration
```

```bash
make demo-down
```

Without make: `uv run inferenceops render --config config/demo.yaml --output build/demo`, then
`docker compose --env-file build/demo/compose.env up -d --build --wait`.

Walkthrough: [docs/demo-script.md](docs/demo-script.md).

## Interfaces

The **web console** is the product interface (ADR-020). `web/` is a real-time Next.js app that
reads Prometheus through a closed, server-side query catalog and streams updates over SSE; see
[web/README.md](web/README.md) for configuration and the parity checklist. The **Grafana
dashboards** stay as a portable package for stacks that already run Grafana: they are maintained,
but new features land in `web/` first.

## Alerts on Telegram and OpenAI budget

Alerts go through an unprivileged Alertmanager with Telegram delivery
([deploy/alertmanager/](deploy/alertmanager/README.md)); the bot token and chat id stay in mode-600
files on the host. The console can also export OpenAI month-to-date spend against a declared monthly
budget (`OPENAI_MONTHLY_BUDGET`), scraped by Prometheus as a `cost_exporters` target, with alerts at
80%, 100% and on projected overrun ([runbook](docs/runbooks/openai-budget.md)). OpenAI exposes no
remaining-balance API, so the budget is declared, never guessed.

The **Costs** page compares the cost of 1M tokens served locally (measured GPU energy x declared
tariff and overhead, plus a declared fixed monthly cost) with the effective price the organization
pays OpenAI (key-attributed cost / completion tokens from the Admin API) over the same days (ADR-023).

## Client probe and SLO

An opt-in, standard-library probe runner ([deploy/probe/](deploy/probe/README.md)) sends one bounded,
artificial streaming request per model and interval and measures first visible content, duration
and result from the client side (`source_kind="probe"`). A good event is a success whose first
content meets the declared objective, judged on the same request; the console **SLO** page and the
alerts track a 7-day SLO, error budget and burn rate ([runbook](docs/runbooks/probe-slo.md)). It
measures the probe's own population, not all users (ADR-024).

## Benchmarks and capacity

AIPerf stays the load generator. `inferenceops bench import` normalizes its exports into sanitized
`BenchmarkRun` files (no URLs, model names, prompts or logs; refused if any survive) kept outside the
repository, and the console **Benchmarks** page shows the curve per concurrency, compares runs and
reports capacity as a bracket between the last tested level within the objective and the first
that fails, never interpolated ([runbook](docs/runbooks/benchmark.md), ADR-025).

## GPU allocation

The **GPUs** page opens with *Allocation now*: for every physical GPU, whether it is free, serving
(model, engine, up, KV cache, queue), in declared use by something without metrics, or holding
memory nobody declared. The inventory is the source of truth (`gpu_bindings`, `unmanaged_usage`);
observed memory only confirms it, and `GpuMemoryWithoutBinding` fires when a GPU holds more than
1 GiB that no target explains ([runbook](docs/runbooks/gpu-allocation.md), ADR-026).

## Real deployment (standalone, no root)

Render a private inventory with `monitoring.layout: bundle` and install it on the monitoring host
as an unprivileged user with [deploy/standalone/](deploy/standalone/README.md). Dashboards select
their Prometheus through a `datasource` variable, so they can be imported into an existing Grafana
next to other Prometheus datasources.

**Executive Overview** (`executive-overview.json`) is a one-page, presentation-friendly board across
engines: output/input tokens per second, tokens served, APIs online and with traffic, GPUs
allocated per model, latency, KV/prefix cache and API status history. It keeps the same rules as
the operational boards: one `source_kind` at a time, and no zero where telemetry is missing.

## Grafana Host Operations

Open [Host Operations](http://127.0.0.1:13000/d/inferenceops-host-operations) in the local demo.
Select an environment, one source, and a host. The overview shows scrape coverage, active alerts,
GPU readings and serving metrics. A dash (—) means the panel has no data for this selection.
The demo inventory (`config/demo-p1.yaml`) includes DCGM Exporter 4.8.4 and 4.9.0 on
separate synthetic hosts. Use the host selector to compare them. It also collects two
synthetic llama.cpp replicas and a synthetic vLLM V1 endpoint. Use **GPU Fleet** for device
telemetry and bindings, and **Engine Detail (vLLM V1)** for token latency and cache behavior.
The demo scenario command supports `INSTANCE=vllm/01` and `INSTANCE=dcgm/01`.

The optional **Host resources** row reads CPU, RAM, filesystem and network from a Node Exporter
already collected by the same Prometheus datasource (UID: `prometheus`). Its scrape needs the
same `environment`, `source_kind` and `host_id` labels as the selected inventory host. Use one
Node Exporter scrape per host and source. The CPU-only demo does not export OS metrics.

## Commands

| Command | Does |
|---|---|
| `make validate` | Schema + cross-checks of the inventory and contracts (offline) |
| `make render` | Render `build/<env>/` (Prometheus config, inventory rules, retention env), prints diff |
| `make render-check` | Fail if `build/<env>/` is stale |
| `make dashboards` | Regenerate `monitoring/grafana/dashboards/*.json` |
| `make test` | ruff, pytest, dashboard freshness, `promtool check`, `promtool test rules` |
| `make test-integration` | Smoke tests against the running demo |
| `uv run inferenceops inspect-fixture FILE --profile P` | Check a `/metrics` snapshot against a contract (engine inferred from the profile id) |
| `uv run inferenceops bench import ...` | Normalize AIPerf run directories into a sanitized `BenchmarkRun` JSON ([runbook](docs/runbooks/benchmark.md)) |
| `uv run inferenceops bench schema [--check]` | Export, or verify, the `BenchmarkRun` JSON Schema in `config/schemas/` |
| `make console-bundle` | Build the web console (standalone Node) into `build/console.tgz` |
| `uv run inferenceops bench compare BASE.json CANDIDATE.json` | Regression gate between two `BenchmarkRun` files; exit 0 pass, 1 regression, 2 no verdict, 3 input error ([runbook](docs/runbooks/benchmark.md)) |

`CONFIG=config/real.yaml ENV_NAME=real make render` renders a real inventory; it never contacts
the target. Applying it to a monitoring stack is a separate, manual step.

## Observed resource use (demo)

Measured once on a WSL2 host (16 vCPU, 16 GB), idle steady state after startup:
Grafana ≈ 96 MiB, Prometheus ≈ 24 MiB, fixture server ≈ 33 MiB, Alertmanager ≈ 15 MiB
(≈ 170 MiB total, CPU < 1 %). `make demo-up` took ≈ 14 s with images already pulled.
Fixture image ≈ 177 MB. Not yet measured on a 2 vCPU / 4 GB machine.

## Repository map

- `config/` — `demo.yaml`, `demo-p1.yaml`, `real.example.yaml` (real copy is gitignored);
  `config/schemas/` holds the `BenchmarkRun` JSON Schema
- `contracts/{llama_cpp,vllm,nvidia_dcgm}/` — metric contracts per engine or exporter build
- `src/inferenceops/` — `config` (schema), `contracts` (exposition check), `render`
  (Prometheus + dashboards), `fixtures` (simulator + server), `bench` (AIPerf import, `BenchmarkRun`),
  `probe` (client-side probe runner), `cli.py`
- `web/` — Next.js console (ADR-020)
- `deploy/{standalone,alertmanager,probe}` — non-root installs; `deploy/console` and `deploy/dcgm`
  hold the console install and the DCGM counters file
- `monitoring/` — recording rules, alerts, Alertmanager, Grafana provisioning + dashboards
- `tests/` — pytest, `tests/rules/*.test.yml` (promtool), `tests/integration/`
- `docs/` — environment discovery, compatibility, runbooks, ADRs, demo script
- `TASKS.md` — backlog status with evidence

## Limitations

- The demo runs on synthetic data only. Observed profiles cover the listed engine versions, not others.
- No server TTFT/TPOT/KV cache for llama.cpp (not exposed by the engine). The client-side probe
  measures only its own population (one artificial request per model and interval), not all users.
- DCGM Exporter 4.9.0 with default counters is production-observed (8 GPUs, no MIG; ECC, throttling
  and `PROF_SM` absent); 4.8.4 and the demo 4.9.0 profile are synthetic. See the NVML/GSP caution in
  [docs/runbooks/gpu-health.md](docs/runbooks/gpu-health.md) before deploying one.
- The Costs page compares cost per 1M tokens (input + output) without weighting token types: cached
  input, input and output are counted alike on both sides, and there is no break-even utilization yet.
- Thresholds (queue > 8 for 2 m in the demo) are examples, not tuned on a baseline.
