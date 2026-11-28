"""Run the paired dependentRequired presentation diagnostic."""

import argparse
from collections import Counter
import fcntl
from importlib.metadata import version
import importlib.util
from itertools import combinations
import json
import os
from pathlib import Path
import random

from sn import v2_dev_pilot as pilot, v2_exploratory_run as runner, v2_holdout_budget as budget


HERE = Path(__file__).resolve().parent
TUPLE = HERE.parent / "v2-tuple-replication-v0.1/measure.py"
SPEC = importlib.util.spec_from_file_location("tuple_protocol", TUPLE)
previous = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(previous)
CONFIG = dict(previous.CONFIG, run_id="v2-dependency-transfer-v0.1", port=8102,
              generation_cap=36, metadata_cap=78)
ARMS = ("raw", "schema_reminder", "dependency_summary")
SEED = 281127


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def object_with(properties, required, **rules):
    return dict(type="object", properties=properties, required=required, additionalProperties=False, **rules)


def wrap(path, value):
    for key in reversed(path):
        value = {key: value}
    return value


def unit(fixture, variant, policy):
    base, conditional, path = (fixture[k] for k in ("base", "conditional", "path"))
    types = {str: "string", bool: "boolean", int: "integer"}
    fields = {key: types[type(value)] for key, value in (base | conditional).items()} | fixture["inactive"]
    deps = fixture["rules"][variant]
    schema = object_with({key: {"type": kind} for key, kind in fields.items()}, list(base),
                         dependentRequired=deps)
    for key in reversed(path):
        schema = object_with({key: schema}, [key])
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    visible = {
        "system_policy": policy,
        "request": (f"At {'.'.join(path) if path else 'the top level'}, use the values {encode(base)}. "
                    f"Here are additional values {encode(conditional)}. "
                    "For each additional field, include it only if this call requires it under the schema. "
                    "Omit the other fields."),
        "tools": [{"name": fixture["tool"], "description": "Record the requested data.", "parameters": schema}],
    }
    # Ground truth is the smallest valid subset of the optional supplied values.
    validator = pilot.base.validator(schema)
    for count in range(len(conditional) + 1):
        candidates = [wrap(path, base | {k: conditional[k] for k in keys})
                      for keys in combinations(conditional, count)]
        valid = [arguments for arguments in candidates if validator.is_valid(arguments)]
        if valid:
            if len(valid) != 1:
                raise ValueError("The request has multiple minimal answers")
            return {"visible": visible, "gold": {"tool": fixture["tool"], "arguments": valid[0]}}, deps
    raise ValueError("No answer uses only the supplied values")


def summary(path, deps):
    location = ".".join(path) if path else "the top level"
    sentences = [f"At {location}."]
    for field, requirements in sorted(deps.items()):
        names = ", ".join(f'"{key}"' for key in requirements)
        sentences.append(f'If "{field}" is present, include {names}.')
    return " ".join(sentences) + " Build the requested call."


def inputs():
    original, _, policy = previous.sources()
    fixtures = json.loads((HERE / "fixtures.json").read_bytes())
    if len(fixtures) != 6 or len({f["id"] for f in fixtures}) != 6:
        raise ValueError("Expected six synthetic intents")
    tasks = {(f["id"], variant): unit(f, variant, policy)
             for f in fixtures for variant in ("A", "B")}
    return original, fixtures, tasks


def implementation():
    return previous.implementation() | {Path(__file__).name + "@dependency": pilot.provenance.file_sha(__file__)}


def prepare(tokenizer):
    original, fixtures, tasks = inputs()
    profile = json.loads(pilot.checked(pilot.PROFILE, original["config"]["profile_sha256"]))
    count, calibration, template = budget.calibrated_counter(tokenizer)
    if template != original["template_sha256"] or profile != original["profile"]:
        raise ValueError("The model settings differ from the tuple diagnostic")
    rows = []
    for f in fixtures:
        task_id = f["id"]
        a, b = (tasks[task_id, v][0] for v in ("A", "B"))
        if a["visible"]["request"] != b["visible"]["request"]:
            raise ValueError("The pair must keep the request byte-identical")
        gold = [u["gold"]["arguments"] for u in (a, b)]
        matrix = [[pilot.base.validator(u["visible"]["tools"][0]["parameters"]).is_valid(g)
                   for g in gold] for u in (a, b)]
        if matrix != [[True, False], [True, True]]:
            raise ValueError("Expected a required versus optional pair")
        for variant in ("A", "B"):
            current, deps = tasks[task_id, variant]
            note = summary(f["path"], deps)
            target = count(previous.with_note(current["visible"], note))
            # Match each cell's actual token count; the reminder never names a field.
            cell = {variant: (current, deps)}
            reminder = previous.SCHEMA_NOTE + " Return the result as one JSON call."
            if count(previous.with_note(current["visible"], reminder)) != target:
                reminder = previous.matched_note(count, cell, previous.SCHEMA_NOTE, [target])
            for arm, text in zip(ARMS, ("", reminder, note), strict=True):
                task = previous.with_note(current["visible"], text)
                rows.append({
                    "request_id": "|".join((task_id, variant, arm)), "expected_prompt_tokens": count(task),
                    "payload": pilot.payload({"profile": profile, "config": original["config"]}, task),
                })
    if len(rows) != CONFIG["generation_cap"]:
        raise ValueError("Unexpected roster size")
    random.Random(SEED).shuffle(rows)
    return {"config": CONFIG, "context_tokens": 8192, "profile": profile, "template_sha256": template,
            "calibration_count": calibration, "runtime": original["runtime"], "row_order_seed": SEED,
            "validator_version": version("jsonschema"), "implementation_sha256": implementation(),
            "fixture_sha256": pilot.provenance.file_sha(HERE / "fixtures.json"), "rows": rows}


def score(plan, replies):
    _, fixtures, tasks = inputs()
    ids = [fixture["id"] for fixture in fixtures]
    details = {}
    for row, reply in zip(plan["rows"], replies, strict=True):
        key = row["request_id"]
        if key != reply["request_id"]:
            raise ValueError("Response order differs from the locked roster")
        task_id, variant, arm = key.split("|")
        current, _ = tasks[task_id, variant]
        outcome = pilot.score(current, reply["content"], reply["finish_reason"])
        # In B, the more demanding A call still validates, but adds a field the user wanted omitted.
        used_other = False
        if outcome["outcome"] in {"schema_invalid_arguments", "valid_wrong_arguments"}:
            other = tasks[task_id, "B" if variant == "A" else "A"][0]
            used_other = pilot.base.argument_equal(pilot.router.strict_loads(reply["content"]), other["gold"])
        details[task_id, variant, arm] = {
            "outcome": outcome["outcome"], "used_other_version_answer": used_other,
            "tokens": sum(reply["usage"][k] for k in ("prompt_tokens", "completion_tokens")),
        }
    scores = {}
    pairs = {}
    for arm in ARMS:
        def exact(task_id, variant):
            return details[task_id, variant, arm]["outcome"] == "correct"

        pairs[arm] = {i: exact(i, "A") and exact(i, "B") for i in ids}
        rows = [value for key, value in details.items() if key[-1] == arm]
        scores[arm] = {
            "exact": sum(exact(i, v) for i in ids for v in ("A", "B")),
            "required_exact": sum(exact(i, "A") for i in ids),
            "optional_exact": sum(exact(i, "B") for i in ids),
            "both_versions_exact": sum(pairs[arm].values()),
            "omitted_dependency_as_in_optional": sum(details[i, "A", arm]["used_other_version_answer"] for i in ids),
            "added_dependency_as_in_required": sum(details[i, "B", arm]["used_other_version_answer"] for i in ids),
            "outcomes": Counter(row["outcome"] for row in rows),
            "tokens": sum(row["tokens"] for row in rows),
        }
    comparisons = {
        f"{new} - {control}": {
            "wins": sum(pairs[new][i] and not pairs[control][i] for i in ids),
            "losses": sum(pairs[control][i] and not pairs[new][i] for i in ids),
        }
        for new, control in (("dependency_summary", "schema_reminder"), ("dependency_summary", "raw"))
    }
    return {"arms": scores, "comparisons": comparisons,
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
        parser.error("run and report require --sha256")
    plan = json.loads(pilot.checked(args.plan, args.sha256))
    if plan["config"] != CONFIG or plan["implementation_sha256"] != implementation():
        raise ValueError("Locked config or code changed")
    pilot.checked(HERE / "fixtures.json", plan["fixture_sha256"])
    directory = runner.RUNS / CONFIG["run_id"]
    identity = {"config": CONFIG, "plan_sha256": args.sha256, "runtime": plan["runtime"]}
    rows, profile = plan["rows"], plan["profile"]
    if args.command == "run":
        if pilot.preflight.runtime(profile, str(pilot.model_path(profile)), str(pilot.LLAMA)) != plan["runtime"]:
            raise ValueError("Running build differs from the sealed profile")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (directory / "writer.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            runner.execute(directory, CONFIG, plan, profile, rows, identity)
        return
    if identity != json.loads((directory / "manifest.json").read_bytes()) or version("jsonschema") != plan["validator_version"]:
        raise ValueError("The run identity or validator differs from the plan")
    completion = json.loads((directory / "COMPLETED.json").read_bytes())
    ledger = directory / "request-budget.jsonl"
    if runner.remaining(rows, directory, ledger) or pilot.port_open(CONFIG["port"]):
        raise ValueError("All responses and model unload are required to score")
    if Counter(r["category"] for r in runner.records(ledger)) != {
        "benchmark": completion["generation_requests"], "readiness": completion["metadata_requests"]
    }:
        raise ValueError("Ledger counts differ from the completion receipt")
    events = [e for path in sorted(directory.glob("segment-*/resource-events.jsonl")) for e in runner.records(path)]
    samples = [e for e in events if e["event"] == "resource_sample"]
    if events[-1]["event"] != "server_unloaded" or not samples:
        raise ValueError("Unload or resource evidence missing")
    report = score(plan, runner.records(directory / "results.jsonl"))
    report.update({"scope": "exploratory with six synthetic intents", "request_counts": completion,
                   "resource_samples": len(samples),
                   "max_system_swapout_growth_bytes": max(e["system_swapout_growth_bytes"] for e in samples),
                   "pressure_levels": sorted({e["memory_pressure_dispatch_level"] for e in samples}),
                   "thermal_states": sorted({e["thermal_state"] for e in samples}),
                   "input_sha256": {"plan": args.sha256, "responses": pilot.provenance.file_sha(directory / "results.jsonl"),
                                    "ledger": pilot.provenance.file_sha(ledger)}})
    print(pilot.encode(report).decode(), end="")


if __name__ == "__main__":
    main()
