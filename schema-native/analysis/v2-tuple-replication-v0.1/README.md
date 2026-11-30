# Fresh tuple presentation replication

Locked on 2026-11-28, before generation. In the one-intent K08 diagnostic, both
a generic schema note and a slot summary improved exact calls from 3/4 to 4/4
(local report SHA-256
`44f400c4ea4835ea853308930d2e9ca979472cc96b41f6dcd8a12a69492fd244`).
The replication asks whether rule-specific information helps more than reminding
the model to read the schema.

The six new synthetic intents cover distinct-types and same-type enums,
a three-slot tuple, and nested tuples. Within each intent, A and B reverse the
schema's `prefixItems` order, and the forward and reverse requests list the same
named values in opposite orders. Each request delegates placement to the schema.
A model-free permutation check verifies that exactly one ordering of the supplied
values validates in each cell. The first diagnostic's revised policy is reused.

| Arm | Change to the model-visible prompt |
| --- | --- |
| Raw | Schema and request only |
| Format only | Added note repeats the JSON response format |
| Schema reminder | Added note calls attention to the supplied schema, with no slot rules |
| Slot summary | Added note restates position types and all declared enum alternatives |

Within every cell, the three notes have the same rendered token count and
placement. Neutral wording is selected deterministically before replies exist
to match the slot-summary length. The tool, raw schema, request and scoring
contract are the same across arms. The summary is derived from slot schemas,
with no request-specific expected answer. Presentation includes the wording
chosen for a particular note, so findings only cover these tested prompts.

The primary comparison is **slot summary versus generic schema reminder** on
both schema versions exactly correct, paired within each mention order.
Secondary comparisons are **schema reminder versus format only** and **format
only versus raw**. Report 12 intent-by-mention pairs per arm and six
all-four-correct intent counts. The 12 pair outcomes share six underlying
intents. Also report exact calls in the 12 conflict cells per arm, schema
validity, wrong permutations and other failures. Counts and paired wins/losses
are descriptive. No significance test or generalization claim is planned.

## Reproduction

Run order is fixed by seed 281126. Use the prior Qwen3-1.7B Q8_0 profile, 8,192
context, 512 output reserve and free decoding. The cap is 96 generation attempts
and 198 metadata calls (193 required for a fresh segment plus five for
server re-attestation or interrupted preflight). The existing runner monitors
memory pressure, thermal state and swapout and unloads its own server. The ledger
preserves completed request keys on a permitted resume.

From `schema-native/` with the existing pinned runtime and tokenizer:

```bash
umask 077
export PYTHONPATH="$PWD"
runner=analysis/v2-tuple-replication-v0.1/measure.py
plan=../../../outputs/v2-tuple-replication-v0.1-plan.json
sha=e9014686057ecc5eb3c9a124176c18d57bbc75aad6ca92b5b5c979776c06e726
.venv/bin/python "$runner" prepare --plan "$plan" \
  --tokenizer ../../../outputs/v2-holdout-candidate-b-v0.1-authoring/qwen-tokenizer.json
.venv/bin/python "$runner" run --plan "$plan" --sha256 "$sha"
.venv/bin/python "$runner" report --plan "$plan" --sha256 "$sha"
```

The frozen v2 benchmark and the original tuple responses remain separate. E1/E2
stay gated.
