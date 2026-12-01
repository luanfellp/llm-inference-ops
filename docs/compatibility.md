# Matriz de compatibilidade

Estado em 2026-11-30. Níveis conforme spec §10.3. `production-observed` significa: nomes, HELP, TYPE,
labels e buckets conferidos contra a exposição `/metrics` real de uma implantação autorizada daquela
versão (LIVE-01). Não identifica o ambiente e não é garantia para outras versões.

| Engine | Perfil | Nível | Evidência | Escopo |
|---|---|---|---|---|
| llama.cpp | `llama-cpp-demo-v1` | **synthetic** | `tests/test_contracts.py`, `tests/rules/*`, demo | Apenas o fixture server deste repositório |
| llama.cpp b10864 | `llama-cpp-b10864-v1` | **production-observed** | `tests/test_observed_profiles.py`, `fixtures/sanitized/llama_cpp/` | Single-model, `--metrics`, 1 slot, sem speculative decoding |
| vLLM V1 · v0.11.2 | `vllm-v1-0-11-2-demo-v1` | **synthetic** | `tests/test_vllm.py`, `tests/rules/vllm.test.yml`, demo | Um endpoint por instância. TTFT, ITL e TPOT separados. |
| vLLM V1 · 0.21.0 | `vllm-v1-0-21-0-v1` | **production-observed** | `tests/test_observed_profiles.py`, `fixtures/sanitized/vllm/` | Runner pooling (embedding), ocioso: famílias de geração presentes sem observações |
| vLLM V1 · 0.33.0 | `vllm-v1-0-33-0-v1` | **production-observed** | `tests/test_observed_profiles.py`, `fixtures/sanitized/vllm/` | Runner generate, TP=2, com requisições: TTFT e TPOT 1 obs./requisição, ITL 1 obs./token após o primeiro |
| SGLang / Ollama | — | planned | — | ENGINE-02 (P2) |
| NVIDIA DCGM Exporter 4.8.4 | `dcgm-4-8-4-demo-v1` | **synthetic** | `tests/test_dcgm.py`, `tests/rules/dcgm.test.yml` | GPU física, perfil legado normalizado em SI |
| NVIDIA DCGM Exporter 4.9.0 | `dcgm-4-9-0-demo-v1` | **synthetic** | Mesmos testes | GPU física, nomes e unidades da versão 4.9 |
| NVIDIA DCGM Exporter 4.9.0 (imagem oficial, contadores padrão, sem SYS_ADMIN) | `dcgm-4-9-0-v1` | **production-observed** | `tests/test_observed_profiles.py`, `fixtures/sanitized/nvidia_dcgm/` | 8 GPUs, sem MIG. Com `deploy/dcgm/inferenceops-counters-4.9.0.csv`: XID contado por janela (`DCGM_EXP_XID_ERRORS_COUNT`, 0 quando saudável). ECC, throttling e `PROF_SM` ausentes |

Antes de implantar DCGM, ver
`docs/runbooks/gpu-health.md`: consultas NVML podem travar se o GSP da GPU não responde.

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

## Capacidades — `llama-cpp-b10864-v1` (diferenças em relação ao demo)

| Capacidade | Status | Fonte | Limitação |
|---|---|---|---|
| prompt_throughput | supported | `llamacpp:prompt_tokens_total` (rate) | HELP da build: tokens **computados, excluindo cache** |
| prompt_cache_reuse | supported | `llamacpp:prompt_tokens_cached_total` (rate) | Entrada lógica = computados + cache, mesma janela |
| server_ttft / server_tpot / kv_cache_usage | unsupported | — | Não expostos pela build |

`llamacpp:n_tokens_max` vem com TYPE counter, mas é o maior comprimento de sequência já visto
(high-water mark): nunca aplicar `rate()`.

## Capacidades novas — vLLM 0.21.0 / 0.33.0

| Capacidade | Status | Fonte | Versões |
|---|---|---|---|
| prompt_cache_reuse | supported | `vllm:prompt_tokens_by_source_total{source}` | 0.21.0, 0.33.0 |
| waiting_reason | supported | `vllm:num_requests_waiting_by_reason{reason}` (soma = `num_requests_waiting`) | 0.21.0, 0.33.0 |
| admission_rejections | supported | `vllm:admission_rejections_total{reason}` (sem label `engine`) | 0.33.0 |

## Ferramentas de benchmark (importação)

| Ferramenta | Export | Nível | Evidência |
|---|---|---|---|
| AIPerf 0.14.0 | `profile_export_aiperf.json` schema 1.7, `phase_manifest.json`, `.aiperf_results_ready.json` | **verificado** com execuções reais (estrutura; valores não versionados) | `tests/test_bench_import.py`, `tests/aiperf_fixture.py` |

Itens de `error_summary` seguem `ErrorDetailsCount` do AIPerf 0.14.0 (`error_details.{code,type,message}`,
`count`); a importação guarda só código, tipo e contagem. Outras versões de export são recusadas até
ganharem fixture e teste.
