# Deterministic resolution of field dependencies

Locked on 2026-11-28 before generation. The previous
[dependency comparison](../v2-dependency-transfer-v0.1/RESULTS.md) found that Qwen
added fields even when the user asked to include them only if required. This
test separates identifying the supplied values from applying the dependency rule.

1. Qwen receives only the original request. It extracts the object path, fields
   to use and fields to include only if required. It sees neither schema version.
2. For each schema, code starts from the fields to use. At the specified object
   it adds authorized values for missing `required` fields and for dependencies
   triggered by present keys. It repeats until the set stops growing, then runs
   the raw validator. A missing necessary value or an invalid result is a failure.
3. The frozen scorer checks exact calls. A separate model-free check feeds the
   resolver the known fixture values. It is reported on its own and never
   substitutes for an extraction error.

The first pass is reused across A and B because the request is byte-identical.
Both stages use the same fixed tool per intent as the previous free-decoding test.
The resolver covers local object presence dependencies in these fixtures. It
takes the extraction as given, so divergence from the original request can still
cause wrong calls. The six existing requests explicitly separate supplied values
into JSON groups. The comparison is a feasibility test on structured requests
with a known tool. General language extraction and production routing require
fresh tests.

Score both schema versions exact on six paired intents. Also report exact
individual calls, extraction accuracy, rejected resolutions and generation
tokens. Compare with the saved raw and summary arms. The prior arms sent 12
requests each. This replay sends six extraction requests because the pairs share
input, so total token counts reflect that reuse. No monetary savings are inferred.

## Reproduction

Use the same Qwen3-1.7B Q8_0 runtime, greedy free decoding and Mac resource
guards. The hard cap is six generation requests and 18 metadata requests (13 for
first preflight plus five for resumed segments).

From `schema-native/` with the prior ledgers and pinned tokenizer:

```bash
umask 077
export PYTHONPATH="$PWD"
runner=analysis/v2-dependency-resolution-v0.1/measure.py
plan=../../../outputs/v2-dependency-resolution-v0.1-plan.json
sha=60e5bf2ac280f88cdfef6f015a13b6559c78e77db84bea1115b9686e4ba1953e
.venv/bin/python "$runner" prepare --plan "$plan" \
  --tokenizer ../../../outputs/v2-holdout-candidate-b-v0.1-authoring/qwen-tokenizer.json
.venv/bin/python "$runner" run --plan "$plan" --sha256 "$sha"
.venv/bin/python "$runner" report --plan "$plan" --sha256 "$sha"
```

The prior experiment remains separate. E1 and E2 stay gated.
