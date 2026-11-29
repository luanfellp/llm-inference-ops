# Matriz de compatibilidade

Estado em 2026-11-28. **Nenhuma engine real foi homologada.** Níveis conforme spec §10.3.

| Engine | Perfil | Nível | Evidência | Escopo |
|---|---|---|---|---|
| llama.cpp | `llama-cpp-demo-v1` | **synthetic** | `tests/test_contracts.py`, `tests/rules/*`, demo | Apenas o fixture server deste repositório |
| llama.cpp (build real) | — | planned | — | Depende de LIVE-01 (build, modo, snapshot sanitizado) |
| vLLM | — | planned | — | VLLM-01 (P1) |
| SGLang / Ollama | — | planned | — | ENGINE-02 (P2) |
| GPU (exporter) | — | planned | — | GPU-01; fabricante desconhecido |

## Capacidades — `llama-cpp-demo-v1`

| Capacidade | Status | Fonte | Limitação |
|---|---|---|---|
| output_throughput | supported | `llamacpp:tokens_predicted_total` (rate) | — |
| prompt_throughput | supported | `llamacpp:prompt_tokens_total` (rate) | Semântica de cache não validada |
| requests_active | supported | `llamacpp:requests_processing` | — |
| requests_waiting | supported | `llamacpp:requests_deferred` | — |
| server_ttft | unsupported | — | Sem histograma no perfil |
| server_tpot | unsupported | — | Sem histograma no perfil |
| kv_cache_usage | unsupported | — | Não exposto no perfil |
| client_first_content | unsupported | — | Requer sonda (P1) |

A fonte de verdade é `contracts/llama_cpp/llama-cpp-demo-v1.yaml`; o Grafana mostra a mesma matriz
via `inferenceops:capability_status`.
