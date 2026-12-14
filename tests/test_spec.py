"""Checks the shared spec constants are consistent (nothing can drift)."""
from backend.nl_chart import spec


def test_every_chart_has_rules():
    assert set(spec.CHART_RULES) == set(spec.ALLOWED_CHARTS)


def test_rule_values_are_valid():
    for chart, rule in spec.CHART_RULES.items():
        for role in ("category", "value", "aggregation"):
            assert rule[role] in ("required", "optional", "none"), (chart, role)
        assert rule["cat_type"] in ("any", "numeric", "categorical")
        assert rule["val_type"] in ("any", "numeric")


def test_default_aggregation_is_allowed():
    assert spec.DEFAULT_AGG in spec.ALLOWED_AGGS


def test_core_and_builder_fields_do_not_overlap():
    assert not set(spec.CORE_FIELDS) & set(spec.BUILDER_FIELDS)


def test_operators_match_design():
    assert spec.ALLOWED_OPS == ["==", "!=", ">", "<", ">=", "<="]
