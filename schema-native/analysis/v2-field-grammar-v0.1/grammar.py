"""Direct GBNF for the finite per-field extraction contract."""

from itertools import permutations
import json
from pathlib import Path
import subprocess


PRIMITIVES = {"string", "boolean"}


def literal(value):
    return json.dumps(value, ensure_ascii=True)


def json_literal(value):
    return literal(literal(value))


def member(key, value_rule):
    return f'{json_literal(key)} ws ":" ws {value_rule}'


def object_two(a, b):
    return f'"{{" ws ({a} ws "," ws {b} | {b} ws "," ws {a}) ws "}}"'


def field_grammar(catalog):
    if len({tool["name"] for tool in catalog}) != len(catalog):
        raise ValueError("Catalog tool names must be unique")
    rules = [
        "root ::= ws (" + " | ".join(f"tool-{i}" for i in range(len(catalog))) + ") ws",
        r'ws ::= [ \t\r\n]{0,12}',
        r'json-string ::= "\"" ([^"\\\x00-\x1F] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4}))* "\""',
        r'json-boolean ::= "true" | "false"',
        f'tag-present ::= {json_literal("always")} | {json_literal("if_required")}',
    ]
    for kind in sorted(PRIMITIVES):
        omit = f'"{{" ws {member("use", json_literal("omit"))} ws "}}"'
        value = object_two(member("use", "tag-present"), member("value", f"json-{kind}"))
        rules.append(f"decision-{kind} ::= {omit} | {value}")
    for i, tool in enumerate(catalog):
        fields = [(name, schema["type"]) for name, schema in sorted(tool["fields"].items())]
        if not 1 <= len(fields) <= 5 or any(kind not in PRIMITIVES for _, kind in fields):
            raise ValueError("Only the tested string/boolean field rosters are supported")
        root_mask = (1 << len(fields)) - 1
        table = f'"{{" ws fields-{i}-{root_mask} ws "}}"'
        rules.append(f'tool-{i} ::= {object_two(member("tool", json_literal(tool["name"])), member("fields", table))}')
        for mask in range(1, root_mask + 1):
            alternatives = []
            for f, (name, kind) in enumerate(fields):
                bit = 1 << f
                if not mask & bit:
                    continue
                suffix = f' ws "," ws fields-{i}-{mask ^ bit}' if mask != bit else ""
                alternatives.append(member(name, f"decision-{kind}") + suffix)
            rules.append(f"fields-{i}-{mask} ::= " + " | ".join(alternatives))
    return "\n".join(rules) + "\n"


def audit(helper, source, samples):
    result = subprocess.run([str(Path(helper).resolve())],
                            input=json.dumps({"grammar": source, "samples": samples}),
                            capture_output=True, text=True, check=True, timeout=90)
    evidence = json.loads(result.stdout)
    for key in ("accepts", "legal_prefixes"):
        if len(evidence[key]) != len(samples) or any(type(value) is not bool for value in evidence[key]):
            raise ValueError("Native grammar helper returned malformed evidence")
    return evidence


def witnesses(catalog):
    good, bad = [], []
    for tool in catalog:
        name = tool["name"]
        fields = list(tool["fields"])
        values = {key: ("probe \"text\"" if spec["type"] == "string" else False)
                  for key, spec in tool["fields"].items()}
        decisions = {key: {"use": "always", "value": value} for key, value in values.items()}
        for order in permutations(fields):
            for outer_reverse in (False, True):
                ordered = {key: ({"value": decisions[key]["value"], "use": "always"}
                                 if outer_reverse else decisions[key]) for key in order}
                call = {"fields": ordered, "tool": name} if outer_reverse else {"tool": name, "fields": ordered}
                good.append(json.dumps(call, separators=(",", ":")))
        key = fields[0]
        allowed = decisions | {key: {"use": "omit"}}
        good.append(json.dumps({"tool": name, "fields": allowed}, indent=2))
        good.append(json.dumps({"tool": name, "fields": decisions | {
            key: {"use": "if_required", "value": values[key]}}}))
        wrong_fields = [
            {k: v for k, v in decisions.items() if k != key},
            decisions | {"unknown_property": {"use": "omit"}},
            decisions | {key: {"use": "omit", "value": values[key]}},
            decisions | {key: {"use": "required", "value": values[key]}},
            decisions | {key: {"use": "always"}},
            decisions | {key: values[key]},
            decisions | {key: json.dumps(decisions[key])},
            decisions | {key: {"use": "always", "value": "wrong type" if values[key] is False else False}},
        ]
        bad.extend(json.dumps({"tool": name, "fields": field_values}) for field_values in wrong_fields)
        valid = json.dumps({"tool": name, "fields": decisions})
        duplicate = json.dumps(key) + ": " + json.dumps(decisions[key])
        bad.append(valid[:-2] + ", " + duplicate + "}}")
        bad.append(json.dumps({"tool": "unknown_tool", "fields": decisions}))
    return good, bad
