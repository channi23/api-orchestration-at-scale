# Paired dependency presentation test

Locked on 2026-11-28 before generation. The
[tuple experiment](../v2-tuple-replication-v0.1/RESULTS.md) measured a benefit
from a schema-derived slot summary. This experiment tests the same idea on
`dependentRequired`, which requires additional fields when a named field is
present in the same object.

The six new synthetic intents cover a single trigger, multiple dependent fields,
nested object scope, a false-valued trigger, and a chain of dependencies. Each
request supplies values and instructs the model to include additional fields only
when the schema requires them. The A and B prompts keep the request and tool fixed.
They change only the dependency map. A requires at least one more field than B.
The validator accepts A's exact call under both schemas. B's exact call is valid
only under B. The scorer requires the smallest valid set of supplied fields, as
the request asks. A schema-valid extra field is an exact-call error.

The three prompts in each cell are:

- **Raw schema** with the common tool-call policy.
- **Generic reminder** to read the schema, padded with output-format wording.
- **Dependency summary** generated from the schema's scope and field names. It
  restates all rules, including inactive triggers, and supplies no example values.

The reminder and summary have the same rendered token length and placement in
each cell. The raw schema and user request remain identical across the three
prompts. The test uses paired fixed requests, one greedy response per cell and
free decoding. The primary comparison is summary versus generic reminder on
**both schema versions exact** across six paired intents. Summary versus raw is
secondary. Report paired wins and losses, exact A and B calls separately, and
use of the other schema version's expected answer. Findings are descriptive for
these six tasks and the tested notes.

## Reproduction

Use the pinned Qwen3-1.7B Q8_0 Metal profile, 8,192 context and 512 output reserve.
Seed 281127 fixes run order. The budget is 36 generation attempts and 78
non-generating metadata requests, of which 73 are needed on the first pass.
The existing runner enforces Mac memory and thermal guards, tracks swapout,
preserves completed rows on safe resume and unloads before scoring.

From `schema-native/` with the existing tokenizer and runtime:

```bash
umask 077
export PYTHONPATH="$PWD"
runner=analysis/v2-dependency-transfer-v0.1/measure.py
plan=../../../outputs/v2-dependency-transfer-v0.1-plan.json
sha=e795f401a207c44153841b8057d6e68531e1ab4e83188878a5bee63c3f82d3a1
.venv/bin/python "$runner" prepare --plan "$plan" \
  --tokenizer ../../../outputs/v2-holdout-candidate-b-v0.1-authoring/qwen-tokenizer.json
.venv/bin/python "$runner" run --plan "$plan" --sha256 "$sha"
.venv/bin/python "$runner" report --plan "$plan" --sha256 "$sha"
```

The prior exploratory, tuple and E0/E0b campaigns remain separate. E1/E2 stay gated.
