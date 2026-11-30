# DCGM exporter counters

`inferenceops-counters-4.9.0.csv` is the upstream dcgm-exporter 4.9.0 `etc/default-counters.csv`
with the exporter XID counters enabled (`DCGM_EXP_XID_ERRORS_COUNT`, `DCGM_EXP_XID_ERRORS_TOTAL`).

Why: with the default list, `DCGM_FI_DEV_XID_ERROR` is blank — and therefore not exported — until
the first XID after the driver loads, so "no XID" and "not collected" look the same. The windowed
count reports `0` per GPU while healthy (observed: only `_COUNT` is exposed; `_TOTAL` stayed absent).

Run the exporter with the file mounted (bind to localhost when Prometheus runs on the same host):

```bash
sudo docker run -d --name dcgm-exporter --restart unless-stopped --gpus all -p 127.0.0.1:9400:9400 -v /path/to/inferenceops-counters-4.9.0.csv:/etc/dcgm-exporter/inferenceops-counters.csv:ro -e DCGM_EXPORTER_COLLECTORS=/etc/dcgm-exporter/inferenceops-counters.csv nvcr.io/nvidia/k8s/dcgm-exporter:4.9.0
```

Profiling (`DCGM_FI_PROF_*` with `--cap-add SYS_ADMIN`) is intentionally not enabled. Before
deploying on a host with unknown GPU health, read [docs/runbooks/gpu-health.md](../../docs/runbooks/gpu-health.md).
