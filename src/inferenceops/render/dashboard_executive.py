"""Executive overview: one polished page for non-technical viewers, in English and pt-BR.

Same honesty rules as the operational boards: one `source_kind` at a time, no zero-filling of
missing telemetry (a measured zero is only derived from series that exist), and every GPU number
says whether it comes from the inventory or from a GPU exporter. Technical variables are hidden;
status and speed are shown as words and colours.
"""

from __future__ import annotations

from inferenceops.render.dashboards import DS, _Layout, _targets

SEL = 'environment=~"$environment",source_kind="$source_kind"'
OUT_RATE = f'{{__name__=~"inferenceops:(vllm_)?output_tokens_per_second:rate1m",{SEL}}}'
IN_FLIGHT = f'{{__name__=~"inferenceops:(requests_active|vllm_requests_running)",{SEL}}}'
WAITING = f'{{__name__=~"inferenceops:(requests_waiting|vllm_requests_waiting)",{SEL}}}'
UP = f'up{{job=~"inferenceops-.*",engine!="",{SEL}}}'
EXPECTED = f'inferenceops:target_expected{{engine!="",{SEL}}}'
BINDING = f"inferenceops:gpu_binding{{{SEL}}}"
TOKEN_COUNTERS = ("llamacpp:prompt_tokens_total", "llamacpp:tokens_predicted_total",
                  "vllm:prompt_tokens_total", "vllm:generation_tokens_total")
REDUCE = {"calcs": ["lastNotNull"], "fields": "", "values": False}
BRAND = "#7C4DFF"

TEXT = {
    "en": {
        "title": "InferenceOps · Executive Overview",
        "desc": "One-page view of the AI services: speed, usage, availability and GPUs.",
        "banner": "### AI services at a glance\nUpdated every 30 seconds. Use the time picker "
                  "(top right) to change the period. Empty tiles mean *no measurement*, never "
                  "zero.",
        "no_data": "No data in this period", "no_gpu": "GPU measurement not installed",
        "speed": ("Generation speed", "Tokens generated per second right now, all AI models "
                  "together (server-side, last minute).", "suffix: tokens/s"),
        "served": ("Tokens in the period", "Tokens read and written by all AI models in the "
                   "selected period."),
        "online": ("Services online", "Share of AI services whose metrics were collected on "
                   "the last check. Collection status, not a functional test."),
        "used": ("Services used in the period", "AI services that processed at least one "
                 "token in the selected period. 0 appears only when they are being measured."),
        "trend": ("Tokens generated per second, by model", "How fast each AI model generated "
                  "text over time (stacked)."),
        "share": ("Usage by model", "Share of all tokens processed by each AI model in the "
                  "selected period."),
        "status": ("Service status", "Each AI service: Online when its metrics are being "
                   "collected, Offline when collection fails."),
        "ttfa": ("Time to start answering", "How long the AI takes to start answering (95% of "
                 "requests, last 5 min). Fast < 1 s, Normal < 3 s, Slow ≥ 3 s. Only for "
                 "engines that measure it."),
        "busy": ("Requests being answered", "Requests the AI services are processing now."),
        "queue": ("Requests waiting", "Requests waiting for a free slot. Above zero for long "
                  "means demand above capacity."),
        "gpus": ("GPUs dedicated to AI", "Distinct GPUs assigned to AI models in the "
                 "inventory (configuration, not measured usage)."),
        "gpu_avg": ("Average GPU usage", "Average compute usage of the GPUs, measured by a GPU "
                    "exporter (DCGM). Empty until an exporter is installed."),
        "vram": ("VRAM in use per GPU", "Share of each GPU's memory in use, measured by a GPU "
                 "exporter (DCGM). One dial per physical GPU."),
        "vram_gb": ("VRAM used (GB)", "Memory in use on each GPU, measured by a GPU exporter "
                    "(DCGM)."),
        "per_model": ("GPUs per model", "GPUs assigned to each AI model in the inventory."),
        "health": ("GPU health", "GPU errors (XID) counted by the GPU exporter in its recent "
                   "window. Requires the exporter's XID counters."),
        "health_words": ("No errors", "GPU error"),
        "history": ("Availability over time", "Green while each AI service was being "
                    "collected, red when collection failed."),
        "words": ("Online", "Offline", "Fast", "Normal", "Slow"), "gpu": "GPU",
    },
    "pt-BR": {
        "title": "InferenceOps · Visão Executiva",
        "desc": "Visão em uma página dos serviços de IA: velocidade, uso, disponibilidade e "
                "GPUs.",
        "banner": "### Serviços de IA em um relance\nAtualiza a cada 30 segundos. Use o "
                  "seletor de tempo (canto superior direito) para mudar o período. Quadros "
                  "vazios significam *sem medição*, nunca zero.",
        "no_data": "Sem dados no período", "no_gpu": "Medição de GPU não instalada",
        "speed": ("Velocidade de geração", "Tokens gerados por segundo agora, somando todos os "
                  "modelos de IA (medido no servidor, último minuto).", "suffix: tokens/s"),
        "served": ("Tokens no período", "Tokens lidos e escritos por todos os modelos de IA no "
                   "período selecionado."),
        "online": ("Serviços no ar", "Parcela dos serviços de IA cujas métricas foram "
                   "coletadas na última verificação. É o estado da coleta, não um teste de "
                   "funcionamento."),
        "used": ("Serviços usados no período", "Serviços de IA que processaram ao menos um "
                 "token no período. O 0 só aparece quando eles estão sendo medidos."),
        "trend": ("Tokens gerados por segundo, por modelo", "Quão rápido cada modelo de IA "
                  "gerou texto ao longo do tempo (empilhado)."),
        "share": ("Uso por modelo", "Parcela de todos os tokens processados por cada modelo "
                  "de IA no período."),
        "status": ("Situação dos serviços", "Cada serviço de IA: No ar quando as métricas estão "
                   "sendo coletadas, Fora do ar quando a coleta falha."),
        "ttfa": ("Tempo para começar a responder", "Quanto a IA demora para começar a "
                 "responder (95% dos pedidos, últimos 5 min). Rápido < 1 s, Normal < 3 s, "
                 "Lento ≥ 3 s. Só para motores que medem isso."),
        "busy": ("Pedidos em atendimento", "Pedidos que os serviços de IA estão processando "
                 "agora."),
        "queue": ("Pedidos na fila", "Pedidos aguardando vaga. Acima de zero por muito tempo "
                  "indica demanda maior que a capacidade."),
        "gpus": ("GPUs dedicadas à IA", "GPUs distintas atribuídas a modelos de IA no "
                 "inventário (configuração, não uso medido)."),
        "gpu_avg": ("Uso médio das GPUs", "Uso médio de processamento das GPUs, medido por um "
                    "exporter de GPU (DCGM). Vazio até o exporter ser instalado."),
        "vram": ("VRAM em uso por GPU", "Parcela da memória de cada GPU em uso, medida por um "
                 "exporter de GPU (DCGM). Um mostrador por GPU física."),
        "vram_gb": ("VRAM usada (GB)", "Memória em uso em cada GPU, medida por um exporter de "
                    "GPU (DCGM)."),
        "per_model": ("GPUs por modelo", "GPUs atribuídas a cada modelo de IA no inventário."),
        "health": ("Saúde das GPUs", "Erros de GPU (XID) contados pelo exporter de GPU na janela "
                   "recente. Requer os contadores de XID do exporter."),
        "health_words": ("Sem erros", "Erro de GPU"),
        "history": ("Disponibilidade ao longo do tempo", "Verde enquanto cada serviço de IA "
                    "era coletado, vermelho quando a coleta falhou."),
        "words": ("No ar", "Fora do ar", "Rápido", "Normal", "Lento"), "gpu": "GPU",
    },
}


def _tokens_increase() -> str:
    """Per-counter increase over the dashboard range, unioned without label collisions.

    increase() drops __name__, so each counter gets a distinct `counter` label before `or`."""
    parts = [f'label_replace(increase({name}{{{SEL}}}[$__range]), "counter", "{name}", "", "")'
             for name in TOKEN_COUNTERS]
    return "(" + " or ".join(parts) + ")"


def _measured_or_zero(inner: str, present: str) -> str:
    """count(inner) when > 0; 0 only if `present` exists, otherwise absent (never invented)."""
    return f"count({inner}) or on() (0 * count({present}))"


def _steps(*steps: tuple[str, float | None]) -> dict:
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for c, v in steps]}


class _Board:
    def __init__(self, t: dict) -> None:
        self.t, self.lay = t, _Layout()

    def panel(self, kind: str, key: str, exprs: list[tuple[str, str]], w: int, h: int,
              unit: str, *, instant: bool = False, options: dict | None = None,
              defaults: dict | None = None, no_value: str | None = None) -> dict:
        title, desc = self.t[key][:2]
        field = {"noValue": no_value or self.t["no_data"], "unit": unit,
                 "color": {"mode": "fixed", "fixedColor": BRAND}, **(defaults or {})}
        return {"id": self.lay.nid(), "type": kind, "title": title, "description": desc,
                "datasource": DS, "gridPos": self.lay.place(w, h),
                "targets": _targets(exprs, instant), "transparent": False,
                "fieldConfig": {"defaults": field, "overrides": []}, "options": options or {}}

    def kpi(self, key: str, expr: str, unit: str, color: str, *, spark: bool = False,
            decimals: int | None = None) -> dict:
        defaults = {"color": {"mode": "fixed", "fixedColor": color}}
        if decimals is not None:
            defaults["decimals"] = decimals
        return self.panel("stat", key, [(expr, "")], 6, 6, unit, defaults=defaults, options={
            "reduceOptions": REDUCE, "colorMode": "background", "graphMode": "area" if spark
            else "none", "textMode": "value", "justifyMode": "center", "wideLayout": True,
            "text": {"valueSize": 52}})


def _top(b: _Board) -> list[dict]:
    t, traffic = b.t, f"sum by (engine_instance_id) {_tokens_increase()}"
    banner = {"id": b.lay.nid(), "type": "text", "title": "", "transparent": True,
              "gridPos": b.lay.place(24, 3), "options": {"mode": "markdown",
                                                         "content": t["banner"]}}
    return [
        banner,
        b.kpi("speed", f"sum({OUT_RATE})", t["speed"][2], BRAND, spark=True, decimals=1),
        b.kpi("served", f"sum({_tokens_increase()})", "short", "#2979FF"),
        b.kpi("online", f"count({UP} == 1) / count({EXPECTED})", "percentunit", "#00C853"),
        b.kpi("used", _measured_or_zero(f"{traffic} > 0", traffic), "none", "#FF9100"),
    ]


def _usage(b: _Board) -> list[dict]:
    area = {"drawStyle": "line", "lineWidth": 2, "fillOpacity": 40, "gradientMode": "opacity",
            "lineInterpolation": "smooth", "stacking": {"mode": "normal", "group": "A"},
            "showPoints": "never", "spanNulls": False, "insertNulls": False}
    return [
        b.panel("timeseries", "trend", [(f"sum by (model_alias) ({OUT_RATE})",
                                         "{{model_alias}}")], 16, 10, b.t["speed"][2],
                defaults={"custom": area, "color": {"mode": "palette-classic-by-name"}},
                options={"legend": {"displayMode": "list", "placement": "bottom"},
                         "tooltip": {"mode": "multi", "sort": "desc"}}),
        b.panel("piechart", "share", [(f"sum by (model_alias) {_tokens_increase()}",
                                       "{{model_alias}}")], 8, 10, "short", instant=True,
                defaults={"color": {"mode": "palette-classic-by-name"}},
                options={"pieType": "donut", "displayLabels": ["percent"],
                         "reduceOptions": REDUCE,
                         "legend": {"displayMode": "list", "placement": "bottom"}}),
    ]


def _service(b: _Board) -> list[dict]:
    online, offline, fast, normal, slow = b.t["words"]
    tile = {"reduceOptions": REDUCE, "colorMode": "background", "graphMode": "none",
            "textMode": "value_and_name", "justifyMode": "center", "orientation": "vertical",
            "text": {"titleSize": 16, "valueSize": 28}}

    def rng(lo: float | None, hi: float | None, word: str, color: str) -> dict:
        return {"type": "range", "options": {"from": lo, "to": hi,
                                             "result": {"text": word, "color": color}}}
    return [
        b.panel("stat", "status", [(f"max by (model_alias) ({UP})", "{{model_alias}}")], 12, 6,
                "none", options=tile, defaults={"color": {"mode": "thresholds"},
                "thresholds": _steps(("red", None), ("green", 1)), "mappings": [
                    {"type": "value", "options": {"1": {"text": online, "color": "green"}}},
                    {"type": "value", "options": {"0": {"text": offline, "color": "red"}}}]}),
        b.panel("stat", "ttfa", [(f"max by (model_alias) "
                                  f"(inferenceops:vllm_ttft_seconds:p95{{{SEL}}})",
                                  "{{model_alias}}")], 12, 6, "s", options=tile,
                defaults={"color": {"mode": "thresholds"}, "thresholds": _steps(
                    ("green", None), ("yellow", 1), ("red", 3)), "mappings": [
                    rng(0, 1, fast, "green"), rng(1, 3, normal, "yellow"),
                    rng(3, None, slow, "red")]}),
        b.panel("stat", "busy", [(f"sum({IN_FLIGHT})", "")], 6, 5, "none",
                options={**tile, "textMode": "value"},
                defaults={"color": {"mode": "fixed", "fixedColor": "#00B8D4"}}),
        b.panel("stat", "queue", [(f"sum({WAITING})", "")], 6, 5, "none",
                options={**tile, "textMode": "value"},
                defaults={"color": {"mode": "thresholds"},
                          "thresholds": _steps(("green", None), ("orange", 1), ("red", 5))}),
        b.panel("stat", "gpus", [(f"count(count by (gpu_uuid) ({BINDING}))", "")], 6, 5, "none",
                options={**tile, "textMode": "value"},
                defaults={"color": {"mode": "fixed", "fixedColor": "#D500F9"}}),
        b.panel("gauge", "gpu_avg", [(f"avg(inferenceops:gpu_utilization_ratio{{{SEL}}})", "")],
                6, 5, "percentunit", no_value=b.t["no_gpu"],
                options={"reduceOptions": REDUCE, "showThresholdMarkers": False},
                defaults={"min": 0, "max": 1, "color": {"mode": "continuous-GrYlRd"}}),
    ]


def _gpus(b: _Board) -> list[dict]:
    legend = f"{b.t['gpu']} {{{{gpu}}}}"
    return [
        b.panel("gauge", "vram", [(f"max by (gpu) (inferenceops:gpu_memory_used_ratio{{{SEL}}})",
                                   legend)], 24, 7, "percentunit", no_value=b.t["no_gpu"],
                options={"reduceOptions": REDUCE, "showThresholdMarkers": True,
                         "showThresholdLabels": False, "orientation": "vertical",
                         "text": {"titleSize": 16, "valueSize": 26}},
                defaults={"min": 0, "max": 1, "decimals": 0, "color": {"mode": "thresholds"},
                          "thresholds": _steps(("green", None), ("yellow", 0.7),
                                               ("red", 0.9))}),
        b.panel("stat", "health", [(f"sum(inferenceops:gpu_xid_errors_window{{{SEL}}})", "")],
                6, 8, "none", no_value=b.t["no_gpu"],
                options={"reduceOptions": REDUCE, "colorMode": "background", "graphMode": "none",
                         "textMode": "value", "justifyMode": "center",
                         "text": {"valueSize": 34}},
                defaults={"color": {"mode": "thresholds"},
                          "thresholds": _steps(("green", None), ("red", 1)),
                          "mappings": [
                              {"type": "value", "options": {"0": {
                                  "text": b.t["health_words"][0], "color": "green"}}},
                              {"type": "range", "options": {"from": 1, "to": None, "result": {
                                  "text": b.t["health_words"][1], "color": "red"}}}]}),
        b.panel("bargauge", "vram_gb", [(f"max by (gpu) (inferenceops:gpu_memory_used_bytes"
                                         f"{{{SEL}}})", legend)], 9, 8, "bytes",
                instant=True, no_value=b.t["no_gpu"],
                options={"orientation": "horizontal", "displayMode": "gradient",
                         "valueMode": "color", "showUnfilled": True, "reduceOptions": REDUCE},
                defaults={"min": 0, "color": {"mode": "continuous-BlPu"}}),
        b.panel("bargauge", "per_model", [(f"count by (model_alias) ({BINDING})",
                                           "{{model_alias}}")], 9, 8, "none", instant=True,
                options={"orientation": "horizontal", "displayMode": "gradient",
                         "valueMode": "color", "showUnfilled": True, "reduceOptions": REDUCE},
                defaults={"min": 0, "color": {"mode": "continuous-purples"}}),
        b.panel("state-timeline", "history", [(f"max by (model_alias) ({UP})",
                                               "{{model_alias}}")], 24, 6, "none",
                options={"showValue": "never", "mergeValues": True, "rowHeight": 0.7,
                         "legend": {"showLegend": False}},
                defaults={"color": {"mode": "thresholds"},
                          "thresholds": _steps(("red", None), ("green", 1))}),
    ]


def _variables() -> list[dict]:
    def var(name: str, multi: bool) -> dict:
        return {"name": name, "label": name, "type": "query", "datasource": DS, "hide": 2,
                "query": {"query": f"label_values(inferenceops:target_expected, {name})",
                          "refId": f"var-{name}"},
                "refresh": 2, "multi": multi, "includeAll": multi, "sort": 1,
                **({"current": {"text": "All", "value": "$__all"}} if multi else {})}
    # Hidden variable: default to production data. Grafana falls back to the first option when
    # "native" does not exist (e.g. the synthetic demo), and alphabetical order would otherwise
    # pick "benchmark" before "native".
    source_kind = {**var("source_kind", False), "current": {"text": "native", "value": "native"}}
    return [var("environment", True), source_kind]


def executive_overview(lang: str = "en") -> dict:
    t = TEXT[lang]
    b = _Board(t)
    panels = [*_top(b), *_usage(b), *_service(b), *_gpus(b)]
    suffix = "" if lang == "en" else f"-{lang.lower()}"
    return {
        "uid": f"inferenceops-executive-overview{suffix}", "title": t["title"],
        "description": t["desc"], "tags": ["inferenceops", "executive"], "editable": True,
        "schemaVersion": 39, "version": 1, "time": {"from": "now-24h", "to": "now"},
        "refresh": "30s", "timezone": "browser", "graphTooltip": 1,
        "templating": {"list": _variables()}, "panels": panels, "annotations": {"list": []},
        "links": [],
    }
