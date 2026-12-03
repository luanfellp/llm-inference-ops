# Architecture Decision Records

| ADR | Decisão | Motivo | Rever quando |
|---|---|---|---|
| ADR-001 | Prometheus + Grafana | Coleta e visualização já resolvidas por ferramentas existentes | Requisito comprovado não atendido |
| ADR-002 | Coleta direta por instância | Sem proxy obrigatório; preserva semântica | Ambiente expõe agregador documentado |
| ADR-003 | Perfis de contrato por versão | Métricas mudam entre builds | Contrato upstream estabilizar |
| ADR-004 | Demo sintética em CPU | Reprodutível sem hardware | Simulador externo reduzir manutenção |
| ADR-005 | Sem prompts de produção | Métricas operacionais bastam | Avaliação exigir dados aprovados |
| ADR-006 | Sonda opcional | Separa observação passiva de carga ativa | Instrumentação real disponível |
| ADR-007 | Sem Kubernetes no P0 | Desnecessário para a primeira entrega | Ambiente exigir integração nativa |
| ADR-008 | Sem atribuição automática de energia | Relações físicas podem ser compartilhadas | Método validado existir |
| ADR-009 | Benchmark com ferramenta existente | Código autoral concentrado no problema | Lacuna específica justificada |
| ADR-025 | Benchmarks importados do AIPerf, fora do Prometheus | Experimentos discretos; retenção de 15 d os apagaria | Necessidade de histórico consultável por PromQL |
| ADR-026 | Alocação de GPU pelo inventário, conferida pela memória | Atribuir processo a GPU sem NVML/agente é adivinhar | Agente no host com permissão de ler processos por GPU |

## Decisões de implementação (P0)

### ADR-010 — Regras por alvo geradas a partir do inventário
`ExpectedTargetMissing`, `RequiredMetricMissing` e `PersistentQueue` são renderizadas em
`build/<env>/generated/inventory.yml`. O inventário define o conjunto esperado (`up` sozinho não
detecta um alvo removido da configuração) e o contrato define as famílias obrigatórias. O
threshold de fila é por alvo.

### ADR-011 — Metadados como séries de regras (`vector(1)` com labels)
`inferenceops:target_expected` e `inferenceops:capability_status` são recording rules constantes
geradas do inventário/contrato. Evita um exporter de metadados; o Grafana mostra a matriz de
capacidades e "esperado × coletado" sem serviço extra. Cardinalidade: 1 série por alvo e por
capacidade de perfil.

### ADR-012 — Dashboards gerados em Python, JSON versionado
`src/inferenceops/render/dashboards.py` gera o JSON commitado. Garante filtros, unidades e
`noValue` consistentes e permite testar que nenhuma query faz zero-fill e que `source_kind` é
seleção única (impede somar synthetic + native). Teste falha se o JSON estiver desatualizado.

### ADR-013 — Simulador avança por relógio, não por scrape
O estado só muda em `advance(dt)`; renderizar não altera contadores. Taxa simulada independe do
intervalo de scrape (spec §16.3). Servidor stdlib-only, imagem sem dependências.

### ADR-014 — Portas de host 1xxxx na demo
Padrões 13000/19090/19093/18080, configuráveis por env. Quem trabalha com infraestrutura
frequentemente já tem Grafana/Prometheus em 3000/9090 (foi o caso no primeiro ambiente de teste).

### ADR-015 — Allowlist de famílias no scrape
`metric_relabel_configs: keep` com as famílias do contrato: controla cardinalidade e exposição. Uma
família nova da engine não aparece até o contrato incluí-la (decisão consciente).

### ADR-016 — Perfis observados por versão, fixtures só com estrutura
Cada versão observada em ambiente real ganha um perfil próprio (`llama-cpp-b10864-v1`,
`vllm-v1-0-21-0-v1`, `vllm-v1-0-33-0-v1`) com `validation_level: production-observed` e
`fixture_kind: sanitized-observed`. A fixture commitada preserva HELP, TYPE, chaves de label e
buckets; valores, nomes de modelo e famílias de runtime/configuração são removidos. O snapshot bruto
fica em `artifacts/` (ignorado). Perfis sintéticos continuam existindo para a demo.

### ADR-017 — `inspect-fixture` descobre a engine pelo id do perfil
Ids de perfil são únicos em `contracts/*/`. O CLI procura o diretório do perfil quando `--engine` /
`--exporter` não é informado e retorna erro legível (código 2) para perfil inexistente ou ambíguo.

### ADR-018 — Prometheus standalone sem root (`monitoring.layout: bundle`)
Quando não há stack de monitoramento alterável, ou quando portas das engines só respondem dentro do
host, o Prometheus roda como usuário comum com `systemd --user` (`deploy/standalone/install.sh`).
O render em modo `bundle` produz uma pasta autocontida (caminhos relativos, regras incluídas); o
instalador valida com `promtool` antes de trocar e mantém a versão anterior para rollback. Sem
Docker, sem root; exige `loginctl enable-linger` uma vez para sobreviver a reboot.

### ADR-019 — Datasource dos dashboards por variável
Os dashboards usavam o uid fixo `prometheus`. Num Grafana existente esse uid pode ser outro
servidor, e os painéis mostrariam dados errados sem erro. Todos os dashboards agora têm a variável
`datasource` (tipo prometheus) como primeira variável e todas as queries usam `${datasource}`.

### ADR-020 — Console web (Next.js) substitui o Grafana como interface
Decisão do mantenedor (2026-11-30): uma interface própria reúne todas as features (visão executiva,
serviços, GPUs, compatibilidade, alertas, benchmarks) para público técnico e não técnico, em tempo
real. Revoga a restrição "sem frontend próprio" do P0, com estas condições:
- **Prometheus continua sendo a única fonte**: sem banco novo; a web lê a API HTTP do Prometheus.
- **Catálogo fechado de consultas no servidor**: o navegador pede consultas por nome; nunca envia
  PromQL arbitrário. Credenciais do Prometheus ficam só no servidor (variáveis de ambiente).
- **Mesmas regras de honestidade**: ausência ≠ zero (estados `absent`/`error` explícitos), um
  `source_kind` por vez, origem de cada número indicada.
- **Tempo real por SSE** a partir do servidor, no ritmo do scrape (15 s), sem polling do navegador
  direto no Prometheus.
- Implantação no host de monitoramento sem root (Node + `output: standalone`), atrás de autenticação.
- O Grafana segue no ar até a web atingir paridade (checklist em `web/README.md`).

### ADR-021 — Uso e custos da OpenAI lidos da API de administração, sem armazenamento
A pedido do mantenedor, o console mostra uso e custos por chave de API da OpenAI. Decisões:
- Fonte: endpoints de organização da OpenAI (`/v1/organization/usage/completions`,
  `/v1/organization/costs`, projetos e chaves de projeto), lidos no servidor com uma **Admin API
  key** (`OPENAI_ADMIN_KEY`), que nunca chega ao navegador nem aparece em mensagens de erro.
- Custos por chave vêm da própria OpenAI (`group_by=api_key_id`), não de estimativa por preço.
  Custos sem chave (ferramentas, armazenamento) aparecem separados.
- Sem banco: cache em memória de 5 min por período (1, 7, 30 dias), porque os dados são diários e
  os endpoints de admin têm limite de uso. Histórico longo continua sendo o da própria OpenAI.
- Exceção explícita ao ADR-020 ("Prometheus como única fonte"): dados de faturamento de um
  provedor externo não são métricas coletáveis por scrape. Se alertas de orçamento forem
  necessários, o próximo passo é um exporter que publique esses números no Prometheus.

### ADR-022 — Alertas por Telegram via Alertmanager e orçamento mensal da OpenAI
Decisão do mantenedor (2026-11-30): os alertas existentes (GPU/XID, engines, coleta) precisam chegar
a alguém, e o gasto com a OpenAI precisa avisar antes de acabar o dinheiro.
- **Alertmanager 0.34.2** no host de monitoramento, sem root (`deploy/alertmanager/install.sh`),
  com checksum verificado, `amtool check-config` antes de trocar a config e gossip desligado
  (instância única). Prometheus aponta para ele via `monitoring.alertmanagers`.
- **Telegram** como canal: token do bot e chat id em arquivos (`bot_token_file`, `chat_id_file`,
  modo 600), nunca na config versionada. Mensagem em HTML com todo rótulo/anotação escapado.
  Alertas `severity=info` não notificam.
- **Orçamento mensal declarado**, porque a OpenAI não tem endpoint suportado de "saldo restante";
  só de gasto (`/v1/organization/costs`). O console expõe `/api/metrics` (atrás do Basic auth) com
  gasto do mês UTC, orçamento (`OPENAI_MONTHLY_BUDGET`) e sucesso da leitura; o Prometheus coleta a
  cada 5 min como `cost_exporters` do inventário. Isso substitui a "exceção" do ADR-021 para
  alertas: o número de alerta passa pelo Prometheus.
- Alertas: 80% do orçamento (warning), 100% (critical), projeção linear acima do orçamento por 6 h
  (warning, só após 10% do mês) e falha de leitura por 30 min (warning, "alertas cegos" — nunca
  gasto zero). Custos da OpenAI são consolidados por dia: aviso antecipado, não trava de gasto.

### ADR-023 — Custo da inferência local comparado ao preço efetivo da OpenAI
Decisão do mantenedor (2026-12-01): mostrar quanto custa 1 milhão de tokens servidos localmente e
compará-lo com o que a organização paga de fato na OpenAI. Regras para não inventar números:
- **Custo local = medido × declarado.** Energia vem da potência das GPUs (DCGM,
  `inferenceops:gpu_power_watts`, `source_kind="native"`), integrada minuto a minuto. Tarifa por
  kWh (`LOCAL_ENERGY_PRICE_PER_KWH`), sobrecarga do resto do servidor e refrigeração
  (`LOCAL_ENERGY_OVERHEAD`, padrão 1 = só placas) e custo fixo mensal (`LOCAL_FIXED_MONTHLY_COST`,
  amortização + hospedagem) são declarados pelo operador. Sem declaração, não há custo local.
- O custo fixo é rateado pelo **tempo coberto pela telemetria**, e os tokens (entrada + saída dos
  contadores nativos) são do mesmo tempo, para a razão ser coerente. A cobertura é exibida.
- **OpenAI = preço efetivo pago**, não tabela de preços: custo das chaves (sem itens sem chave) ÷
  tokens de completions, ambos da API de administração, no mesmo período.
- Moedas diferentes não são comparadas (sem câmbio inventado). A comparação é de custo, não de
  qualidade: modelos diferentes não são equivalentes.
- Ociosidade conta: GPUs ligadas sem tráfego encarecem o milhão de tokens local, e isso é
  intencional — é o custo real de manter a capacidade.

### ADR-024 — Sonda de cliente (PROBE-01) e SLO de primeiro conteúdo
Decisão do mantenedor (2026-12-01): medir a experiência pelo lado do cliente e transformá-la em SLO
com orçamento de erro e alertas de queima, seguindo §12 e §15 da especificação.
- **Runner só com biblioteca padrão** (`src/inferenceops/probe/runner.py`): um arquivo, roda com o
  `python3` do host em `systemd --user`, sem pip nem root. A config é validada pelo pydantic no
  `render` e entregue como JSON (`probe/probe.json`).
- **Falha fechada**: `active_probes.enabled` exige `safety.allow_inference_requests`, alvo cadastrado,
  host permitido e limites (intervalo ≥ 1 min, saída ≤ 128 tokens, timeout total < intervalo).
  Concorrência 1, sem retry, sem recuperar atraso em rajada.
- **Workload público e artificial** (`chat-short`), sem texto de produção. Nenhum prompt, resposta
  ou ID de requisição em labels ou logs; o journal registra só resultado e tempos.
- **Fronteiras**: primeiro conteúdo = primeiro delta de texto visível não vazio da escolha 0 (papel,
  usage, keepalive, raciocínio e tool calls não contam). Sucesso exige `[DONE]`; EOF antes disso é
  `stream_interrupted`. Resultados: success, http_error, timeout, connection_error,
  stream_interrupted, stream_error, invalid_protocol, no_content.
- **SLI na mesma requisição**: "good" = sucesso **e** primeiro conteúdo ≤ objetivo declarado; o
  runner conta good/bad por tentativa (nunca combinando percentis). Histograma de primeiro conteúdo
  só recebe tentativas que produziram conteúdo.
- **SLO de 7 dias** com meta declarada por sonda (padrão 99%). Alertas: falhas seguidas (≥ 3),
  p95 de primeiro conteúdo acima do objetivo (≥ 10 amostras/h), queima > 6× em 6 h e 1 h (≥ 30
  tentativas), orçamento esgotado (≥ 100 tentativas) e sonda parada (> 3 intervalos).
- Os objetivos iniciais são propostas a revisar no PILOT-01. A sonda mede só a própria população.

### ADR-025 — Resultados de benchmark como registros de experimento, fora do Prometheus
Decisão do mantenedor (2026-12-01): o console mostra execuções de benchmark (BENCH-01), compara
execuções e estima capacidade (CAPACITY-01), sem banco e sem motor de carga próprio (ADR-009).
- **AIPerf é o motor de carga**; o InferenceOps só importa. `inferenceops bench import` lê o export
  (`profile_export_aiperf.json`, `phase_manifest.json`, `.aiperf_results_ready.json`; export
  `schema_version` 1.7 verificado na 0.14.0) e grava um JSON normalizado e validado pelo pydantic
  (`BenchmarkRun`), com esquema em `config/schemas/benchmark-run.schema.json`. Exports de versões
  não verificadas são recusados.
- **Exceção explícita ao ADR-020**: benchmarks são experimentos discretos, não séries de scrape, e a
  retenção do Prometheus os apagaria. Os arquivos ficam fora do Git (`BENCHMARK_RESULTS_DIR`, modo
  700/600), lidos só pelo servidor do console (ids validados, sem path traversal, limite de 1 MB).
  O repositório público tem apenas execuções sintéticas (`fixtures/benchmarks/`).
- **Nada do ambiente no registro**: URL, comando, nome de modelo servido, tokenizer, prompts
  (`inputs.json`), logs e mensagens de erro são descartados; a importação falha fechada se sobrar URL,
  IP ou esses nomes. O sujeito (engine, perfil, alias, GPUs) vem do inventário; versão da engine e
  número de GPUs da instância medida são declarados e conferidos. Reimportar não duplica.
- **Fronteira e população em todo relatório**: endpoint, streaming, ISL/OSL, warmup separado, estado
  do cache de prefixo (declarado; mesma semente em todos os níveis gera aviso), lado do cliente,
  ferramenta e versão; por ponto, requisições, erros e concorrência efetiva. p95 com menos de 20
  amostras não é avaliado; menos de 100 é marcado como baixa confiança.
- **Capacidade sem interpolação**: um nível passa sem erros, com TTFT p95 ≤ objetivo e (se
  declarado) tok/s por usuário p5 ≥ mínimo. O resultado é a faixa entre o maior nível que passa com
  todos os anteriores e o primeiro que falha; curva não monotônica é inconclusiva. É concorrência
  sustentada de um alvo sob aquela carga, não número de usuários. O objetivo vem da execução ou, com
  aviso de carga diferente, do objetivo de primeiro conteúdo da sonda do mesmo modelo (ADR-024).
- **Comparação só entre execuções comparáveis**: carga, endpoint e lado do cliente iguais; hardware
  diferente vira comparação entre ambientes e engines diferentes só mostram diferenças, sem rótulo
  de regressão. Regressão = piora > 10% em vazão ou p95 nos níveis em comum, ou erro novo; com uma
  execução por nível o limite é convenção, não significância estatística.
- **Nenhum benchmark no CI**; executar carga real continua manual e exige autorização explícita.

**Adendo (BENCH-01): porta de regressão na CLI.** `inferenceops bench compare BASE CAND` aplica as
mesmas regras de `web/src/lib/benchcompare.ts` (comparabilidade, média por nível sobre as repetições,
limite de 10% configurável, erro novo sempre conta, faixas separadas com 3 ou mais repetições), para uso
em CI. Códigos: 0 sem regressão, 1 regressão, 2 sem veredito (diferença bloqueante, hardware ou
engine/modelo diferentes), 3 erro de entrada. Dado ausente fica "sem dado", nunca 0 nem aprovação. Um
par de fixtures sintéticas em `tests/fixtures/bench/` e o mesmo conjunto de sinalizações fixado nos
testes Python e vitest mantêm a CLI e o console de acordo; mude os dois lados juntos.

### ADR-026 — Alocação de GPU: o inventário declara, a memória confere
Decisão do mantenedor (2026-12-01), depois de uma implantação manual (vLLM numa GPU livre) que
ficou invisível para o monitoramento até ser declarada.
- **Fonte da verdade é o inventário**: `gpu_bindings` dos alvos e, para uso conhecido sem `/metrics`,
  `gpu_exporters[].unmanaged_usage` (`gpu_uuid` + `owner` curto, sem texto livre). Uma GPU não pode
  estar nos dois. O console não descobre processos por GPU: isso exigiria NVML/agente no host,
  justamente o que causou incidentes de GSP (ver gpu-health).
- **A memória observada só confere**: mais de 1 GiB numa GPU sem declaração é "sem dono" e gera
  `GpuMemoryWithoutBinding` após 15 min (só dados nativos). O mesmo limite vale no console.
- **Estados com precedência fixa**: suspeita (XID na janela) > sem leitura > alocada / serviço fora /
  não observada (pelo `up` dos alvos ligados) > uso declarado > sem dono / livre. Sem leitura de
  memória a GPU nunca é "livre".
- Fora do escopo: atribuir energia, custo ou utilização a um modelo numa GPU compartilhada (ADR-008).
