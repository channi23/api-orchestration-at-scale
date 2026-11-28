"""Derive the single dependency scope for the direct-object fixture subset."""

from . import v2_authoring as authoring
from . import v2_dependency_resolution as resolution


UNSUPPORTED = frozenset({
    "$ref", "$dynamicRef", "$recursiveRef", "allOf", "anyOf", "oneOf", "not",
    "if", "then", "else", "dependentSchemas", "dependencies", "patternProperties",
    "items", "prefixItems", "contains", "unevaluatedItems", "unevaluatedProperties",
})


def dependency_paths(schema, path=()):
    if not isinstance(schema, dict):
        return
    if UNSUPPORTED.intersection(schema):
        raise resolution.ResolutionError("The schema has rules outside the direct-object subset")
    if "dependentRequired" in schema:
        if schema.get("type") != "object":
            raise resolution.ResolutionError("The dependency scope must be an explicit object")
        yield list(path)
    for name, child in schema.get("properties", {}).items():
        yield from dependency_paths(child, (*path, name))


def unique_scope(schema):
    paths = list(dependency_paths(schema))
    if len(paths) != 1:
        raise resolution.ResolutionError("Expected exactly one dependency scope")
    resolution.object_scope(schema, paths[0])
    return paths[0]


def parse_values(content):
    reply = authoring.strict_loads(content)
    if not isinstance(reply, dict) or set(reply) != {"always", "only_if_required"}:
        raise resolution.ResolutionError("Expected exactly the two value groups")
    always, conditional = reply["always"], reply["only_if_required"]
    if not isinstance(always, dict) or not isinstance(conditional, dict) or always.keys() & conditional.keys():
        raise resolution.ResolutionError("Expected disjoint objects containing supplied values")
    return reply
