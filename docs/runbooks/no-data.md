# Runbook — Sem dados / falha de coleta

**Alertas:** `MetricsScrapeFailed`, `ExpectedTargetMissing`, `RequiredMetricMissing`
**Dashboard:** InferenceOps · Telemetry & Compatibility

## Sintoma
Painéis mostram "No data (absent ≠ 0)", `up == 0`, alvo "NOT DISCOVERED" ou família obrigatória ausente.

## Conclusão permitida
A **telemetria** está indisponível ou incompatível. Isso **não** prova que a inferência caiu —
disponibilidade de inferência exige evidência própria (sonda, P1).

## Diagnóstico
1. O alvo ainda consta do inventário? (`config/<env>.yaml`, `inferenceops:target_expected`)
2. O Prometheus carregou a configuração renderizada? `Status → Configuration`; compare com
   `make render-check`.
3. `up{target_id="…"}` e `Status → Targets` (mensagem de erro do scrape).
4. Conexão e autenticação — somente no escopo autorizado.
5. Compare famílias esperadas com o snapshot atual:
   `curl -s <metrics_url> > /tmp/snap.prom && uv run inferenceops inspect-fixture /tmp/snap.prom --profile <perfil>`
   (no ambiente real, sanitize antes de guardar).
6. Mudou a build ou flags da engine? Um `RequiredMetricMissing` após upgrade indica que o perfil
   precisa ser revalidado (ver `degradation-after-update.md`).
7. No Grafana: datasource, filtro `source_kind`/`environment` e janela temporal.

## Não fazer
- Não reiniciar o modelo por reflexo para "consertar o painel".
- Não preencher a ausência com zero em queries.

## Recuperação
Restaurar a observação (config, rede, auth). Na demo: `make demo-scenario SCENARIO=healthy`.
