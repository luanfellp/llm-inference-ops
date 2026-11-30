"""Offline guard: every dashboard expression must be fully resolvable before it reaches
Prometheus. Catches unknown variables in pytest instead of only in the demo integration run."""

import json

from inferenceops.render.dashboards import render_dashboards
from tests.dashboard_vars import substitute, unresolved


def _panels(nodes):
    for panel in nodes:
        yield panel
        yield from _panels(panel.get("panels", []))


def test_every_dashboard_expression_resolves_all_variables():
    for name, content in render_dashboards().items():
        for p in _panels(json.loads(content)["panels"]):
            for t in p.get("targets", []):
                assert not unresolved(substitute(t["expr"])), (name, t["expr"])


def test_grafana_builtin_range_is_substituted():
    assert substitute("increase(x[$__range])") == "increase(x[1h])"
