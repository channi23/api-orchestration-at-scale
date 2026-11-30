"""Measure an order-flexible grammar on the saved per-field extraction prompts."""

import argparse
from collections import Counter
import fcntl
import importlib.util
from importlib.metadata import version
import json
import os
from pathlib import Path

import grammar
from sn import v2_dev_pilot as pilot, v2_exploratory_run as runner


HERE = Path(__file__).resolve().parent
FIELD = HERE.parent / "v2-field-decisions-v0.1/measure.py"
SPEC = importlib.util.spec_from_file_location("field_protocol", FIELD)
previous = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(previous)
CONFIG = dict(previous.CONFIG, run_id="v2-field-grammar-v0.1", port=8107,
              generation_cap=6, metadata_cap=18)
FREE_PLAN_SHA = "cdfac39d61eb559d204ff034ae5854ed9ec39390c57d1654631a6984ed1dd68c"
FREE_REPORT = FIELD.with_name("report.json")
FREE_REPORT_SHA = "57b44fef90cb636b1f7dfa43eed402c3ef3de75a2707d1211c5e868dba9cb361"
FREE_RESPONSES = runner.RUNS / "v2-field-decisions-v0.1/results.jsonl"
FREE_RESPONSES_SHA = "207836c4c430d7c05480b774848dbc6739168b707da58ec968c0394e2db299ad"
HELPER = pilot.ROOT / ".tools/native-field-grammar-audit"
LIBRARY = pilot.LLAMA / "build-metal/bin/libllama.dylib"
LIBRARY_SHA = "006d776a6bb9c1c6b62eb41122a5751b8d86521226d2a9d7c4ce177b9b97aa27"


def implementation():
    return previous.implementation() | {
        "field_grammar_measure.py": pilot.provenance.file_sha(__file__),
        "field_grammar.py": pilot.provenance.file_sha(grammar.__file__),
        "field_grammar_audit.cpp": pilot.provenance.file_sha(HERE / "audit.cpp"),
        "field_decision_requests.json": pilot.provenance.file_sha(FIELD.with_name("requests.json")),
    }


def native_identity():
    if pilot.provenance.file_sha(LIBRARY) != LIBRARY_SHA:
        raise ValueError("Native probe needs the pinned llama.cpp library")
    return {"helper_sha256": pilot.provenance.file_sha(HELPER), "llama_library_sha256": LIBRARY_SHA}


def prepare(free_plan):
    source = json.loads(pilot.checked(free_plan, FREE_PLAN_SHA))
    responses = [pilot.base.strict_loads(line) for line in
                 pilot.checked(FREE_RESPONSES, FREE_RESPONSES_SHA).decode().splitlines()]
    if [r["request_id"] for r in responses] != [r["request_id"] for r in source["rows"]]:
        raise ValueError("Saved responses differ from the frozen prompt order")
    free = {r["request_id"]: r for r in responses}
    report = json.loads(pilot.checked(FREE_REPORT, FREE_REPORT_SHA))
    if report["input_sha256"]["plan"] != FREE_PLAN_SHA:
        raise ValueError("Saved report does not match the frozen prompts")
    native = native_identity()
    _, fresh, cases = previous.inputs()
    rows, verification = [], {}
    for row in source["rows"]:
        key, arm = row["request_id"].split("|")
        if arm != "per_field":
            continue
        tools = cases[key]["A"]["visible"]["tools"]
        catalog = [previous.previous.field_view(t) for t in tools]
        expected_messages = pilot.messages({"system_policy": previous.POLICY, "request": fresh[key]["request"], "tools": catalog})
        if row["payload"]["messages"] != expected_messages or "grammar" in row["payload"]:
            raise ValueError("Frozen free prompt or decoding mode differs from the experimental source")
        source_grammar = grammar.field_grammar(catalog)
        good, bad = grammar.witnesses(catalog)
        bad.append(free[row["request_id"]]["content"])
        checked = grammar.audit(HELPER, source_grammar, good + bad)
        if checked["accepts"] != [True] * len(good) + [False] * len(bad):
            raise ValueError("Native grammar failed a structural witness")
        verification[key] = {"accepted": len(good), "rejected": len(bad),
                             "grammar_sha256": pilot.provenance.digest(source_grammar)}
        rows.append({**row, "payload": {**row["payload"], "grammar": source_grammar}})
    if len(rows) != CONFIG["generation_cap"]:
        raise ValueError("Expected all six frozen per-field prompts")
    return {"config": CONFIG, "context_tokens": source["context_tokens"], "profile": source["profile"],
            "runtime": source["runtime"], "template_sha256": source["template_sha256"],
            "free_plan_sha256": FREE_PLAN_SHA, "native": native, "native_checks": verification,
            "rows": rows, "implementation_sha256": implementation(), "validator_version": version("jsonschema")}


def score(plan, replies):
    _, fresh, cases = previous.inputs()
    original = json.loads(pilot.checked(FREE_REPORT, FREE_REPORT_SHA))
    details = {}
    for row, reply in zip(plan["rows"], replies, strict=True):
        key, arm = row["request_id"].split("|")
        if row["request_id"] != reply["request_id"] or arm != "per_field":
            raise ValueError("Constrained reply order differs from the frozen prompts")
        variants = cases[key]
        values, failure = previous.parse("per_field", reply, variants["A"]["visible"]["tools"])
        evidence = grammar.audit(HELPER, row["payload"]["grammar"], [reply["content"]])
        accepted = evidence["accepts"][0]
        prefix = evidence["legal_prefixes"][0]
        if not prefix or (reply["finish_reason"] == "stop" and (not accepted or failure)):
            raise RuntimeError("A constrained reply violates its audited output grammar")
        outcomes = {v: previous.previous.hybrid_outcome(values, failure, unit)["outcome"]
                    for v, unit in variants.items()}
        gold = {"tool": variants["A"]["gold"]["tool"], "always": fresh[key]["base"],
                "only_if_required": fresh[key]["conditional"]}
        details[key] = {"accepted_by_native_grammar": accepted, "finish_reason": reply["finish_reason"],
                        "contract_pass": failure is None, "extraction_exact": pilot.base.argument_equal(values, gold),
                        "variants": outcomes}
    all_outcomes = Counter(outcome for d in details.values() for outcome in d["variants"].values())
    pairs = {key: all(v == "correct" for v in d["variants"].values()) for key, d in details.items()}
    def complete_original(key, arm):
        row = original["by_intent"][key][arm]
        return row["A"] == row["B"] == "correct"

    return {
        "intents": len(details),
        "comparators": original["arms"],
        "constrained": {"exact": all_outcomes["correct"], "complete_pairs": sum(pairs.values()),
                        "contract_pass": sum(d["contract_pass"] for d in details.values()),
                        "extraction_exact": sum(d["extraction_exact"] for d in details.values()),
                        "outcomes": dict(all_outcomes),
                        "tokens": sum(r["usage"]["prompt_tokens"] + r["usage"]["completion_tokens"] for r in replies)},
        "paired": {arm: {"wins": sum(ok and not complete_original(key, arm) for key, ok in pairs.items()),
                         "losses": sum(not ok and complete_original(key, arm) for key, ok in pairs.items())}
                   for arm in ("per_field", "two_groups")},
        "by_intent": details,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "run", "report"))
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--free-plan", type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    os.umask(0o077)
    if args.command == "prepare":
        if not args.free_plan:
            parser.error("prepare requires --free-plan")
        sealed = pilot.encode(prepare(args.free_plan))
        with args.plan.open("xb") as output:
            output.write(sealed)
        print(pilot.base.digest(sealed))
        return
    if not args.sha256:
        parser.error("run and report require --sha256")
    plan = json.loads(pilot.checked(args.plan, args.sha256))
    if plan["config"] != CONFIG or plan["implementation_sha256"] != implementation() or plan["native"] != native_identity():
        raise ValueError("Configuration or source and build identity changed")
    directory = runner.RUNS / CONFIG["run_id"]
    identity = {"config": CONFIG, "plan_sha256": args.sha256, "runtime": plan["runtime"]}
    profile = plan["profile"]
    if args.command == "run":
        if pilot.preflight.runtime(profile, str(pilot.model_path(profile)), str(pilot.LLAMA)) != plan["runtime"]:
            raise ValueError("Live runtime differs from the sealed plan")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (directory / "writer.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            runner.execute(directory, CONFIG, plan, profile, plan["rows"], identity)
        return
    if identity != json.loads((directory / "manifest.json").read_bytes()) or version("jsonschema") != plan["validator_version"]:
        raise ValueError("Run identity or validator version differs from the sealed plan")
    ledger = directory / "request-budget.jsonl"
    completion = json.loads((directory / "COMPLETED.json").read_bytes())
    if runner.remaining(plan["rows"], directory, ledger) or pilot.port_open(CONFIG["port"]):
        raise ValueError("Complete replies and model unload are required before scoring")
    if Counter(r["category"] for r in runner.records(ledger)) != {
        "benchmark": completion["generation_requests"], "readiness": completion["metadata_requests"]
    }:
        raise ValueError("Completion counts differ from the budget ledger")
    events = [e for p in sorted(directory.glob("segment-*/resource-events.jsonl")) for e in runner.records(p)]
    samples = [e for e in events if e["event"] == "resource_sample"]
    if events[-1]["event"] != "server_unloaded" or not samples:
        raise ValueError("Unloading or sampling evidence missing")
    result = score(plan, runner.records(directory / "results.jsonl"))
    result.update({"request_counts": completion, "resource_samples": len(samples),
                   "pressure_levels": sorted({e["memory_pressure_dispatch_level"] for e in samples}),
                   "thermal_states": sorted({e["thermal_state"] for e in samples}),
                   "max_system_swapout_growth_bytes": max(e["system_swapout_growth_bytes"] for e in samples),
                   "native_checks": plan["native_checks"], "native_identity": plan["native"],
                   "input_sha256": {"plan": args.sha256, "responses": pilot.provenance.file_sha(directory / "results.jsonl"),
                                    "ledger": pilot.provenance.file_sha(ledger), "free_report": FREE_REPORT_SHA}})
    print(pilot.encode(result).decode(), end="")


if __name__ == "__main__":
    main()
