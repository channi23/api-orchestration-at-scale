# Order-flexible grammar for per-field extraction

Locked on 2026-11-28 before inference. The
[free-decoding test](../v2-field-decisions-v0.1/RESULTS.md) rejected all six
per-field replies due to envelope, roster, or decision-format errors. This
diagnostic reuses the exact same six per-field prompts and adds only an
explicit GBNF grammar to the request.

The grammar is compiled from visible tool and field declarations. It encodes
the selected tool's roster, one decision per field, the three decision labels,
the presence of a value for the two positive labels, and the declared string
or Boolean value type. It permits either envelope member order, every field
permutation, and either decision-member order. It bounds inter-token whitespace,
and it uses ordinary JSON spellings for known property names. The decoder sees
no expected values, expected tool, or dependency rules. Choosing which value
belongs in which decision remains the model's job. This is a direct grammar
for this extraction contract, separate from the E0b raw-schema experiment.

Before any generation, the native probe linked to the pinned llama.cpp binary
library must accept all tested valid witness permutations and reject every
invalid witness, including the six stored free-decoding replies. Those checks
use characters. Each live reply is checked against the grammar again and
scored with the original parser and resolver. A legal truncated prefix counts
as a failed extraction. An illegal prefix or nonconforming completed response
is an infrastructure failure.

The primary outcomes are **valid extraction contract** and **both schema
versions exactly correct** on six paired intents. Compare to the unchanged
free per-field replies. The saved two-group format is a separate practical
comparator. Report exact extractions, paired wins and losses, exact calls,
and tokens. This is a diagnostic on already observed synthetic requests.

## Reproduction

Use the same Qwen3-1.7B Q8_0 Metal model, template, and greedy settings.
The cap is six generation calls and 18 metadata calls (13 initial checks plus
five for resumed segments). Resource guards apply and the server unloads before
scoring.

From `schema-native/`, build the helper against the already configured runtime
and reproduce the run using the existing free-plan and ledgers:

```bash
umask 077
export PYTHONPATH="$PWD"
p=analysis/v2-field-grammar-v0.1
clang++ -std=c++17 -O2 -I.tools/llama.cpp/src -I.tools/llama.cpp/include \
  -I.tools/llama.cpp/ggml/include -I.tools/llama.cpp/vendor "$p/audit.cpp" \
  -L.tools/llama.cpp/build-metal/bin -lllama \
  -Wl,-rpath,"$PWD/.tools/llama.cpp/build-metal/bin" -o .tools/native-field-grammar-audit
plan=../../../outputs/v2-field-grammar-v0.1-sealed.json
sha=810de3d47a5b2857127097ced1827e3fbc583b9d8be3d15b0b75165e3235ccf1
.venv/bin/python "$p/measure.py" prepare --plan "$plan" \
  --free-plan ../../../outputs/v2-field-decisions-v0.1-sealed.json
.venv/bin/python "$p/measure.py" run --plan "$plan" --sha256 "$sha"
.venv/bin/python "$p/measure.py" report --plan "$plan" --sha256 "$sha"
```

The plan pins the exact helper binary for this run. A rebuild with different
binary bytes requires a new plan. Earlier ledgers and training gates remain
separate.
