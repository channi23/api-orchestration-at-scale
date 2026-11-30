"""Measure prospective schema-derived object scope on fresh prose requests."""

import argparse
from collections import Counter
import fcntl
from importlib.metadata import version
import importlib.util
import json
import os
from pathlib import Path
import random

from sn import v2_dependency_resolution as resolution, v2_dependency_scope as scope
from sn import v2_dev_pilot as pilot, v2_exploratory_run as runner, v2_holdout_budget as budget


HERE = Path(__file__).resolve().parent
TRANSFER = HERE.parent / "v2-dependency-transfer-v0.1/measure.py"
SPEC = importlib.util.spec_from_file_location("dependency_transfer", TRANSFER)
previous = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(previous)
CONFIG = dict(previous.CONFIG, run_id="v2-dependency-scope-v0.1", port=8104,
              generation_cap=18, metadata_cap=42)
SEED = 281128
POLICY = (
    "Extract arguments from the request using the field names and meanings listed below. "
    'Return one JSON object with exactly two keys, "always" and "only_if_required". '
    "Put values to use unconditionally in always. Put values that the user says to include "
    "only when required in only_if_required. Both groups must be JSON objects mapping field "
    "names to values. Keep the groups disjoint and use the declared value types. "
    "Do not supply unspecified fields or decide which conditional fields are required. "
    "Return only the object."
)


def catalog(unit):
    return unit["visible"]["tools"][0]


def inputs():
    original, _, policy = previous.previous.sources()
    fixtures = json.loads((HERE / "fixtures.json").read_bytes())
    if len(fixtures) != 6 or len({f["id"] for f in fixtures}) != 6:
        raise ValueError("Expected six fresh intents")
    cases = {}
    for fixture in fixtures:
        variants = {}
        for variant in ("A", "B"):
            unit, _ = previous.unit(fixture, variant, policy)
            unit["visible"]["request"] = fixture["request"]
            schema = catalog(unit)["parameters"]
            path = scope.unique_scope(schema)
            fields = resolution.object_scope(schema, path)["properties"]
            if set(fields) != set(fixture["definitions"]):
                raise ValueError("A field description is missing or unexpected")
            for name, node in fields.items():
                node["description"] = fixture["definitions"][name]
            variants[variant] = unit
        cases[fixture["id"]] = variants
    return original, fixtures, cases


def implementation():
    return previous.implementation() | {
        "dependency_scope_measure.py": pilot.provenance.file_sha(__file__),
        "v2_dependency_resolution.py": pilot.provenance.file_sha(resolution.__file__),
        "v2_dependency_scope.py": pilot.provenance.file_sha(scope.__file__),
    }


def prepare(tokenizer):
    original, fixtures, cases = inputs()
    profile = json.loads(pilot.checked(pilot.PROFILE, original["config"]["profile_sha256"]))
    count, calibration, template = budget.calibrated_counter(tokenizer)
    if profile != original["profile"] or template != original["template_sha256"]:
        raise ValueError("Model profile differs from the prior dependency experiment")
    rows = []
    for fixture in fixtures:
        key = fixture["id"]
        variants = cases[key]
        a, b = variants["A"], variants["B"]
        sa, sb = [catalog(u)["parameters"] for u in (a, b)]
        fields = [resolution.object_scope(s, scope.unique_scope(s))["properties"] for s in (sa, sb)]
        if a["visible"]["request"] != b["visible"]["request"] or fields[0] != fields[1]:
            raise ValueError("The extraction must be version-independent")
        gold = [u["gold"]["arguments"] for u in (a, b)]
        if [[pilot.base.validator(s).is_valid(g) for g in gold] for s in (sa, sb)] != [[True, False], [True, True]]:
            raise ValueError("Expected a presence-required versus optional pair")
        known = {"always": fixture["base"], "only_if_required": fixture["conditional"]}
        if any(not pilot.base.argument_equal(resolution.resolve(s, {**known, "path": scope.unique_scope(s)}), g)
               for s, g in zip((sa, sb), gold, strict=True)):
            raise ValueError("Schema-derived resolution disagrees with the validated fixture answer")

        # Give the extractor only local field descriptions and types. Closure and
        # scope use the schema later, with no fixture metadata in the resolver.
        hint = json.dumps(fields[0], sort_keys=True, ensure_ascii=False)
        extract = {"system_policy": POLICY + "\n\nFields (JSON):\n" + hint,
                   "request": fixture["request"], "tools": []}
        for arm, task in (("raw_A", a["visible"]), ("raw_B", b["visible"]), ("extract", extract)):
            rows.append({"request_id": f"{key}|{arm}", "expected_prompt_tokens": count(task),
                         "payload": pilot.payload({"profile": profile, "config": original["config"]}, task)})
    if len(rows) != CONFIG["generation_cap"]:
        raise ValueError("Planned roster differs from the generation cap")
    random.Random(SEED).shuffle(rows)
    return {"config": CONFIG, "context_tokens": 8192, "template_sha256": template, "runtime": original["runtime"],
            "row_order_seed": SEED, "profile": profile, "rows": rows,
            "calibration_count": calibration, "validator_version": version("jsonschema"),
            "fixture_sha256": pilot.provenance.file_sha(HERE / "fixtures.json"), "implementation_sha256": implementation()}


def extract_values(reply):
    if reply["finish_reason"] == "length":
        return None, "extraction_truncated"
    try:
        return scope.parse_values(reply["content"]), None
    except (ValueError, TypeError, RecursionError):
        return None, "extraction_malformed"


def hybrid_outcome(unit, values):
    schema = catalog(unit)["parameters"]
    try:
        arguments = resolution.resolve(schema, {**values, "path": scope.unique_scope(schema)})
    except resolution.ResolutionError:
        return "resolution_rejected"
    return "correct" if pilot.base.argument_equal(arguments, unit["gold"]["arguments"]) else "valid_wrong_arguments"


def score(plan, replies):
    _, fixtures, cases = inputs()
    if [r["request_id"] for r in replies] != [r["request_id"] for r in plan["rows"]]:
        raise ValueError("Responses differ from the locked order")
    by_key = {r["request_id"]: r for r in replies}
    details = {}
    for fixture in fixtures:
        key = fixture["id"]
        values, error = extract_values(by_key[key + "|extract"])
        known = {"always": fixture["base"], "only_if_required": fixture["conditional"]}
        details[key] = {"value_groups_exact": values is not None and pilot.base.argument_equal(values, known)}
        for variant, unit in cases[key].items():
            raw = by_key[f"{key}|raw_{variant}"]
            details[key][variant] = {
                "raw": pilot.score(unit, raw["content"], raw["finish_reason"])["outcome"],
                "hybrid": error or hybrid_outcome(unit, values),
                "known_values": hybrid_outcome(unit, known),
            }
    scores = {}
    complete_pairs = {}
    for arm in ("raw", "hybrid", "known_values"):
        pairs = [[d[v][arm] for v in ("A", "B")] for d in details.values()]
        outcomes = Counter(result for pair in pairs for result in pair)
        complete_pairs[arm] = [pair == ["correct", "correct"] for pair in pairs]
        scores[arm] = {"exact": outcomes["correct"], "complete_pairs": sum(complete_pairs[arm]),
                       "required_exact": sum(a == "correct" for a, _ in pairs),
                       "optional_exact": sum(b == "correct" for _, b in pairs), "outcomes": dict(outcomes)}
    aligned = list(zip(complete_pairs["raw"], complete_pairs["hybrid"], strict=True))
    return {"intents": len(fixtures), "arms": scores, "by_intent": details,
            "extraction_exact": sum(d["value_groups_exact"] for d in details.values()),
            "pair_wins": aligned.count((False, True)), "pair_losses": aligned.count((True, False)),
            "traffic": {
                arm: sum(r["usage"]["prompt_tokens"] + r["usage"]["completion_tokens"]
                         for r in replies if r["request_id"].split("|")[1] in arms)
                for arm, arms in {"raw": {"raw_A", "raw_B"}, "extraction": {"extract"}}.items()
            }}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "run", "report"))
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--tokenizer", type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    os.umask(0o077)
    if args.command == "prepare":
        if not args.tokenizer:
            parser.error("prepare requires --tokenizer")
        plan = pilot.encode(prepare(args.tokenizer))
        with args.plan.open("xb") as output:
            output.write(plan)
        print(pilot.base.digest(plan))
        return
    if not args.sha256:
        parser.error("run and report require the locked --sha256")
    plan = json.loads(pilot.checked(args.plan, args.sha256))
    if plan["config"] != CONFIG or plan["implementation_sha256"] != implementation():
        raise ValueError("Locked runner or configuration changed")
    pilot.checked(HERE / "fixtures.json", plan["fixture_sha256"])
    directory = runner.RUNS / CONFIG["run_id"]
    identity = {"config": CONFIG, "plan_sha256": args.sha256, "runtime": plan["runtime"]}
    profile = plan["profile"]
    if args.command == "run":
        if pilot.preflight.runtime(profile, str(pilot.model_path(profile)), str(pilot.LLAMA)) != plan["runtime"]:
            raise ValueError("Runtime differs from the sealed profile")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (directory / "writer.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            runner.execute(directory, CONFIG, plan, profile, plan["rows"], identity)
        return
    if identity != json.loads((directory / "manifest.json").read_bytes()) or version("jsonschema") != plan["validator_version"]:
        raise ValueError("Run identity or validator differs from the sealed plan")
    ledger = directory / "request-budget.jsonl"
    completion = json.loads((directory / "COMPLETED.json").read_bytes())
    if runner.remaining(plan["rows"], directory, ledger) or pilot.port_open(CONFIG["port"]):
        raise ValueError("All responses and server unload are required before scoring")
    if Counter(row["category"] for row in runner.records(ledger)) != {
        "benchmark": completion["generation_requests"], "readiness": completion["metadata_requests"]
    }:
        raise ValueError("Ledger counters differ from the completion receipt")
    events = [e for p in sorted(directory.glob("segment-*/resource-events.jsonl")) for e in runner.records(p)]
    samples = [e for e in events if e["event"] == "resource_sample"]
    if events[-1]["event"] != "server_unloaded" or not samples:
        raise ValueError("Server unload or resource evidence missing")
    result = score(plan, runner.records(directory / "results.jsonl"))
    result.update({"request_counts": completion, "resource_samples": len(samples),
                   "pressure_levels": sorted({e["memory_pressure_dispatch_level"] for e in samples}),
                   "thermal_states": sorted({e["thermal_state"] for e in samples}),
                   "max_system_swapout_growth_bytes": max(e["system_swapout_growth_bytes"] for e in samples),
                   "input_sha256": {"plan": args.sha256, "responses": pilot.provenance.file_sha(directory / "results.jsonl"),
                                    "ledger": pilot.provenance.file_sha(ledger)}})
    print(pilot.encode(result).decode(), end="")


if __name__ == "__main__":
    main()
