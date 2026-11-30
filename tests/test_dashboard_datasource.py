"""Dashboards must not hard-code a datasource UID: importing into an existing Grafana where
`prometheus` is another server would silently query the wrong data."""

import json

import pytest

from inferenceops.render.dashboards import render_dashboards

DASHBOARDS = {name: json.loads(text) for name, text in render_dashboards().items()}


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


@pytest.mark.parametrize("name", sorted(DASHBOARDS))
def test_dashboard_selects_datasource_through_a_variable(name):
    variables = DASHBOARDS[name]["templating"]["list"]
    assert variables[0]["name"] == "datasource"
    assert variables[0]["type"] == "datasource"
    assert variables[0]["query"] == "prometheus"


@pytest.mark.parametrize("name", sorted(DASHBOARDS))
def test_no_hard_coded_datasource_uid(name):
    uids = {n["datasource"]["uid"] for n in _walk(DASHBOARDS[name])
            if isinstance(n.get("datasource"), dict) and "uid" in n["datasource"]}
    assert uids == {"${datasource}"}
