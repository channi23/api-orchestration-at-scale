# Prospective dependency scope test

Locked on 2026-11-28 before generation. The prior
[saved-output replay](../v2-dependency-resolution-v0.1/RESULTS.md) repaired
10/12 calls by deriving the path from the schema. This comparison prospectively
tests that design on six new synthetic prose requests. None supplies a JSON
argument object or an object path.

Each intent has two schemas and one byte-identical request. Only the
`dependentRequired` map changes. One schema requires at least one extra field;
the request authorizes each conditional value only when its field is required.
Offline validation checks that the two answers differ and that the stricter
answer still validates under the more permissive schema.

- **Raw arm:** Qwen produces a full tool call from the prose request and one raw
  schema. It receives each version separately.
- **Extraction and resolution:** Qwen receives the same request and the local
  field names, descriptions and types, which are identical across both schemas.
  It returns two value groups. It receives no dependency rules or scope path.
  Code derives the unique path from direct `properties` and applies the local
  `dependentRequired` rules to the extracted values. It validates against the
  original full schema.
- **Offline known-input check:** The same code consumes the known fixture value
  groups. It verifies scope and closure and never replaces a failed extraction.

The resolver handles direct object properties and one unambiguous dependency
scope. Absence, multiple scopes and unsupported schema forms are rejected.
Model extraction errors are counted as failures. This test uses a single known
tool and six authored requests. It describes performance on those cases.

The primary outcome is both schema versions exactly correct per intent.
Report paired wins and losses versus raw, exact calls across both variants,
extraction accuracy, rejection classes, and model traffic. One extraction is
reused because the paired requests and field descriptions match. Token totals
describe this workload and do not establish monetary savings.

## Reproduction

Use the prior pinned Qwen3-1.7B Q8_0 Metal profile and greedy free decoding.
Seed 281128 fixes request order. The 18-generation cap covers 12 raw calls
and six extractions. The 42-metadata cap covers 37 first-pass checks
plus five for resumed segments. The runner uses the existing memory, thermal,
and swapout limits and unloads before scoring.

From `schema-native/` with the prior run manifest and pinned tokenizer:

```bash
umask 077
export PYTHONPATH="$PWD"
runner=analysis/v2-dependency-scope-v0.1/measure.py
plan=../../../outputs/v2-dependency-scope-v0.1-plan.json
sha=60da3a2c785cc7708a5b5435892f6244a477014bda9b41bcbe7f6958b2092c50
.venv/bin/python "$runner" prepare --plan "$plan" \
  --tokenizer ../../../outputs/v2-holdout-candidate-b-v0.1-authoring/qwen-tokenizer.json
.venv/bin/python "$runner" run --plan "$plan" --sha256 "$sha"
.venv/bin/python "$runner" report --plan "$plan" --sha256 "$sha"
```

The frozen exploratory set and prior runs remain separate. E1/E2 stay gated.
