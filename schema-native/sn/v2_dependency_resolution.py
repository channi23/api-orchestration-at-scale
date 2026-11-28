"""Resolve local object presence dependencies from explicitly supplied candidate values."""

from . import v2_authoring as authoring


class ResolutionError(ValueError):
    """The extracted inputs cannot safely produce a complete argument object."""


def parse_extraction(content):
    parsed = authoring.strict_loads(content)
    if not isinstance(parsed, dict) or set(parsed) != {"path", "always", "only_if_required"}:
        raise ResolutionError("Expected path, always and only_if_required")
    path, always, conditional = (parsed[k] for k in ("path", "always", "only_if_required"))
    if not isinstance(path, list) or not all(isinstance(key, str) for key in path):
        raise ResolutionError("Expected a list of property names for path")
    if not isinstance(always, dict) or not isinstance(conditional, dict) or always.keys() & conditional.keys():
        raise ResolutionError("Expected disjoint argument objects")
    return parsed


def object_scope(schema, path):
    scope = schema
    for key in path:
        if not isinstance(scope, dict) or scope.get("type") != "object" or key not in scope.get("properties", {}):
            raise ResolutionError("The extracted object path is absent")
        scope = scope["properties"][key]
    if not isinstance(scope, dict) or scope.get("type") != "object":
        raise ResolutionError("The extracted scope is not an object")
    return scope


def resolve(schema, extracted):
    """Compute the least set of arguments satisfying local required/dependentRequired rules.

    Final validation checks the original schema. Callers supply the request's explicit
    fields and its separate pool of fields authorized only when required.
    """
    path = extracted["path"]
    scope = object_scope(schema, path)
    selected = dict(extracted["always"])
    candidates = extracted["only_if_required"]
    if (selected.keys() | candidates.keys()) - scope.get("properties", {}).keys():
        raise ResolutionError("An extracted field is undeclared")
    deps = scope.get("dependentRequired", {})
    required = set(scope.get("required", []))
    while True:
        required.update(key for trigger in selected for key in deps.get(trigger, []))
        missing = required - selected.keys()
        if not missing:
            break
        if missing - candidates.keys():
            raise ResolutionError("A required value was not supplied")
        selected.update((key, candidates[key]) for key in sorted(missing))

    arguments = selected
    for key in reversed(path):
        arguments = {key: arguments}
    if not authoring.validator(schema).is_valid(arguments):
        raise ResolutionError("The resolved argument object fails the raw schema")
    return arguments
