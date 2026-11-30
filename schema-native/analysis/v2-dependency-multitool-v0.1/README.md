# Five-tool dependency resolution comparison

Locked on 2026-11-28 before generation. The
[single-tool comparison](../v2-dependency-scope-v0.1/RESULTS.md) found
9/12 exact calls for extraction plus deterministic dependency resolution
versus 3/12 for direct generation. This comparison adds actual tool selection
on six fresh synthetic incident-management requests.

Each request gets five distinct tools from the same domain. The target rotates
through all five positions. The alternatives cover related actions with
different requested effects, including creating records, logging past actions,
scheduling future actions, assignment, immediate notification and closure.
Each request gives explicit values and authorizes some only when required.
Within a pair, all tool names, descriptions, fields, ordering and request
text match. Only the target's `dependentRequired` map differs.

- **Raw arm:** Qwen selects a tool and generates a complete JSON call using
  the five raw schemas. There is one response per schema version.
- **Extraction and resolution:** Qwen sees all five names, descriptions and
  local field descriptions and types. It returns a tool name and the two
  value groups in one response, reused across the pair. Code uses its chosen
  tool and the supplied values, locates the schema path, applies dependency
  rules and validates against the original schema. Tool selection is scored
  against the frozen answer even when argument resolution fails.
- **Offline known-input check:** The same resolver consumes the known tool
  and supplied values. It checks the mechanical path and dependency rules and
  never replaces model errors.

The primary outcome is **both schema versions exact** on six matched intents.
Report exact calls, paired wins and losses, intended-tool accuracy and
extraction accuracy separately. Also report generation traffic with the
reuse accounted for explicitly. This compares two complete prompt-and-code
pipelines on six synthetic cases in one domain. It does not establish a
deployment cost or performance claim for arbitrary catalogs.

## Reproduction

Use the existing Qwen3-1.7B Q8_0 Metal profile and greedy free decoding.
Seed 281129 fixes the run order. The cap is 18 generation requests (12 raw
calls and six extraction calls) and 42 metadata requests (37 initial requests
plus five for resumed segments). The existing resource guards apply and the
server unloads before scoring.

From `schema-native/` with the pinned tokenizer and historical run manifests:

```bash
umask 077
export PYTHONPATH="$PWD"
runner=analysis/v2-dependency-multitool-v0.1/measure.py
plan=../../../outputs/v2-dependency-multitool-v0.1-plan.json
sha=53864e15916b7d92a9aa4322e7b2e0e6e52fb1cb2b953b52490dbda80f96e77d
.venv/bin/python "$runner" prepare --plan "$plan" \
  --tokenizer ../../../outputs/v2-holdout-candidate-b-v0.1-authoring/qwen-tokenizer.json
.venv/bin/python "$runner" run --plan "$plan" --sha256 "$sha"
.venv/bin/python "$runner" report --plan "$plan" --sha256 "$sha"
```

The previous results and frozen exploratory benchmark remain separate.
Training stays gated.
