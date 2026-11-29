# Matriz de compatibilidade

Estado em 2026-11-28. **Nenhuma engine real foi homologada.** Níveis conforme spec §10.3.

| Engine | Perfil | Nível | Evidência | Escopo |
|---|---|---|---|---|
| llama.cpp | `llama-cpp-demo-v1` | **synthetic** | `tests/test_contracts.py`, `tests/rules/*`, demo | Apenas o fixture server deste repositório |
| llama.cpp (build real) | — | planned | — | Depende de LIVE-01 (build, modo, snapshot sanitizado) |
| vLLM V1 · v0.11.2 | `vllm-v1-0-11-2-demo-v1` | **synthetic** | `tests/test_vllm.py`, `tests/rules/vllm.test.yml`, demo | Um endpoint por instância. TTFT, ITL e TPOT separados. |
| SGLang / Ollama | — | planned | — | ENGINE-02 (P2) |
| NVIDIA DCGM Exporter 4.8.4 | `dcgm-4-8-4-demo-v1` | **synthetic** | `tests/test_dcgm.py`, `tests/rules/dcgm.test.yml` | GPU física, perfil legado normalizado em SI |
| NVIDIA DCGM Exporter 4.9.0 | `dcgm-4-9-0-demo-v1` | **synthetic** | Mesmos testes | GPU física, nomes e unidades da versão 4.9 |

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


## vLLM V1

Referência do perfil: [logger do vLLM V1 v0.11.2](https://github.com/vllm-project/vllm/blob/275de34170654274616082721348b7edd9741d32/vllm/v1/metrics/loggers.py).
Os limites dos buckets são os definidos na referência. O índice do motor emitido pelo vLLM é
preservado em `vllm_engine_index`, separado do tipo de motor do inventário. A ausência de
componentes obrigatórios gera `RequiredMetricMissing` com scrape saudável. Os quantis do
histograma afetado deixam de aparecer enquanto ele estiver incompleto. O perfil cobre a
exposição de geração e usa dados sintéticos.

## NVIDIA DCGM Exporter

As versões [4.8.4](https://github.com/NVIDIA/dcgm-exporter/releases/tag/4.8.4) e
[4.9.0](https://github.com/NVIDIA/dcgm-exporter/releases/tag/4.9.0) usam os CSVs das tags upstream. A tabela de
famílias, tipos e unidades está nos dois contratos em contracts/nvidia_dcgm/. As regras expõem
bytes de VRAM, temperatura em °C, potência em W e utilização em razão de 0 a 1. Os perfis são
explícitos por endpoint. Uma incompatibilidade de versão perde famílias obrigatórias e não é
preenchida com zero. Profiling, throttling e o contador de eventos XID dependem dos coletores e
do hardware. O gauge de último XID tem semântica separada.
