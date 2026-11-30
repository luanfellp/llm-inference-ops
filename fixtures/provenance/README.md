# Fixture provenance

| Fixture | Kind | Origin | Represents |
|---|---|---|---|
| `src/inferenceops/fixtures/simulator.py` (runtime) | synthetic | Written for this repo, family names/types from llama-server docs [R01] (master, unpinned) | Shape of llama-server `/metrics`; values are artificial |
| `fixtures/synthetic/incompatible_type.prom` | synthetic | Hand-written negative case | A counter exposed with a divergent `# TYPE` |
| `fixtures/sanitized/llama_cpp/b10864-single-model.prom` | sanitized-observed | Real `/metrics` of llama-server b10864 (5d806aa25), 2026-11-30 | HELP/TYPE lines as exposed; every value replaced by 0 |
| `fixtures/sanitized/vllm/v0-21-0-pooling.prom` | sanitized-observed | Real `/metrics` of vLLM 0.21.0, pooling runner, 2026-11-30 | HELP/TYPE/label keys/buckets as exposed; values replaced (0, `_created` = fixed timestamp), `model_name` renamed to `model-a`; `python_*`, `process_*`, `http_*` and `vllm:cache_config_info` dropped |
| `fixtures/sanitized/vllm/v0-33-0-generate-tp2.prom` | sanitized-observed | Real `/metrics` of vLLM 0.33.0, generate runner, TP=2, 2026-11-30 | Same sanitization as above |
| `fixtures/sanitized/nvidia_dcgm/4-9-0-xid-counters-8gpu.prom` | sanitized-observed | Real `/metrics` of dcgm-exporter 4.9.0 (official image, `deploy/dcgm/inferenceops-counters-4.9.0.csv` = default counters + XID counters, no SYS_ADMIN), 2026-11-30 | HELP/TYPE/label keys as exposed; values zeroed; UUID, PCI bus id, GPU model, hostname and driver version replaced |

Sanitization keeps structure only. No hostname, address, deployment name, model name or value from
the observed environment is committed; raw snapshots stay in the gitignored `artifacts/`.
