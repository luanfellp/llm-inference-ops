# CLAUDE.md — InferenceOps

Observability and inference-performance tooling for LLM serving (llama.cpp and vLLM V1, plus DCGM for GPUs).
Full specification: `INFERENCEOPS_SPEC.md` (if absent, ask the maintainer). Task status: `TASKS.md`.

**This repository is public.** Never commit anything identifying a real environment or employer:
hostnames, IPs, hardware inventory, model names in use, company names, sanitized-but-unauthorized
snapshots. Real data lives in gitignored files (`config/real.yaml`, `docs/*.private.md`).

## Non-negotiable rules

- Never invent versions, compatibility, performance numbers, or test results. Unknown stays unknown.
- Absence of data is never zero: no `or vector(0)`, no fake defaults in panels.
- Keep native, synthetic, probe and benchmark data distinguishable (`source_kind` label).
- Do not contact, load, restart or benchmark any real server unless a task explicitly authorizes it.
- No gateway, frontend, Kubernetes, or extra database without a demonstrated requirement.
- No prompts, responses, request IDs or credentials in labels or logs.
- `rate()` before `sum()`; never `rate()` a gauge that is already a rate.

## Layout

- `config/` inventories (`demo.yaml` public, `real.yaml` gitignored) and JSON Schema.
- `contracts/<engine>/<profile>.yaml` metric contracts per engine build.
- `src/inferenceops/` small Python tooling: `config` (validation), `contracts` (fixture check),
  `render` (Prometheus config, generated rules, dashboards), `fixtures` (synthetic metrics server).
- `monitoring/` static Prometheus rules/alerts, Alertmanager, Grafana provisioning + dashboards.
- `tests/` pytest (`tests/`), promtool rule tests (`tests/rules/`), integration (`tests/integration/`).
- `build/` rendered output (gitignored). Never hand-edit.

## Commands

- `make bootstrap` · `make validate` · `make render` · `make test` (pytest + promtool)
- `make demo-up` · `make demo-scenario SCENARIO=queue_pressure` · `make test-integration` · `make demo-down`
- Dashboards are generated: edit `src/inferenceops/render/dashboards.py`, then `make dashboards`.

## Progress

After each increment update `TASKS.md` (state, files, commands run, observed result, limitations, next step).
A task is only "concluída" when verified, not when code is written.
