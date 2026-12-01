# Probe runner (PROBE-01, standalone, no root)

Sends one bounded, artificial streaming chat request per probe and interval, and exposes
Prometheus metrics (`source_kind="probe"`) for the SLO rules and the console **SLO** page (ADR-024).
It needs only `python3` >= 3.10 (standard library) on the host.

**It sends real inference requests.** It is disabled by default and refuses to run unless the
inventory enables it explicitly:

```yaml
safety:
  allow_inference_requests: true

active_probes:
  enabled: true
  host_id: my-gpu-host
  listen: 127.0.0.1:9095
  probes:
    - id: chat-short-main
      target_id: my-vllm-target            # an existing serving target
      url: http://127.0.0.1:8000/v1/chat/completions
      model: my-served-model-name
      first_content_objective_seconds: 2   # proposal, revisit after the baseline period
      # optional: interval (5m), max_output_tokens (32, max 128), slo_target_ratio (0.99),
      # timeouts {connect: 5, read: 30, total: 30}, credentials_file (bearer token file),
      # chat_template_kwargs {enable_thinking: false} for reasoning models
```

## Install

```bash
uv run inferenceops render --config config/real.yaml --output build/real
scp src/inferenceops/probe/runner.py build/real/probe/probe.json deploy/probe/install.sh USER@HOST:inferenceops-probe/
```

```bash
ssh USER@HOST 'cd inferenceops-probe && python3 -I runner.py --config probe.json --once'
```

```bash
ssh USER@HOST 'cd inferenceops-probe && ./install.sh runner.py probe.json'
```

`--once` sends each probe a single time and prints result and timings, before any schedule is
enabled. Then reinstall the Prometheus bundle so it scrapes the runner. `./install.sh --uninstall`
stops it.

## Limits

- Concurrency 1, no retries; a late schedule is skipped, never burst to catch up.
- Cancelling a timed-out request does not prove the server stopped processing it.
- First content counts only visible text of choice 0; tokens per second are not derived from
  chunks (§12.4 of the specification).
