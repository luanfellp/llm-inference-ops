"""Executive overview: a polished page for non-technical viewers, still honest about absence and
provenance. Rendered in English and Brazilian Portuguese from the same panel definitions."""

import json

import pytest

from inferenceops.render.dashboards import render_dashboards

RENDERED = render_dashboards()
BOARDS = {
    "en": json.loads(RENDERED["executive-overview.json"]),
    "pt-BR": json.loads(RENDERED["executive-overview-pt-br.json"]),
}


def _panels(dash):
    for p in dash["panels"]:
        yield p
        yield from p.get("panels", [])


def _exprs(dash):
    return [t["expr"] for p in _panels(dash) for t in p.get("targets", [])]


@pytest.mark.parametrize("lang", sorted(BOARDS))
def test_every_query_is_scoped_to_one_source_kind_and_never_zero_filled(lang):
    for expr in _exprs(BOARDS[lang]):
        assert 'source_kind="$source_kind"' in expr, expr
        assert "vector(0)" not in expr, expr
        assert "increase({__name__" not in expr, expr  # would collide after __name__ drop


def test_languages_share_identical_queries_and_layout():
    en, pt = BOARDS["en"], BOARDS["pt-BR"]
    assert _exprs(en) == _exprs(pt)
    assert [p["gridPos"] for p in _panels(en)] == [p["gridPos"] for p in _panels(pt)]
    assert en["uid"] != pt["uid"]
    assert [p["title"] for p in _panels(en)] != [p["title"] for p in _panels(pt)]


@pytest.mark.parametrize("lang", sorted(BOARDS))
def test_technical_variables_are_hidden(lang):
    variables = BOARDS[lang]["templating"]["list"]
    assert [v["name"] for v in variables] == ["datasource", "environment", "source_kind"]
    assert all(v["hide"] == 2 for v in variables)
    source_kind = variables[2]
    assert source_kind["multi"] is False and source_kind["includeAll"] is False


@pytest.mark.parametrize("lang", sorted(BOARDS))
def test_every_data_panel_has_unit_description_and_friendly_no_value(lang):
    for p in _panels(BOARDS[lang]):
        if p["type"] == "text":
            continue
        defaults = p["fieldConfig"]["defaults"]
        assert p.get("description"), p["title"]
        assert defaults.get("unit"), p["title"]
        assert defaults.get("noValue") and "≠" not in defaults["noValue"], p["title"]


def test_status_and_speed_are_shown_as_words_and_colors():
    titles = {p["title"]: p for p in _panels(BOARDS["en"])}
    status = titles["Service status"]["fieldConfig"]["defaults"]["mappings"]
    words = {opt["text"] for m in status if m["type"] == "value" for opt in m["options"].values()}
    assert words == {"Online", "Offline"}
    speed = titles["Time to start answering"]["fieldConfig"]["defaults"]["mappings"]
    assert [m["options"]["result"]["text"] for m in speed] == ["Fast", "Normal", "Slow"]


def test_measured_zero_is_only_derived_from_present_series():
    titles = {p["title"]: p for p in _panels(BOARDS["en"])}
    expr = titles["Services used in the period"]["targets"][0]["expr"]
    assert "or on() (0 * count(" in expr


def test_gpu_numbers_say_where_they_come_from():
    titles = {p["title"]: p for p in _panels(BOARDS["en"])}
    assert "inventory" in titles["GPUs dedicated to AI"]["description"].lower()
    assert "exporter" in titles["Average GPU usage"]["description"].lower()


def test_uses_a_small_set_of_visual_panel_types():
    kinds = {p["type"] for p in _panels(BOARDS["en"])}
    assert {"stat", "timeseries", "piechart", "bargauge", "gauge", "state-timeline"} <= kinds
    assert len([p for p in _panels(BOARDS["en"]) if p["type"] != "text"]) <= 17


def test_vram_is_shown_per_physical_gpu():
    titles = {p["title"]: p for p in _panels(BOARDS["en"])}
    vram = titles["VRAM in use per GPU"]
    assert "by (gpu)" in vram["targets"][0]["expr"]
    assert vram["targets"][0]["legendFormat"] == "GPU {{gpu}}"
    assert vram["gridPos"]["w"] == 24  # full-width row of dials, one per GPU


def test_gpu_health_reads_the_windowed_xid_count():
    titles = {p["title"]: p for p in _panels(BOARDS["en"])}
    health = titles["GPU health"]
    assert "inferenceops:gpu_xid_errors_window" in health["targets"][0]["expr"]
    texts = [m.get("options", {}) for m in health["fieldConfig"]["defaults"]["mappings"]]
    assert texts[0]["0"]["text"] == "No errors" and texts[1]["result"]["text"] == "GPU error"


@pytest.mark.parametrize("lang", sorted(BOARDS))
def test_hidden_source_kind_prefers_native(lang):
    # Hidden + alphabetical sort would otherwise pick "benchmark" before "native".
    source_kind = BOARDS[lang]["templating"]["list"][2]
    assert source_kind["current"] == {"text": "native", "value": "native"}
