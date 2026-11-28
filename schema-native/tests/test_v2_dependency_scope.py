import pytest

from sn import v2_dependency_resolution as resolution, v2_dependency_scope as scope


def test_finds_root_and_nested_object_paths():
    node = {"type": "object", "dependentRequired": {"flag": ["reason"]}}
    assert scope.unique_scope(node) == []
    schema = {"type": "object", "properties": {
        "profile": {"type": "object", "properties": {"export": node}}
    }}
    assert scope.unique_scope(schema) == ["profile", "export"]


def test_scope_ambiguity_and_absence_are_rejected():
    node = {"type": "object", "dependentRequired": {"flag": ["reason"]}}
    with pytest.raises(resolution.ResolutionError, match="exactly one"):
        scope.unique_scope({"type": "object"})
    with pytest.raises(resolution.ResolutionError, match="exactly one"):
        scope.unique_scope({"type": "object", "properties": {"left": node, "right": node}})


def test_ref_and_branch_are_outside_the_supported_subset():
    for schema in ({"$ref": "#/$defs/node"}, {"oneOf": [{"type": "object"}]}):
        with pytest.raises(resolution.ResolutionError, match="outside the direct-object subset"):
            scope.unique_scope({"type": "object", "properties": {"arg": schema}})


def test_parser_keeps_false_and_rejects_model_control_of_scope():
    values = scope.parse_values('{"always":{"flag":false},"only_if_required":{"reason":"sample"}}')
    assert values["always"]["flag"] is False
    with pytest.raises(resolution.ResolutionError, match="exactly the two value groups"):
        scope.parse_values('{"path":[],"always":{"flag":false},"only_if_required":{}}')
    with pytest.raises(resolution.ResolutionError, match="disjoint objects"):
        scope.parse_values('{"always":["flag"],"only_if_required":{}}')
