"""Compare direct five-tool calls with tool selection and deterministic dependency resolution."""

import argparse
from collections import Counter
import fcntl
import importlib.util
from importlib.metadata import version
import json
import os
from pathlib import Path
import random

from sn import v2_dependency_resolution as resolution, v2_dependency_scope as scope
from sn import v2_dev_pilot as pilot, v2_exploratory_run as runner, v2_holdout_budget as budget


HERE = Path(__file__).resolve().parent
ONE_TOOL = HERE.parent / "v2-dependency-scope-v0.1/measure.py"
SPEC = importlib.util.spec_from_file_location("single_tool_protocol", ONE_TOOL)
one_tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(one_tool)
CONFIG = dict(one_tool.CONFIG, run_id="v2-dependency-multitool-v0.1", port=8105)
SEED = 281129
POLICY = (
    "Choose the one catalog tool whose description matches what the user wants done. "
    'Return one JSON object with exactly three keys, "tool", "always", and "only_if_required". '
    "Use the chosen tool's field names, descriptions and types to extract the values. "
    "The two groups are objects mapping names to values. Put unconditional values in always "
    "and values authorized only when required in only_if_required. Keep the groups disjoint. "
    "Do not supply missing values or decide which conditional fields are required. "
    "Return the JSON object only."
)


def field_view(tool):
    schema = tool["parameters"]
    fields = resolution.object_scope(schema, scope.unique_scope(schema))["properties"]
    return {"name": tool["name"], "description": tool["description"], "fields": fields}


def inputs():
    original, _, policy = one_tool.previous.previous.sources()
    fixtures = json.loads((HERE / "fixtures.json").read_bytes())
    if len(fixtures) != 6 or len({f["id"] for f in fixtures}) != 6 or len({f["tool"] for f in fixtures}) != 6:
        raise ValueError("Expected six distinct tasks and tools")
    own = {}
    for fixture in fixtures:
        key = fixture["id"]
        for variant in ("A", "B"):
            unit, _ = one_tool.previous.unit(fixture, variant, policy)
            unit["visible"]["request"] = fixture["request"]
            tool = one_tool.catalog(unit)
            tool["description"] = fixture["description"]
            fields = field_view(tool)["fields"]
            if set(fields) != fixture["definitions"].keys():
                raise ValueError("Catalog fields and descriptions do not match")
            for field, node in fields.items():
                node["description"] = fixture["definitions"][field]
            own[key, variant] = unit

    cases = {}
    for index, fixture in enumerate(fixtures):
        key = fixture["id"]
        # Use four of the other five jobs. Rotate the target through catalog positions.
        decoys = [f for f in fixtures if f["id"] != key]
        del decoys[index % len(decoys)]
        cases[key] = {}
        for variant in ("A", "B"):
            unit = own[key, variant]
            target = one_tool.catalog(unit)
            catalog = [one_tool.catalog(own[f["id"], "A"]) for f in decoys]
            catalog.insert(index % 5, target)
            cases[key][variant] = {**unit, "visible": {**unit["visible"], "tools": catalog}}
    return original, fixtures, cases


def implementation():
    return one_tool.implementation() | {"dependency_multitool_measure.py": pilot.provenance.file_sha(__file__)}


def prepare(tokenizer):
    original, fixtures, cases = inputs()
    profile = json.loads(pilot.checked(pilot.PROFILE, original["config"]["profile_sha256"]))
    count, calibration, template = budget.calibrated_counter(tokenizer)
    if profile != original["profile"] or template != original["template_sha256"]:
        raise ValueError("Runtime profile or template differs from previous comparison")
    rows = []
    for fixture in fixtures:
        key = fixture["id"]
        versions = cases[key]
        requests = [versions[v]["visible"]["request"] for v in ("A", "B")]
        views = [[field_view(t) for t in versions[v]["visible"]["tools"]] for v in ("A", "B")]
        if requests[0] != requests[1] or views[0] != views[1] or len(views[0]) != 5:
            raise ValueError("The paired version-independent catalog or request differs")
        schemas = [next(t["parameters"] for t in versions[v]["visible"]["tools"] if t["name"] == fixture["tool"])
                   for v in ("A", "B")]
        gold = [versions[v]["gold"]["arguments"] for v in ("A", "B")]
        if [[pilot.base.validator(s).is_valid(y) for y in gold] for s in schemas] != [[True, False], [True, True]]:
            raise ValueError("The target versions must vary field necessity")
        by_value = {"always": fixture["base"], "only_if_required": fixture["conditional"]}
        if any(not pilot.base.argument_equal(resolution.resolve(s, {**by_value, "path": scope.unique_scope(s)}), y)
               for s, y in zip(schemas, gold, strict=True)):
            raise ValueError("The known-input control must resolve both versions")
        # The catalog view contains no dependency rules, gold label or target indicator.
        extract = {"system_policy": POLICY, "request": requests[0], "tools": views[0]}
        for arm, task in (("raw_A", versions["A"]["visible"]), ("raw_B", versions["B"]["visible"]), ("extract", extract)):
            rows.append({"request_id": f"{key}|{arm}", "expected_prompt_tokens": count(task),
                         "payload": pilot.payload({"profile": profile, "config": original["config"]}, task)})
    if len(rows) != CONFIG["generation_cap"]:
        raise ValueError("Roster differs from the hard cap")
    random.Random(SEED).shuffle(rows)
    return {"config": CONFIG, "profile": profile, "template_sha256": template, "context_tokens": 8192,
            "runtime": original["runtime"], "calibration_count": calibration, "row_order_seed": SEED,
            "rows": rows, "implementation_sha256": implementation(), "validator_version": version("jsonschema"),
            "fixture_sha256": pilot.provenance.file_sha(HERE / "fixtures.json")}


def parse(reply):
    if reply["finish_reason"] == "length":
        return None, "extraction_truncated"
    try:
        value = pilot.router.strict_loads(reply["content"])
        if not isinstance(value, dict) or set(value) != {"tool", "always", "only_if_required"}:
            raise ValueError("Unexpected extraction envelope")
        tool = value.pop("tool")
        if not isinstance(tool, str):
            raise ValueError("Tool must be a string")
        values = scope.parse_values(pilot.base.serialized(value))
    except (ValueError, TypeError, RecursionError):
        return None, "extraction_malformed"
    return {"tool": tool, **values}, None


def compose(extracted, catalog):
    # Only the selected tool and model-emitted values determine the produced call.
    name = extracted["tool"]
    schema = next((t["parameters"] for t in catalog if t["name"] == name), None)
    if schema is None:
        raise resolution.ResolutionError("Selected tool is outside the catalog")
    data = {"path": scope.unique_scope(schema), "always": extracted["always"],
            "only_if_required": extracted["only_if_required"]}
    return {"tool": name, "arguments": resolution.resolve(schema, data)}


def hybrid_outcome(extracted, failure, unit):
    if failure:
        return {"outcome": failure, "tool_matches": False}
    tool_matches = extracted["tool"] == unit["gold"]["tool"]
    try:
        call = compose(extracted, unit["visible"]["tools"])
    except resolution.ResolutionError:
        return {"outcome": "resolution_rejected" if tool_matches else "wrong_tool",
                "tool_matches": tool_matches}
    return pilot.score(unit, pilot.base.serialized(call), "stop")


def score(plan, replies):
    _, fixtures, cases = inputs()
    if [r["request_id"] for r in replies] != [r["request_id"] for r in plan["rows"]]:
        raise ValueError("Responses differ from the locked order")
    by_key = {r["request_id"]: r for r in replies}
    details = {}
    for fixture in fixtures:
        key = fixture["id"]
        extracted, failure = parse(by_key[key + "|extract"])
        known = {"tool": fixture["tool"], "always": fixture["base"], "only_if_required": fixture["conditional"]}
        row = {"tool_selected_exact": bool(extracted and extracted["tool"] == known["tool"]),
               "extraction_exact": pilot.base.argument_equal(extracted, known)}
        for variant, unit in cases[key].items():
            raw = by_key[f"{key}|raw_{variant}"]
            row[variant] = {"raw": pilot.score(unit, raw["content"], raw["finish_reason"]),
                            "hybrid": hybrid_outcome(extracted, failure, unit),
                            "known_inputs": hybrid_outcome(known, None, unit)}
        details[key] = row

    totals = {}
    pairs = {}
    for arm in ("raw", "hybrid", "known_inputs"):
        results = [[r[v][arm] for v in ("A", "B")] for r in details.values()]
        outcomes = Counter(cell["outcome"] for pair in results for cell in pair)
        pairs[arm] = [all(cell["outcome"] == "correct" for cell in pair) for pair in results]
        totals[arm] = {"exact": outcomes["correct"], "complete_pairs": sum(pairs[arm]),
                       "right_tool": sum(cell.get("tool_matches", False) for pair in results for cell in pair),
                       "required_exact": sum(a["outcome"] == "correct" for a, _ in results),
                       "optional_exact": sum(b["outcome"] == "correct" for _, b in results),
                       "outcomes": dict(outcomes)}

    paired = list(zip(pairs["raw"], pairs["hybrid"], strict=True))
    traffic = Counter()
    for r in replies:
        arm = "extract" if r["request_id"].endswith("|extract") else "raw"
        traffic[arm] += sum(r["usage"][k] for k in ("prompt_tokens", "completion_tokens"))
    return {"arms": totals, "by_intent": details, "intents": len(details), "traffic": dict(traffic),
            "extracted_right_tool": sum(r["tool_selected_exact"] for r in details.values()),
            "extraction_exact": sum(r["extraction_exact"] for r in details.values()),
            "pair_wins": paired.count((False, True)), "pair_losses": paired.count((True, False))}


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
        raise ValueError("Locked configuration or code changed")
    pilot.checked(HERE / "fixtures.json", plan["fixture_sha256"])
    directory = runner.RUNS / CONFIG["run_id"]
    identity = {"config": CONFIG, "plan_sha256": args.sha256, "runtime": plan["runtime"]}
    profile = plan["profile"]
    if args.command == "run":
        if pilot.preflight.runtime(profile, str(pilot.model_path(profile)), str(pilot.LLAMA)) != plan["runtime"]:
            raise ValueError("Runtime differs from the sealed model profile")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (directory / "writer.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            runner.execute(directory, CONFIG, plan, profile, plan["rows"], identity)
        return
    if identity != json.loads((directory / "manifest.json").read_bytes()) or version("jsonschema") != plan["validator_version"]:
        raise ValueError("The validator or run identity differs from the sealed plan")
    ledger = directory / "request-budget.jsonl"
    completion = json.loads((directory / "COMPLETED.json").read_bytes())
    if runner.remaining(plan["rows"], directory, ledger) or pilot.port_open(CONFIG["port"]):
        raise ValueError("A complete ledger and model unload are required to score")
    if Counter(r["category"] for r in runner.records(ledger)) != {
        "benchmark": completion["generation_requests"], "readiness": completion["metadata_requests"]
    }:
        raise ValueError("Completion counts differ from the ledger")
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
