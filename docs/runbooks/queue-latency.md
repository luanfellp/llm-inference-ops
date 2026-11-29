# Runbook — Fila persistente e demora

**Alerta:** `PersistentQueue` (fila acima do limite do inventário por `queue_for`)
**Dashboards:** Serving Overview, Engine Detail

## Conclusão permitida
Há requisições aguardando slot na instância indicada. A causa **não** está determinada; o alerta
não autoriza concluir "faltam GPUs" nem "engine defeituosa".

## Diagnóstico
1. Identifique serviço, instância e período (labels do alerta).
2. Separe fila (`inferenceops:requests_waiting`), processamento (`inferenceops:requests_active`)
   e vazão (`inferenceops:output_tokens_per_second:rate5m`). A vazão acompanha a demanda ou ficou
   limitada?
3. Primeiro conteúdo no cliente **não** é medido no P0 (sonda é P1); TTFT do servidor não é
   suportado pelo perfil llama.cpp atual.
4. Compare com baseline do mesmo workload (PILOT-01 ainda não existe).
5. Verifique mudança de volume, comprimento de contexto ou configuração (slots, `--parallel`).
6. Observe distribuição entre instâncias: uma réplica saturada e outra ociosa sugere balanceamento.
7. Formule uma hipótese e proponha um teste limitado ao responsável pelo serviço.

## Limites
Threshold e duração são exemplos (`config/*.yaml → alerting`); ajustar após baseline.
