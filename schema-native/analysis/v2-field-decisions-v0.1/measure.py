"""Compare per-field decisions with the two-group extractor on fresh five-tool requests."""

import argparse
from collections import Counter
import fcntl
import importlib.util
from importlib.metadata import version
from itertools import combinations
import json
import os
from pathlib import Path
import random

from sn import v2_dev_pilot as pilot, v2_exploratory_run as runner, v2_holdout_budget as budget


HERE = Path(__file__).resolve().parent
MULTITOOL = HERE.parent / "v2-dependency-multitool-v0.1/measure.py"
SPEC = importlib.util.spec_from_file_location("five_tool_protocol", MULTITOOL)
previous = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(previous)
CONFIG = dict(previous.CONFIG, run_id="v2-field-decisions-v0.1", port=8106,
              generation_cap=12, metadata_cap=30)
ARMS = ("two_groups", "per_field")
SEED = 281130
POLICY = (
    "Choose the one catalog tool whose description matches what the user wants done. "
    'Return one JSON object with exactly two keys, "tool" and "fields". The fields object '
    "must contain every listed field of the chosen tool exactly once. Check each field "
    'against the request. For an unconditional value use {"use":"always","value":<value>}. '
    'For a value supplied only if required use {"use":"if_required","value":<value>}. '
    'For an unspecified field use {"use":"omit"} with no value. '
    "Use the chosen tool's field names, descriptions and types. Do not invent values "
    "or decide which conditional fields are required. Return the JSON object only."
)


def inputs():
    original, fixtures, cases = previous.inputs()
    fresh = json.loads((HERE / "requests.json").read_bytes())
    if set(fresh) != set(cases) or any(f["request"] == fresh[f["id"]]["request"] for f in fixtures):
        raise ValueError("Expected six new requests on the existing catalog")
    targets = {f["id"]: f["tool"] for f in fixtures}
    for key, pair in cases.items():
        request = fresh[key]
        tool = targets[key]
        known = {"tool": tool, "always": request["base"], "only_if_required": request["conditional"]}
        for unit in pair.values():
            unit["visible"]["request"] = request["request"]
            tools = unit["visible"]["tools"]
            arguments = previous.compose(known, tools)["arguments"]
            s = next(t["parameters"] for t in tools if t["name"] == tool)
            path = previous.scope.unique_scope(s)
            validator = pilot.base.validator(s)
            conditional = request["conditional"]
            valid_subsets = []
            for count in range(len(conditional) + 1):
                for names in combinations(conditional, count):
                    values = request["base"] | {k: conditional[k] for k in names}
                    for name in reversed(path):
                        values = {name: values}
                    if validator.is_valid(values):
                        valid_subsets.append(values)
                if valid_subsets:
                    break
            if len(valid_subsets) != 1 or not pilot.base.argument_equal(arguments, valid_subsets[0]):
                raise ValueError("Each call must have one minimal valid set of supplied fields")
            unit["gold"] = {"tool": tool, "arguments": arguments}
        if pilot.base.argument_equal(pair["A"]["gold"], pair["B"]["gold"]):
            raise ValueError("Paired expected arguments must differ")
    return original, fresh, cases


def implementation():
    return previous.implementation() | {
        "field_decisions_measure.py": pilot.provenance.file_sha(__file__),
        "five_tool_fixtures.json": pilot.provenance.file_sha(MULTITOOL.with_name("fixtures.json")),
    }


def prepare(tokenizer):
    original, fresh, cases = inputs()
    profile = json.loads(pilot.checked(pilot.PROFILE, original["config"]["profile_sha256"]))
    count, calibration, template = budget.calibrated_counter(tokenizer)
    if profile != original["profile"] or template != original["template_sha256"]:
        raise ValueError("Runtime profile or template differs from the earlier catalog experiment")
    rows = []
    for key, request in fresh.items():
        views = [[previous.field_view(t) for t in cases[key][v]["visible"]["tools"]] for v in ("A", "B")]
        if views[0] != views[1] or len(views[0]) != 5:
            raise ValueError("Schema-dependent decisions must stay outside extraction")
        for arm, policy in zip(ARMS, (previous.POLICY, POLICY), strict=True):
            task = {"system_policy": policy, "request": request["request"], "tools": views[0]}
            rows.append({"request_id": f"{key}|{arm}", "expected_prompt_tokens": count(task),
                         "payload": pilot.payload({"profile": profile, "config": original["config"]}, task)})
    if len(rows) != CONFIG["generation_cap"]:
        raise ValueError("Roster differs from the hard cap")
    random.Random(SEED).shuffle(rows)
    return {"config": CONFIG, "profile": profile, "template_sha256": template, "context_tokens": 8192,
            "runtime": original["runtime"], "calibration_count": calibration, "row_order_seed": SEED,
            "rows": rows, "implementation_sha256": implementation(), "validator_version": version("jsonschema"),
            "request_sha256": pilot.provenance.file_sha(HERE / "requests.json")}


def parse_fields(content, tools):
    envelope = pilot.router.strict_loads(content)
    if not isinstance(envelope, dict) or set(envelope) != {"tool", "fields"}:
        raise ValueError("Expected tool and fields")
    tool, fields = envelope["tool"], envelope["fields"]
    if not isinstance(tool, str) or not isinstance(fields, dict):
        raise ValueError("Expected a tool name and a field object")
    selected = next((t for t in tools if t["name"] == tool), None)
    if selected is None:
        return None, "wrong_tool"
    expected = previous.field_view(selected)["fields"]
    if set(fields) != set(expected):
        return None, "incomplete_field_decisions"
    groups = {"always": {}, "only_if_required": {}}
    for name, item in fields.items():
        if not isinstance(item, dict):
            raise ValueError("Expected one decision object per field")
        use = item.get("use")
        if use == "omit" and set(item) == {"use"}:
            continue
        if use not in ("always", "if_required") or set(item) != {"use", "value"}:
            raise ValueError("Unexpected field decision or value")
        group = "always" if use == "always" else "only_if_required"
        groups[group][name] = item["value"]
    return {"tool": tool, **groups}, None


def parse(arm, reply, tools):
    if arm == "two_groups":
        return previous.parse(reply)
    if reply["finish_reason"] == "length":
        return None, "extraction_truncated"
    try:
        return parse_fields(reply["content"], tools)
    except (ValueError, TypeError, RecursionError):
        return None, "extraction_malformed"


def score(plan, replies):
    _, fresh, cases = inputs()
    if [r["request_id"] for r in replies] != [r["request_id"] for r in plan["rows"]]:
        raise ValueError("Responses differ from the locked order")
    by_key = {r["request_id"]: r for r in replies}
    details = {}
    for key, task in fresh.items():
        variants = cases[key]
        tools = variants["A"]["visible"]["tools"]
        gold = {"tool": variants["A"]["gold"]["tool"], "always": task["base"], "only_if_required": task["conditional"]}
        details[key] = {}
        for arm in ARMS:
            extracted, failure = parse(arm, by_key[f"{key}|{arm}"], tools)
            details[key][arm] = {
                "extraction_exact": pilot.base.argument_equal(extracted, gold),
                "validly_selected_right_tool": extracted is not None and extracted["tool"] == gold["tool"],
                **{v: previous.hybrid_outcome(extracted, failure, u)["outcome"] for v, u in variants.items()},
            }
    totals, paired = {}, {}
    for arm in ARMS:
        rows = [intent[arm] for intent in details.values()]
        outcomes = Counter(row[v] for row in rows for v in ("A", "B"))
        paired[arm] = [row["A"] == row["B"] == "correct" for row in rows]
        totals[arm] = {
            "exact": outcomes["correct"], "complete_pairs": sum(paired[arm]),
            "extraction_exact": sum(row["extraction_exact"] for row in rows),
            "validly_selected_right_tool": sum(row["validly_selected_right_tool"] for row in rows),
            "outcomes": dict(outcomes),
            "tokens": sum(r["usage"]["prompt_tokens"] + r["usage"]["completion_tokens"]
                          for r in replies if r["request_id"].endswith("|" + arm)),
        }
    transitions = list(zip(paired["two_groups"], paired["per_field"], strict=True))
    return {"arms": totals, "intents": len(details), "pair_wins": transitions.count((False, True)),
            "pair_losses": transitions.count((True, False)), "by_intent": details}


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
        raise ValueError("Locked configuration or implementation changed")
    pilot.checked(HERE / "requests.json", plan["request_sha256"])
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
        raise ValueError("Validator or run identity differs from the locked plan")
    ledger = directory / "request-budget.jsonl"
    completion = json.loads((directory / "COMPLETED.json").read_bytes())
    if runner.remaining(plan["rows"], directory, ledger) or pilot.port_open(CONFIG["port"]):
        raise ValueError("A complete ledger and model unload are required to score")
    if Counter(r["category"] for r in runner.records(ledger)) != {
        "benchmark": completion["generation_requests"], "readiness": completion["metadata_requests"]
    }:
        raise ValueError("Ledger differs from the completion receipt")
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
