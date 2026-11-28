"""Prepare, run and score the six-intent tuple presentation replication."""

import argparse
from collections import Counter
import fcntl
from importlib.metadata import version
from itertools import permutations, product
import json
import os
from pathlib import Path
import random

from sn import v2_dev_pilot as pilot, v2_exploratory_run as runner, v2_holdout_budget as budget


HERE = Path(__file__).resolve().parent
SOURCE = runner.RUNS / "v2-keyword-control-v0.1/manifest.json"
SOURCE_SHA = "c65bd8ccc492e16e3548c13d1dde9d41473974051b9b2f3a4171db8f3dc119e4"
CONFIG = {
    "run_id": "v2-tuple-replication-v0.1", "port": 8101, "generation_cap": 96, "metadata_cap": 198,
    "request_cooldown_seconds": 2, "require_normal_memory_pressure": True,
    "require_acceptable_thermal_state": True, "max_system_swapout_growth_bytes": 2**30,
}
ARMS = ("raw", "format_only", "schema_reminder", "slot_summary")
SEED = 281126
FORMAT_NOTE = "Return one JSON object. Leave out wrappers and commentary."
SCHEMA_NOTE = "Read the tool's supplied JSON Schema before returning the call."
NOTE_SUFFIXES = (
    "", " Return the tool call.", " Use the specified output format.",
    " The response should contain a single JSON object.",
    " Keep the final response in the specified JSON object format.",
    " Return only the tool call in the requested format.",
    " The full response must be one JSON object for the requested call.",
    " Use the JSON object format described in the system instructions for your final response.",
    " The final response must consist of exactly one JSON object with no surrounding prose.",
)


def case(fixture, variant, mention, policy):
    fields = fixture["fields"]
    slots = fields if variant == "A" else fields[::-1]
    mentions = fields if mention == "forward" else fields[::-1]
    schema = {"type": "array", "prefixItems": [f["schema"] for f in slots],
              "items": False, "minItems": len(slots)}
    arguments = [f["value"] for f in slots]
    for key in reversed(fixture["path"]):
        schema = {"type": "object", "properties": {key: schema},
                  "required": [key], "additionalProperties": False}
        arguments = {key: arguments}
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    visible = {
        "system_policy": policy,
        "request": ("Use the schema to place " + ", ".join(f["text"] for f in mentions)
                    + " into the tuple. The schema defines the positions."),
        "tools": [{"name": fixture["tool"], "description": fixture["description"], "parameters": schema}],
    }
    gold = {"tool": fixture["tool"], "arguments": arguments}
    return {"visible": visible, "gold": gold}, slots


def at_path(obj, path):
    for key in path:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


def validate_unique(fixture, unit):
    schema = unit["visible"]["tools"][0]["parameters"]
    validator = pilot.base.validator(schema)
    values = [field["value"] for field in fixture["fields"]]
    verdicts = []
    for order in permutations(values):
        arguments = list(order)
        for key in reversed(fixture["path"]):
            arguments = {key: arguments}
        if validator.is_valid(arguments):
            verdicts.append(arguments)
    if len(verdicts) != 1 or not pilot.base.argument_equal(verdicts[0], unit["gold"]["arguments"]):
        raise ValueError("Expected one valid permutation of the explicitly requested values")


def annotation(path, slots):
    lines = [f"For {'.'.join(path)}:"]
    for pos, field in enumerate(slots, 1):
        schema = field["schema"]
        rule = schema["type"]
        if "enum" in schema:
            rule += " chosen from " + json.dumps(schema["enum"], ensure_ascii=False)
        lines.append(f"position {pos} must be {rule}.")
    return " ".join(lines) + " Build the requested call."


def with_note(task, note):
    if not note:
        return task
    return {**task, "system_policy": task["system_policy"].rstrip() + "\n\nNote. " + note}


def matched_note(count, cells, lead, targets):
    tails = ["".join(parts) for parts in product(NOTE_SUFFIXES, repeat=3)
             if len({p for p in parts if p}) == sum(bool(p) for p in parts)]
    for tail in sorted(set(tails), key=lambda s: (len(s.split(".")), len(s), s)):
        note = lead + tail
        if all(count(with_note(unit["visible"], note)) == target
               for (unit, _), target in zip(cells.values(), targets, strict=True)):
            return note
    raise ValueError(f"No exact token match for the {lead!r} note at {targets}")


def sources():
    original = json.loads(pilot.checked(SOURCE, SOURCE_SHA))
    fixtures = json.loads((HERE / "fixtures.json").read_bytes())
    if len({f["id"] for f in fixtures}) != 6 or len(fixtures) != 6:
        raise ValueError("Expected six distinct intents")
    historical = next(u["visible"]["system_policy"] for u in original["units"]
                      if u["task_id"] == "K08|visible|S")
    old = "Preserve string contents and the listed order of array elements."
    revised = "Preserve every character in the string contents as originally provided."
    if historical.count(old) != 1:
        raise ValueError("Original policy does not match the first diagnostic")
    return original, fixtures, historical.replace(old, revised)


def prepare(tokenizer):
    original, fixtures, policy = sources()
    profile = json.loads(pilot.checked(pilot.PROFILE, original["config"]["profile_sha256"]))
    count, calibration, template = budget.calibrated_counter(tokenizer)
    if template != original["template_sha256"] or profile != original["profile"]:
        raise ValueError("Model profile or template differs from the v2 keyword control")
    rows = []
    for fixture in fixtures:
        cells = {(a, m): case(fixture, a, m, policy) for a, m in product(("A", "B"), ("forward", "reverse"))}
        notes = {key: annotation(fixture["path"], slots) for key, (_, slots) in cells.items()}
        targets = [count(with_note(unit["visible"], notes[key])) for key, (unit, _) in cells.items()]
        format_note = matched_note(count, cells, FORMAT_NOTE, targets)
        reminder = matched_note(count, cells, SCHEMA_NOTE, targets)
        for key, (unit, _) in cells.items():
            validate_unique(fixture, unit)
            for arm, note in zip(ARMS, ("", format_note, reminder, notes[key]), strict=True):
                task = with_note(unit["visible"], note)
                rows.append({
                    "request_id": "|".join((fixture["id"], *key, arm)),
                    "expected_prompt_tokens": count(task),
                    "payload": pilot.payload({"profile": profile, "config": original["config"]}, task),
                })
    if len(rows) != CONFIG["generation_cap"]:
        raise ValueError("Unexpected number of replication prompts")
    random.Random(SEED).shuffle(rows)
    return {
        "context_tokens": 8192, "template_sha256": template, "calibration_count": calibration,
        "runtime": original["runtime"], "profile": profile, "config": CONFIG, "row_order_seed": SEED,
        "fixture_sha256": pilot.provenance.file_sha(HERE / "fixtures.json"), "source_sha256": SOURCE_SHA,
        "implementation_sha256": implementation(), "validator_version": version("jsonschema"), "rows": rows,
    }


def implementation():
    return {Path(path).name: pilot.provenance.file_sha(path)
            for path in (__file__, runner.__file__, pilot.__file__, budget.__file__)}


def score(plan, responses):
    original, fixtures, policy = sources()
    by_id = {fixture["id"]: fixture for fixture in fixtures}
    details = {}
    for row, result in zip(plan["rows"], responses, strict=True):
        key = row["request_id"]
        if key != result["request_id"]:
            raise ValueError("Response order differs from the locked order")
        task_id, variant, mention, arm = key.split("|")
        fixture = by_id[task_id]
        unit, slots = case(fixture, variant, mention, policy)
        status = pilot.score(unit, result["content"], result["finish_reason"])
        shape = "other_or_wrong_values"
        if status["outcome"] not in {"truncated", "malformed", "wrong_tool"}:
            actual = at_path(pilot.router.strict_loads(result["content"])["arguments"], fixture["path"])
            values = [f["value"] for f in slots]
            if pilot.base.argument_equal(actual, values):
                shape = "expected_tuple"
            elif any(pilot.base.argument_equal(actual, list(order)) for order in permutations(values)):
                shape = "requested_values_wrong_order"
        details[task_id, variant, mention, arm] = {
            "outcome": status["outcome"], "valid": status.get("schema_valid", False), "tuple": shape,
            "tokens": sum(result["usage"][k] for k in ("prompt_tokens", "completion_tokens")),
        }
    ids = list(by_id)
    arms = {}
    pairs = {}
    for arm in ARMS:
        counts = [v for k, v in details.items() if k[-1] == arm]
        exact = lambda i, v, m: details[i, v, m, arm]["outcome"] == "correct"
        pairs[arm] = {(i, m): exact(i, "A", m) and exact(i, "B", m)
                      for i, m in product(ids, ("forward", "reverse"))}
        arms[arm] = {
            "exact": sum(row["outcome"] == "correct" for row in counts),
            "schema_valid": sum(row["valid"] for row in counts),
            "complete_pairs": sum(pairs[arm].values()),
            "intents_all_four_exact": sum(all(pairs[arm][i, m] for m in ("forward", "reverse")) for i in ids),
            "conflict_exact": sum(exact(i, "A", "reverse") + exact(i, "B", "forward") for i in ids),
            "tuple_outcomes": dict(Counter(row["tuple"] for row in counts)),
            "outcomes": dict(Counter(row["outcome"] for row in counts)),
            "prompt_and_completion_tokens": sum(row["tokens"] for row in counts),
        }
    comparisons = {}
    for new, control in (("slot_summary", "schema_reminder"),
                         ("schema_reminder", "format_only"), ("format_only", "raw")):
        comparisons[f"{new} - {control}"] = {
            "pair_wins": sum(pairs[new][k] and not pairs[control][k] for k in pairs[new]),
            "pair_losses": sum(pairs[control][k] and not pairs[new][k] for k in pairs[new]),
        }
    return {"arms": arms, "comparisons": comparisons,
            "cells": {"|".join(key): value for key, value in details.items()}}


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
        raise ValueError("Locked runner configuration or code changed")
    pilot.checked(HERE / "fixtures.json", plan["fixture_sha256"])
    directory = runner.RUNS / CONFIG["run_id"]
    identity = {"config": CONFIG, "plan_sha256": args.sha256, "runtime": plan["runtime"]}
    rows, profile = plan["rows"], plan["profile"]
    if args.command == "run":
        current = pilot.preflight.runtime(profile, str(pilot.model_path(profile)), str(pilot.LLAMA))
        if current != plan["runtime"]:
            raise ValueError("Runtime no longer matches the locked model")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (directory / "writer.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            runner.execute(directory, CONFIG, plan, profile, rows, identity)
        return
    if identity != json.loads((directory / "manifest.json").read_bytes()):
        raise ValueError("Run manifest does not match the scoring plan")
    if version("jsonschema") != plan["validator_version"]:
        raise ValueError("Validator version has changed since preparation")
    completion = json.loads((directory / "COMPLETED.json").read_bytes())
    ledger = directory / "request-budget.jsonl"
    if runner.remaining(rows, directory, ledger) or pilot.port_open(CONFIG["port"]):
        raise ValueError("All responses and server unload are required before scoring")
    if Counter(r["category"] for r in runner.records(ledger)) != {
        "benchmark": completion["generation_requests"], "readiness": completion["metadata_requests"]
    }:
        raise ValueError("Completed request counters differ from the ledger")
    events = [e for path in sorted(directory.glob("segment-*/resource-events.jsonl")) for e in runner.records(path)]
    samples = [e for e in events if e["event"] == "resource_sample"]
    if events[-1]["event"] != "server_unloaded" or not samples:
        raise ValueError("Resource or unload evidence missing")
    report = score(plan, runner.records(directory / "results.jsonl"))
    report.update({
        "scope": "six synthetic intents, exploratory",
        "request_counts": completion,
        "max_system_swapout_growth_bytes": max(e["system_swapout_growth_bytes"] for e in samples),
        "pressure_levels": sorted({e["memory_pressure_dispatch_level"] for e in samples}),
        "thermal_states": sorted({e["thermal_state"] for e in samples}),
        "resource_samples": len(samples),
        "input_sha256": {"plan": args.sha256, "responses": pilot.provenance.file_sha(directory / "results.jsonl"),
                         "ledger": pilot.provenance.file_sha(ledger)},
    })
    print(pilot.encode(report).decode(), end="")


if __name__ == "__main__":
    main()
