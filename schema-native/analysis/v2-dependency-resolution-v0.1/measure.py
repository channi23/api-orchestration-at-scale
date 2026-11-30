"""Compare Qwen extraction plus deterministic resolution with saved dependency responses."""

import argparse
from collections import Counter
import fcntl
from importlib.metadata import version
import importlib.util
import json
import os
from pathlib import Path

from sn import v2_dependency_resolution as resolution
from sn import v2_dev_pilot as pilot, v2_exploratory_run as runner, v2_holdout_budget as budget


HERE = Path(__file__).resolve().parent
DEPENDENCY = HERE.parent / "v2-dependency-transfer-v0.1/measure.py"
SPEC = importlib.util.spec_from_file_location("dependency_protocol", DEPENDENCY)
previous = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(previous)
CONFIG = dict(previous.CONFIG, run_id="v2-dependency-resolution-v0.1", port=8103,
              generation_cap=6, metadata_cap=18)
BASELINE = DEPENDENCY.with_name("report.json")
BASELINE_SHA = "14b07ba09b99885aa0785c75f3cbf59897d8f8bd1941bac9a0013cd6d2284ad1"
POLICY = (
    "Extract the values the user supplied. Return exactly one JSON object with keys "
    '"path", "always", and "only_if_required". Use [] for the top level or split a '
    "dotted object path into an array of property names. Put the values to use in always. "
    "Put the additional values marked for use only if required in only_if_required. "
    "Preserve the supplied field names, values and JSON types. Keep the two groups separate. "
    "Return the extracted data only."
)


def implementation():
    return previous.implementation() | {
        "dependency_resolution_measure.py": pilot.provenance.file_sha(__file__),
        "v2_dependency_resolution.py": pilot.provenance.file_sha(resolution.__file__),
    }


def prepare(tokenizer):
    original, fixtures, tasks = previous.inputs()
    profile = json.loads(pilot.checked(pilot.PROFILE, original["config"]["profile_sha256"]))
    count, calibration, template = budget.calibrated_counter(tokenizer)
    if original["profile"] != profile or original["template_sha256"] != template:
        raise ValueError("Model profile differs from the completed dependency comparison")
    rows = []
    for fixture in fixtures:
        key = fixture["id"]
        request = tasks[key, "A"][0]["visible"]["request"]
        if request != tasks[key, "B"][0]["visible"]["request"]:
            raise ValueError("One extraction requires identical A and B requests")
        task = {"system_policy": POLICY, "request": request, "tools": []}
        rows.append({"request_id": key, "expected_prompt_tokens": count(task),
                     "payload": pilot.payload({"profile": profile, "config": original["config"]}, task)})
    if len(rows) != CONFIG["generation_cap"]:
        raise ValueError("Unexpected extraction roster")
    pilot.checked(BASELINE, BASELINE_SHA)
    return {
        "config": CONFIG, "context_tokens": 8192, "profile": profile, "template_sha256": template,
        "calibration_count": calibration, "runtime": original["runtime"], "rows": rows,
        "validator_version": version("jsonschema"), "implementation_sha256": implementation(),
        "fixture_sha256": pilot.provenance.file_sha(DEPENDENCY.with_name("fixtures.json")),
        "baseline_sha256": BASELINE_SHA,
    }


def outcome(unit, extracted):
    tool = unit["visible"]["tools"][0]
    try:
        arguments = resolution.resolve(tool["parameters"], extracted)
    except resolution.ResolutionError:
        return "resolution_rejected"
    if pilot.base.argument_equal(arguments, unit["gold"]["arguments"]):
        return "correct"
    return "valid_wrong_arguments"


def score(plan, replies):
    _, fixtures, tasks = previous.inputs()
    baseline = json.loads(pilot.checked(BASELINE, BASELINE_SHA))
    grouped = {}
    for fixture, row, reply in zip(fixtures, plan["rows"], replies, strict=True):
        key = fixture["id"]
        if row["request_id"] != key or reply["request_id"] != key:
            raise ValueError("Extraction response sequence differs from the locked roster")
        given = {"path": fixture["path"], "always": fixture["base"], "only_if_required": fixture["conditional"]}
        extracted = None
        error = None
        if reply["finish_reason"] == "length":
            error = "extraction_truncated"
        else:
            try:
                extracted = resolution.parse_extraction(reply["content"])
            except (ValueError, TypeError, RecursionError):
                error = "extraction_malformed"
        variants = {}
        for variant in ("A", "B"):
            unit = tasks[key, variant][0]
            variants[variant] = {
                "raw": baseline["cells"][f"{key}|{variant}|raw"]["outcome"],
                "dependency_summary": baseline["cells"][f"{key}|{variant}|dependency_summary"]["outcome"],
                "with_extraction": error or outcome(unit, extracted),
                "with_known_values": outcome(unit, given),
            }
        grouped[key] = {"variants": variants,
                        "extraction_exact": extracted is not None and pilot.base.argument_equal(extracted, given)}

    scores = {}
    arms = ("raw", "dependency_summary", "with_extraction", "with_known_values")
    for arm in arms:
        paired = [[intent["variants"][v][arm] for v in ("A", "B")] for intent in grouped.values()]
        outcomes = Counter(result for pair in paired for result in pair)
        scores[arm] = {"exact": outcomes["correct"], "both_versions_exact": paired.count(["correct", "correct"]),
                       "outcomes": dict(outcomes)}

    first_tokens = sum(r["usage"]["prompt_tokens"] + r["usage"]["completion_tokens"] for r in replies)
    return {"intents": len(grouped), "extraction_exact": sum(d["extraction_exact"] for d in grouped.values()),
            "extraction_tokens": first_tokens, "token_totals_for_saved_full_arms": {
                arm: baseline["arms"][arm]["tokens"] for arm in ("raw", "dependency_summary")},
            "arms": scores, "by_intent": grouped}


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
        raise ValueError("Locked configuration or files changed")
    pilot.checked(DEPENDENCY.with_name("fixtures.json"), plan["fixture_sha256"])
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
    completion = json.loads((directory / "COMPLETED.json").read_bytes())
    ledger = directory / "request-budget.jsonl"
    if runner.remaining(plan["rows"], directory, ledger) or pilot.port_open(CONFIG["port"]):
        raise ValueError("All responses and model unload are required before scoring")
    if Counter(row["category"] for row in runner.records(ledger)) != {
        "benchmark": completion["generation_requests"], "readiness": completion["metadata_requests"]
    }:
        raise ValueError("Budget ledger and completion counters differ")
    events = [e for p in sorted(directory.glob("segment-*/resource-events.jsonl")) for e in runner.records(p)]
    samples = [e for e in events if e["event"] == "resource_sample"]
    if not samples or events[-1]["event"] != "server_unloaded":
        raise ValueError("Resource or unload evidence missing")
    report = score(plan, runner.records(directory / "results.jsonl"))
    report.update({"scope": "six previously observed synthetic intents with structured request values",
                   "request_counts": completion, "resource_samples": len(samples),
                   "max_system_swapout_growth_bytes": max(e["system_swapout_growth_bytes"] for e in samples),
                   "pressure_levels": sorted({e["memory_pressure_dispatch_level"] for e in samples}),
                   "thermal_states": sorted({e["thermal_state"] for e in samples}),
                   "input_sha256": {"plan": args.sha256, "baseline": BASELINE_SHA,
                                    "responses": pilot.provenance.file_sha(directory / "results.jsonl"),
                                    "ledger": pilot.provenance.file_sha(ledger)}})
    print(pilot.encode(report).decode(), end="")


if __name__ == "__main__":
    main()
