SHELL := /bin/bash
CONFIG ?= config/demo-p1.yaml
ENV_NAME ?= demo
BUILD := build/$(ENV_NAME)
SCENARIO ?= healthy
PROM_IMAGE := prom/prometheus:v3.5.0@sha256:63805ebb8d2b3920190daf1cb14a60871b16fd38bed42b857a3182bc621f4996
PROMTOOL := docker run --rm --user $$(id -u):$$(id -g) -v $(CURDIR):/repo -w /repo --entrypoint promtool $(PROM_IMAGE)
COMPOSE := docker compose --env-file build/demo/compose.env
export INFERENCEOPS_FIXTURE_PORT ?= 18080
export INFERENCEOPS_PROMETHEUS_PORT ?= 19090
export INFERENCEOPS_ALERTMANAGER_PORT ?= 19093
export INFERENCEOPS_GRAFANA_PORT ?= 13000
export INFERENCEOPS_CONSOLE_PORT ?= 13001

.PHONY: help bootstrap lint validate render render-check dashboards dashboards-check \
        check-config test test-py test-rules demo-up demo-scenario demo-status demo-down \
        demo-clean test-integration ci console-bundle

console-bundle: ## build the web console (standalone) into build/console.tgz
	cd web && npm ci && NEXT_TELEMETRY_DISABLED=1 npm run build
	rm -rf build/console && mkdir -p build/console/.next
	cp -R web/.next/standalone/. build/console/
	cp -R web/.next/static build/console/.next/static
	if [ -d web/public ]; then cp -R web/public build/console/public; fi
	find build/console -maxdepth 1 -name '.env*' -delete
	tar -C build/console -czf build/console.tgz .
	@echo "build/console.tgz ($$(du -h build/console.tgz | cut -f1))"

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  %-18s %s\n",$$1,$$2}'

bootstrap: ## install pinned Python deps (uv) and pull pinned images
	uv sync --frozen
	docker pull -q $(PROM_IMAGE)

lint: ## ruff
	uv run ruff check src tests

validate: ## validate inventory + contracts offline
	uv run inferenceops validate --config $(CONFIG)

render: validate ## render Prometheus config + inventory rules into build/<env>
	uv run inferenceops render --config $(CONFIG) --output $(BUILD) --diff

render-check: ## fail if build/<env> is stale
	uv run inferenceops render --config $(CONFIG) --output $(BUILD) --check

dashboards: ## regenerate Grafana dashboard JSON
	uv run inferenceops dashboards

dashboards-check:
	uv run inferenceops dashboards --check

check-config: render ## promtool check config + rules
	$(PROMTOOL) check rules monitoring/rules/*.yml monitoring/alerts/*.yml $(BUILD)/generated/*.yml
	$(PROMTOOL) check config --syntax-only $(BUILD)/prometheus.yml

test-py: ## pytest (offline) + benchmark schema check
	uv run pytest -q
	uv run inferenceops bench schema --check

test-rules: render ## promtool unit tests for rules and alerts
	uv run inferenceops render --config config/demo.yaml --output build/p0
	$(PROMTOOL) test rules tests/rules/*.test.yml

test: lint test-py dashboards-check check-config test-rules ## all offline tests

demo-up: render ## start the CPU demo (fixtures, Prometheus, Alertmanager, console, Grafana)
	$(COMPOSE) up -d --build --wait
	@echo "Console      http://127.0.0.1:$(INFERENCEOPS_CONSOLE_PORT)  (demo login: demo / demo)"
	@echo "Grafana      http://127.0.0.1:$(INFERENCEOPS_GRAFANA_PORT)  (anonymous viewer; admin/admin)"
	@echo "Prometheus   http://127.0.0.1:$(INFERENCEOPS_PROMETHEUS_PORT)"
	@echo "Alertmanager http://127.0.0.1:$(INFERENCEOPS_ALERTMANAGER_PORT)"
	@echo "Fixtures     http://127.0.0.1:$(INFERENCEOPS_FIXTURE_PORT)/control/state"

demo-scenario: ## switch fixture scenario: make demo-scenario SCENARIO=queue_pressure [INSTANCE=01]
	uv run inferenceops demo scenario $(SCENARIO) $(if $(INSTANCE),--instance $(INSTANCE)) --url http://127.0.0.1:$(INFERENCEOPS_FIXTURE_PORT)

demo-status:
	@curl -fsS http://127.0.0.1:$(INFERENCEOPS_FIXTURE_PORT)/control/state; $(COMPOSE) ps

test-integration: ## smoke tests against the running demo
	uv run pytest -q -m integration tests/integration

demo-down: ## stop the demo (keeps Prometheus volume)
	$(COMPOSE) down

demo-clean: ## stop the demo and delete its data volume
	$(COMPOSE) down -v

ci: test demo-up test-integration demo-clean
