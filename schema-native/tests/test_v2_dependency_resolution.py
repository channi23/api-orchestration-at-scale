import pytest

from sn import v2_dependency_resolution as resolution


def schema(rules):
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {"flag": {"type": "boolean"}, "reason": {"type": "string"},
                       "count": {"type": "integer", "default": 3}},
        "required": ["flag"],
        "dependentRequired": rules,
        "additionalProperties": False,
    }


def test_false_presence_and_transitive_cycle():
    original = schema({"flag": ["reason"], "reason": ["count"], "count": ["reason"]})
    extracted = resolution.parse_extraction(
        '{"path":[],"always":{"flag":false},"only_if_required":{"reason":"sample","count":2}}'
    )

    assert resolution.resolve(original, extracted) == {"flag": False, "reason": "sample", "count": 2}
    assert resolution.resolve(schema({"reason": ["count"]}), extracted) == {"flag": False}


def test_nested_path_stays_in_its_scope():
    original = {"type": "object", "properties": {"nested": schema({"flag": ["reason"]})},
                "required": ["nested"], "additionalProperties": False}
    extracted = resolution.parse_extraction(
        '{"path":["nested"],"always":{"flag":false},"only_if_required":{"reason":"sample","count":2}}'
    )

    assert resolution.resolve(original, extracted) == {"nested": {"flag": False, "reason": "sample"}}


def test_missing_required_value_does_not_insert_default():
    extracted = resolution.parse_extraction('{"path":[],"always":{"flag":true},"only_if_required":{}}')

    with pytest.raises(resolution.ResolutionError, match="required value was not supplied"):
        resolution.resolve(schema({"flag": ["count"]}), extracted)


def test_rules_preserve_raw_types():
    extracted = resolution.parse_extraction(
        '{"path":[],"always":{"flag":true},"only_if_required":{"count":"2"}}'
    )

    with pytest.raises(resolution.ResolutionError, match="fails the raw schema"):
        resolution.resolve(schema({"flag": ["count"]}), extracted)


def test_rejects_duplicate_members_and_overlapping_groups():
    with pytest.raises(ValueError, match="duplicate key"):
        resolution.parse_extraction('{"path":[],"always":{"flag":false,"flag":true},"only_if_required":{}}')
    with pytest.raises(resolution.ResolutionError, match="disjoint"):
        resolution.parse_extraction('{"path":[],"always":{"flag":false},"only_if_required":{"flag":true}}')
