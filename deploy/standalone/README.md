# Standalone Prometheus (no root, no Docker)

Runs the InferenceOps Prometheus as an unprivileged user with `systemd --user`, next to the engines
it scrapes. Use it when there is no monitoring stack you can change, or when some engine ports are
only reachable from the host itself.

## 1. Render a bundle

Set `monitoring.layout: bundle` in your private inventory. Optionally list existing Alertmanagers
in `monitoring.alertmanagers` (`host:port`); without them, alerts are evaluated and visible in
Prometheus but not routed.

```bash
uv run inferenceops render --config config/real.yaml --output build/real
```

`build/real/` is then self-contained: `prometheus.yml`, `generated/`, `rules/`, `alerts/`.

## 2. Copy and install on the monitoring host

```bash
scp -r build/real deploy/standalone/install.sh USER@HOST:inferenceops-bundle/
```

```bash
ssh USER@HOST 'cd inferenceops-bundle && INFERENCEOPS_LISTEN=0.0.0.0:9091 ./install.sh real'
```

The script downloads Prometheus 3.5.0 (checksum-verified; set `PROMETHEUS_TARBALL` for offline
hosts), validates the bundle with `promtool` before switching, keeps the previous config for
`./install.sh --rollback`, and starts `inferenceops-prometheus.service`.

`INFERENCEOPS_LISTEN` defaults to `127.0.0.1:9091`. Bind to a network address only if Grafana must
reach it, and prefer adding `~/.local/share/inferenceops/web.yml` (Prometheus
[web configuration](https://prometheus.io/docs/prometheus/latest/configuration/https/)) for basic
auth or TLS. The admin and lifecycle APIs stay disabled.

### Basic auth (recommended when listening on the network)

Generate a random password and a bcrypt hash on your workstation (keep both out of Git):

```bash
umask 077; mkdir -p secrets
uv run --with 'bcrypt>=4,<5' python -c 'import bcrypt,secrets;p=secrets.token_urlsafe(32);open("secrets/prometheus-basic-auth","w").write(f"inferenceops:{p}\n");open("secrets/prometheus-web.yml","w").write("basic_auth_users:\n  inferenceops: "+bcrypt.hashpw(p.encode(),bcrypt.gensalt(10)).decode()+"\n")'
```

Configure the Grafana datasource with that user and password first (so there is no gap), then
copy `prometheus-web.yml` to `~/.local/share/inferenceops/web.yml` on the host (`chmod 600`) and
run `./install.sh real` again. Check with `curl -o /dev/null -w '%{http_code}' http://HOST:9091/-/ready`:
it must answer `401` without credentials.

## 3. Survive reboots

User services stop at logout unless lingering is enabled. An administrator runs once:

```bash
sudo loginctl enable-linger USER
```

## Operate

| Task | Command |
|---|---|
| Status / logs | `systemctl --user status inferenceops-prometheus` · `journalctl --user -u inferenceops-prometheus` |
| Update config | re-render, copy the bundle, run `./install.sh real` again |
| Roll back | `./install.sh --rollback` |
| Remove | `./install.sh --uninstall` (data and config are kept under `~/.local/share/inferenceops`) |

Caution for llama.cpp targets: llama-server resets its native throughput gauges on every `/metrics`
read. This Prometheus must be the only collector of each llama-server instance.
