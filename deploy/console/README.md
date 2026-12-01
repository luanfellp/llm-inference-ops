# Web console deployment (no root, no Docker)

Runs the Next.js console (`web/`, `output: "standalone"`) as an unprivileged user with
`systemd --user`, next to the standalone Prometheus. Node.js 24.17.0 is downloaded into the user's
prefix with a pinned checksum.

## 1. Build the bundle (on a workstation with Node 24)

```bash
make console-bundle
```

Produces `build/console.tgz` (server, static assets, public files). Builds never contact Prometheus.

## 2. Configuration on the host

Create `~/.config/inferenceops/console.env` with mode `600`:

```bash
PROMETHEUS_URL=http://127.0.0.1:9091
PROMETHEUS_USERNAME=inferenceops
PROMETHEUS_PASSWORD=...
CONSOLE_USERNAME=viewer
CONSOLE_PASSWORD_SHA256=<printf '%s' 'password' | sha256sum>
# optional: OpenAI usage and costs page (organization Admin API key)
OPENAI_ADMIN_KEY=sk-admin-...
# optional: monthly OpenAI budget for the budget card and alerts (ADR-022)
OPENAI_MONTHLY_BUDGET=500
OPENAI_BUDGET_CURRENCY=usd
```

With a budget set, `/api/metrics` (behind the same Basic auth) exports month-to-date spend and the
budget for Prometheus. Declare it in the inventory so Prometheus scrapes it every 5 minutes:

```yaml
cost_exporters:
  - id: cost-console
    host_id: monitoring-host
    metrics: {url: "http://127.0.0.1:3300/api/metrics"}
    basic_auth: {username: viewer, password_file: /home/USER/.config/inferenceops/console.password}
```

`console.password` holds the plain console password (mode `600`), read only by Prometheus.

Benchmark results (optional, ADR-025): keep `inferenceops bench import` output in a private directory
and point the console at it.

```bash
install -d -m 700 ~/.local/share/inferenceops/benchmarks
echo "BENCHMARK_RESULTS_DIR=$HOME/.local/share/inferenceops/benchmarks" >> ~/.config/inferenceops/console.env
```

The installer refuses to start without console credentials and rejects `CONSOLE_AUTH_DISABLED`.

## 3. Install

```bash
scp build/console.tgz deploy/console/install.sh USER@HOST:inferenceops-bundle/
```

```bash
ssh USER@HOST 'cd inferenceops-bundle && CONSOLE_HOST=0.0.0.0 ./install.sh console.tgz'
```

`CONSOLE_HOST` defaults to `127.0.0.1`; bind to the network only on a trusted network. The installer
checks that an unauthenticated request gets `401`. `./install.sh --rollback` restores the previous
build; `./install.sh --uninstall` removes the unit. Lingering (`sudo loginctl enable-linger USER`)
keeps it running after logout and reboot.
