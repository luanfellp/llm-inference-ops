# TASKS — InferenceOps

Estados: não iniciada · em andamento · bloqueada · concluída (= verificada, não só escrita).
Última atualização: 2026-11-30.

## P0

### DISC-01 — Descoberta e limites · **concluída (como formulário)**
- Arquivos: `docs/environment-discovery.md` (modelo público); a ficha preenchida fica em
  `docs/environment-discovery.private.md`, fora do Git.
- Resultado: formulário genérico pronto; nenhum dado de ambiente real entra no repositório.
- Limitação: nenhuma informação real coletada. Não bloqueia a demo.
- Próximo: preencher quando houver acesso de consulta autorizado → LIVE-01.

### FOUND-01 — Base reproduzível · **concluída**
- Arquivos: `pyproject.toml`, `uv.lock`, `Makefile`, `compose.yaml`, `Dockerfile.fixtures`, `.gitignore`, `.env.example`
- Versões: Python 3.12, uv 0.13.0; imagens fixadas por tag+digest — prometheus v3.5.0,
  alertmanager v0.28.1, grafana 12.0.2, python 3.12-slim.
- Comandos: `uv lock`, `uv sync`, `make demo-up` (≈14 s com imagens locais).
- Limitação: não testado em host limpo nem em máquina 2 vCPU/4 GB; CI do GitHub escrito mas **não executado**.

### CONTRACT-01 — Inventário e contrato llama.cpp · **concluída (nível synthetic)**
- Arquivos: `src/inferenceops/config/models.py`, `contracts/llama_cpp/llama-cpp-demo-v1.yaml`,
  `src/inferenceops/contracts/__init__.py`, `config/demo.yaml`, `config/real.example.yaml`, `docs/compatibility.md`
- Testes: `tests/test_config.py` (17 casos negativos/positivos), `tests/test_contracts.py`.
- Limitação: nomes de famílias da doc llama.cpp master **não fixada**; semântica de cache do prompt
  não validada; correspondência model_alias × identidade nativa não verificável sem engine real.
- Pendência: JSON Schema exportado em `config/schemas/` não gerado (Pydantic é a fonte).

### DEMO-01 — Fixtures e cenários · **concluída**
- Arquivos: `src/inferenceops/fixtures/{simulator,server}.py`, `fixtures/synthetic/incompatible_type.prom`, `fixtures/provenance/README.md`
- Cenários: healthy, idle, queue_pressure, scrape_failure, process_restart, missing_metric
  (+ incompatible_type offline). duplicate_worker/histogram_change: adiados para perfis que os usem.
- Testes: `tests/test_simulator.py` (leitura não altera estado; determinismo; reset; fila).

### SCRAPE-01 — Coleta Prometheus · **concluída**
- Arquivos: `src/inferenceops/render/__init__.py`, `build/demo/*` (gerado)
- Evidência: `promtool check config` OK; integração: 2 alvos `up==1`, `scrape_failure` → `up==0` em <60 s.
- Decisões: um job por alvo, allowlist de famílias, `follow_redirects: false`, labels de identidade.

### RULES-01 — Regras e alertas · **concluída**
- Arquivos: `monitoring/rules/llama_cpp.yml`, `monitoring/alerts/inferenceops.yml`, regras geradas
- Testes: `tests/rules/recording.test.yml` (taxa, reset sem taxa negativa, zero medido, ausência ≠ 0),
  `tests/rules/alerts.test.yml` (scrape falho + recuperação, alvo esperado ausente, família
  obrigatória ausente, fila persistente, ociosidade sem alertas). `promtool test rules`: SUCCESS.

### DASH-01 — Grafana · **concluída (validação visual parcial)**
- Arquivos: `src/inferenceops/render/dashboards.py`, `monitoring/grafana/**`
- Dashboards: Serving Overview, Telemetry & Compatibility, Engine Detail (llama.cpp).
- Evidência: teste de integração confirma provisionamento + datasource OK; testes offline garantem
  ausência de zero-fill e `source_kind` seleção única.
- Limitação: sem inspeção visual automatizada (sem navegador no ambiente); capturas não commitadas.

### QA-01 — CI e aceite integrado · **concluída**
- `make test` e `make test-integration` passam localmente; aceite manual da demo em 2026-11-28
  (`PersistentQueue`, `MetricsScrapeFailed`, `RequiredMetricMissing`; taxa derivada ausente, não zero).
- CI do GitHub (`.github/workflows/ci.yml`) executado em runner limpo: sucesso no push do P0
  (2026-11-29), na PR do P1 e no merge do P1 em `main` (2026-11-30).
- Nota: a suíte de integração força o cenário `healthy` no início e no fim.

### DOC-01 — README, runbooks, demo · **concluída (local)**
- Arquivos: `README.md`, `docs/runbooks/*`, `docs/adr/README.md`, `docs/demo-script.md`, `CLAUDE.md`
- Regra: o repositório é público; nada que identifique um ambiente real (hosts, hardware, organização) entra nele.

## P1+

### LIVE-01 — Homologação passiva com engines reais · **em andamento**
- 2026-11-30: descoberta somente leitura de um servidor real autorizado (detalhes só em
  `docs/environment-discovery.private.md`, ignorado pelo Git). Um snapshot `/metrics` por endpoint,
  sem inferência, sem alteração de runtime.
- Perfis novos (`production-observed`, fixtures `sanitized-observed`):
  `llama-cpp-b10864-v1`, `vllm-v1-0-21-0-v1` (pooling, ocioso), `vllm-v1-0-33-0-v1` (generate, TP=2).
  Todas as famílias dos perfis anteriores presentes com mesmo tipo e buckets; famílias novas mapeadas.
- Semântica confirmada: llama.cpp `prompt_tokens_total` exclui cache (HELP da build);
  vLLM 0.33.0 TTFT/TPOT = 1 observação por requisição, ITL = 1 por token após o primeiro.
- Bug encontrado pelo inventário real e corrigido: dois alvos do mesmo perfil vLLM geravam
  `inferenceops:histogram_incomplete` duplicado (promtool rejeitava). Teste de regressão em
  `tests/test_render.py`.
- `inspect-fixture` descobre a engine pelo perfil e não gera traceback para perfil inexistente.
- Verificação: 139 pytest + ruff; promtool `check rules`/`check config` (demo e inventário real,
  renderizado em `build/real`, ignorado) e `test rules` OK com promtool 3.5.0 local (Docker
  indisponível no WSL deste ambiente, então `make test` não rodou inteiro).
- Incidente: `nvidia-smi` durante a descoberta coincidiu com Xid 175/154 em duas GPUs e o host
  precisou de reboot. Lição genérica registrada em `docs/runbooks/gpu-health.md`.
- Coleta contínua real (2026-11-30): Prometheus standalone sem root no próprio host das engines
  (`deploy/standalone/`, ADR-018). 3 alvos `up`, regras e matriz de capacidades avaliando, nenhum
  alerta. Dashboards importados num Grafana existente com datasource próprio (ADR-019). Todas as
  queries dos 6 dashboards executadas contra o Prometheus real: 0 erros; vazios esperados = sem
  alertas, sem exporter de GPU/node, latências vLLM sem requisições na janela.
- GPU-01 real (2026-11-30): teste único de NVML (0,53 s, sem Xid) e DCGM exporter 4.9.0 oficial
  ligado só em localhost. Perfil `dcgm-4-9-0-v1` (production-observed): o contrato sintético exigia
  `DCGM_FI_DEV_XID_ERROR`, ausente na configuração padrão; agora opcional, e o XID vem do log do kernel.
  VRAM, utilização, potência e temperatura das 8 GPUs chegando ao Prometheus.
- Dashboard executivo (en + pt-BR) para público não técnico, com VRAM por GPU física e saúde
  das GPUs (XID).
- XID pelo exporter: `DCGM_FI_DEV_XID_ERROR` fica vazio (não exportado) até o primeiro XID;
  CSV de contadores em `deploy/dcgm/` habilita `DCGM_EXP_XID_ERRORS_COUNT` (0 quando saudável).
  Regra `inferenceops:gpu_xid_errors_window` + alerta `GpuXidErrorsInWindow` com teste promtool.
- Falta: observar llama.cpp e vLLM sob carga real, autenticação no Prometheus (web.yml),
  Alertmanager/roteamento, coletar XID pelo exporter (CSV customizado), baseline (PILOT-01).

PILOT-01 segue pendente. PROBE-01: ver seção própria abaixo.
A coleta nativa é uma etapa separada da validação sintética.

P2 (BENCH-01, QUALITY-01, CAPACITY-01, ENERGY-01, ENGINE-02, PORTFOLIO-01) — **não iniciadas**.

### P1-CORE — Base compartilhada e Host Operations · **verificada em demo**
- Inventário de exporters separado, associação física por UUID e fonte, tipos de alvos e regras
  de scrape. Validação dos histogramas clássicos por conjunto de rótulos.
- Host Operations reúne coleta, alertas, GPU e serving. CPU, RAM, filesystem e rede requerem
  Node Exporter no mesmo Prometheus, com os rótulos do inventário.
- Verificação da base: 61 pytest, promtool, render determinístico e 7 testes da demo P0.
- A demo final inclui llama.cpp, vLLM V1 e os dois perfis DCGM.

### GPU-01 — DCGM Exporter 4.8.4 e 4.9.0 · **verificada em demo**
- Os dois perfis sintéticos usam o mesmo conjunto de séries normalizadas no Grafana. Cada versão
  tem um endpoint sintético com rótulo de UUID compatível com seu formato.
- Evidência da integração local: make test (109 pytest, promtool, render dos dashboards),
  make render-check e 9 testes da demo. Verificada a VRAM em bytes dos dois perfis,
  vínculo de GPU compartilhada e parada de scrape isolada.
- Validação de GPU, driver, DCGM e datasource em ambiente real segue pendente.

### VLLM-01 — vLLM V1 · **verificada em demo**
- Perfil sintético derivado de v0.11.2, com histogramas TTFT, ITL e TPOT. A demo preserva o
  índice do engine do vLLM e expõe taxas, fila e cache no Grafana.
- Um histograma obrigatório incompleto suprime o quantil correspondente com scrape saudável.
  A demo confirma alerta e recuperação sem interromper os demais histogramas.
- Evidência final do P1: 122 testes pytest, promtool, render determinístico e 11 testes da demo
  isolada. Host Operations conferido visualmente com métricas GPU e vLLM.
- Homologação de coleta nativa e ativação em produção seguem pendentes.

### WEB-01 — Console web (Next.js) · **em andamento**
- ADR-020: console próprio substitui o Grafana como interface; Prometheus segue como única fonte.
- Entregue (2026-11-30): visão executiva em tempo real (SSE), serviços, 8 GPUs, alertas; catálogo
  fechado de consultas no servidor; auth Basic que falha fechado; en/pt-BR; claro/escuro; mobile.
- Implantação: `make console-bundle` + `deploy/console/install.sh` (Node 24.17.0 com checksum,
  systemd --user, sem root). Validado num host real: 401 sem/errada credencial, snapshot e SSE com
  dados reais, capturas claro/escuro/mobile sem erros.
- Entregue depois: detalhe por engine, OpenAI, custos, SLO e histórico de GPU (2026-12-01:
  VRAM, utilização, temperatura e potência por GPU, linha do tempo de XID, janelas 1 h a 7 d).
- Falta (paridade com o Grafana): matriz de compatibilidade, host (node exporter), relatórios de
  benchmark. Página GPUs ainda não revisada visualmente no navegador.
- 2026-12-03 (DEMO-02): console entra no `make demo-up` (`Dockerfile.console`, serviço `console` no
  compose, 127.0.0.1:13001, login demo/demo, `source_kind=synthetic`, benchmarks sintéticos de
  `fixtures/benchmarks/` montados só leitura, sem chave OpenAI nem declarações de custo). Testes:
  `tests/test_compose.py` (8, offline) e 3 de integração em `tests/integration/test_demo.py` (401 sem
  login; snapshot sintético sem nenhuma consulta em `error`; 2 benchmarks listados). Imagem base
  `node:24.22.2-bookworm-slim` fixada por digest. Docker indisponível no WSL local: build da imagem e
  integração verificados só no CI. Próximo: teste das consultas de séries contra o demo, página de
  telemetria, seção de host, congelamento do Grafana (ADR-027).

### ALERT-01 — Alertas no Telegram e orçamento da OpenAI · **em andamento**
- [x] Alertmanager 0.34.2 sem root com Telegram (`deploy/alertmanager/`), config validada por amtool
- [x] `/api/metrics` no console: gasto do mês (UTC), orçamento declarado, sucesso da leitura
- [x] `cost_exporters` no inventário; regras e alertas `openai` com testes promtool
- [x] Card de orçamento na página OpenAI
- [ ] Bot do Telegram criado e mensagem de teste recebida no ambiente real
- [ ] Admin key e `OPENAI_MONTHLY_BUDGET` configurados; alerta validado com dados reais

### COST-01 — Custo local vs OpenAI · **em andamento**
- [x] Energia medida (DCGM) × tarifa/sobrecarga declaradas + custo fixo rateado pela cobertura
- [x] Preço efetivo da OpenAI (custo das chaves ÷ tokens de completions) no mesmo período
- [x] Página Custos e `/api/costs` (1, 7, 30 dias), sem comparar moedas diferentes
- [ ] Tarifa de energia e custo fixo declarados no ambiente real

### PROBE-01 — Sonda de cliente e SLO · **em andamento (verificada em stub e no ambiente real)**
- [x] Runner só com stdlib: SSE incremental, fronteiras de tempo, 8 resultados, sem corpo em log
- [x] Config validada e falha fechada (`safety.allow_inference_requests`, limites, alvo cadastrado)
- [x] Testes com stub SSE local (fragmentação, keepalive, raciocínio, stream quebrado, timeout)
- [x] Regras de SLO (7 d), burn rate, alertas e testes promtool
- [x] Página SLO no console
- [x] Ambiente real: 2 sondas (vLLM e llama.cpp) a cada 5 min, `--once` com sucesso
- [ ] Revisar objetivos (2 s vLLM, 5 s llama.cpp) após o período de baseline (PILOT-01)

### BENCH-01 / CAPACITY-01 — Benchmarks no console e capacidade · **em andamento**
- [x] Formato do export AIPerf 0.14.0 (schema 1.7) verificado; `error_summary` pelo código-fonte
- [x] `BenchmarkRun` (pydantic) + JSON Schema em `config/schemas/` com checagem no `make test`
- [x] `inferenceops bench import`: sanitização que falha fechada, idempotente, avisos de população e cache
- [x] Console: `/benchmarks` com curva, capacidade em faixa (sem interpolação) e comparação
- [x] Ambiente real: sweep de 30/11 importado (vLLM e llama.cpp, 1 GPU cada); com os objetivos da sonda
  (2 s / 5 s) ambos atendem até c=16 — limite não encontrado; p95 com 32–64 amostras (baixa confiança)
- [x] `inferenceops bench compare BASE CAND` (porta de `web/src/lib/benchcompare.ts`): porta de regressão
  para CI. Saída 0 sem regressão, 1 regressão sinalizada, 2 sem veredito (diferença bloqueante,
  hardware ou engine/modelo diferentes), 3 erro de entrada; métrica ausente em um lado fica "sem dado"
  (nunca 0); níveis só de um lado são listados; com < 3 repetições o limite é convenção
  - Arquivos: `src/inferenceops/bench/compare.py`, `src/inferenceops/cli.py`,
    `tests/test_bench_compare.py`, `tests/fixtures/bench/{base,candidate}.json` (sintéticos),
    `web/src/lib/__tests__/benchcompare.test.ts`, `docs/runbooks/benchmark.md`, ADR-025 (adendo)
  - Comandos: `uv run ruff check src tests`, `uv run pytest -q` (248 passaram), `bench schema --check`,
    `cd web && npm test -- --run` (84 passaram), `npx tsc --noEmit`, `npx eslint .`; promtool não
    executado (sem docker nesta máquina)
  - Resultado observado: o par sintético gera exatamente 2 sinalizações (nível 1 `tps_per_user_p5`,
    nível 2 `ttft_p95`) no Python e no vitest, com o mesmo conjunto fixado nos dois testes
  - Limitações: só o par sintético foi exercitado; nenhuma execução real foi comparada pela CLI; o
    gate não mede nada, depende de arquivos já importados; engine/modelo diferentes dão saída 2
    (decisão desta CLI, o console apenas mostra as diferenças sem rótulo)
  - Próximo passo: usar a CLI na primeira comparação de execuções reais com ≥ 100 requisições por nível
- [ ] Nova rodada com ≥ 100 requisições por nível, semente diferente por nível e níveis mais finos
- [ ] `bench run` com orçamento/interrupção; KV/VRAM por ponto; capacidade no Prometheus (opcional)

### GPU-02 — Mapa de alocação de GPU · **em andamento (verificada no ambiente real)**
- [x] `unmanaged_usage` no exportador de GPU (validação: UUID esperado, sem duplicata, não pode estar
  ligado a um alvo) e regra gerada `inferenceops:gpu_unmanaged_usage`
- [x] Alerta `GpuMemoryWithoutBinding` (> 1 GiB sem declaração por 15 min, só nativo) com teste promtool
- [x] Console: "Alocação agora" na página GPUs (estado por GPU, serviço, `up`, KV, fila; GPUs livres)
- [x] Ambiente real (2026-12-01): 8 GPUs classificadas (1 livre, 5 alocadas, 2 com uso declarado);
  alerta carregado e inativo; vLLM de teste numa GPU livre passou a ser monitorado com sonda própria
- [ ] Mostrar a capacidade livre também na Visão geral; histórico de alocação (opcional)

