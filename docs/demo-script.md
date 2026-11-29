# Roteiro de demonstração (5–8 min) — dados 100% sintéticos

1. **Problema:** serviço de LLM compartilhado; "está lento" pode ser fila, prefill, geração ou rede.
2. **Arquitetura:** `README.md` (diagrama). O InferenceOps observa; não é proxy.
3. `make demo-up` → Grafana em http://127.0.0.1:13000 (Serving Overview abre como home).
   Banner deixa claro: `source_kind=synthetic`.
4. **Normal:** throughput por instância e por serviço, fila zero. Mostre "Instances OK / expected".
5. **Ociosidade:** `make demo-scenario SCENARIO=idle` → throughput cai a 0 (zero medido), sem alertas.
6. **Fila:** `make demo-scenario SCENARIO=queue_pressure INSTANCE=01` → fila sobe (~0,1 req/s),
   passa de 8 em ~90–120 s; `PersistentQueue` fica *pending* e dispara após mais 2 min
   (≈4 min do comando ao Alertmanager, observado em 2026-11-28)
   (Alertmanager: http://127.0.0.1:19093). A outra réplica segue normal.
7. **Falha de coleta:** `make demo-scenario SCENARIO=scrape_failure` → `SCRAPE FAILED` em
   ~15 s; idade do último scrape cresce; painéis mostram "No data (absent ≠ 0)";
   `MetricsScrapeFailed` após 2 min. Ressalte: telemetria ≠ disponibilidade de inferência.
8. **Reset:** `make demo-scenario SCENARIO=process_restart` → contador cai a 0 em Engine Detail;
   a taxa não fica negativa. Mostre `tests/rules/recording.test.yml`.
9. **Contrato:** `make demo-scenario SCENARIO=missing_metric` → `RequiredMetricMissing`;
   `uv run inferenceops inspect-fixture fixtures/synthetic/incompatible_type.prom --profile llama-cpp-demo-v1`.
10. **Telemetry & Compatibility:** TTFT/TPOT/KV cache "unsupported" — não inventados.
11. **Conexão a um alvo real:** `config/real.example.yaml`, `docs/environment-discovery.md`.
12. **O que falta:** nada homologado em engine real; vLLM, GPU, sonda são P1.

Volte ao normal: `make demo-scenario SCENARIO=healthy`.
