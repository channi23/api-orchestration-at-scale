# Per-field extraction comparison

Locked on 2026-11-28 before generation. The
[five-tool comparison](../v2-dependency-multitool-v0.1/RESULTS.md) found
that missing unconditional values and overlapping groups still blocked exact
calls. This test compares the original two-group extractor with one explicit
decision for every field of the selected tool.

The six new prose requests use the existing synthetic incident-management
tools and five-tool catalogs. Requests and values are new; the schemas and
tool descriptions are reused. Each intent has two raw schemas, differing
only in the target's `dependentRequired` map. The tool list and user request
are identical across extraction arms. Both arms use one extraction per intent,
because schema version plays no part in extracting the supplied values.

- **Two groups:** Use the original prompt, returning `tool`, `always`, and
  `only_if_required`.
- **Per field:** Return `tool` and one decision object per field of the chosen
  tool. Each field is marked `always`, `if_required`, or `omit`. Only the
  first two labels carry a user-supplied value. Any incomplete decision set or
  invalid envelope is scored as a failure. Valid decisions map back to the
  two value groups before resolution.

Both methods use the same resolver, original raw validator, and exact-call
scorer. The resolver derives the path and applies the dependency map from the
selected tool, without consulting the intended tool or expected answer.
The offline audit enumerates subsets of each request's conditional fields
and checks the unique smallest valid argument object. This independently
verifies mechanically generated expected calls.

The primary endpoint is **both schema versions exactly correct**, paired by
intent. Report exact calls, exact extractions, valid intended-tool selections,
paired wins and losses, and token use. Track incomplete decisions and rejected
resolutions as errors. This comparison tests the two complete extraction
prompts and output contracts. It does not isolate the effect of wording
from the effect of the output format.

## Reproduction

Use Qwen3-1.7B Q8_0 with the pinned Metal runtime and greedy free decoding.
Seed 281130 fixes the order. The cap is 12 generation calls and 30 metadata
requests (25 first-pass requests plus five for resumed segments). Existing
resource guards apply. Scoring starts after model unload.

From `schema-native/` with the prior manifests and pinned tokenizer:

```bash
umask 077
export PYTHONPATH="$PWD"
runner=analysis/v2-field-decisions-v0.1/measure.py
plan=../../../outputs/v2-field-decisions-v0.1-sealed.json
sha=cdfac39d61eb559d204ff034ae5854ed9ec39390c57d1654631a6984ed1dd68c
.venv/bin/python "$runner" prepare --plan "$plan" \
  --tokenizer ../../../outputs/v2-holdout-candidate-b-v0.1-authoring/qwen-tokenizer.json
.venv/bin/python "$runner" run --plan "$plan" --sha256 "$sha"
.venv/bin/python "$runner" report --plan "$plan" --sha256 "$sha"
```

Earlier benchmarks and training gates remain separate.
