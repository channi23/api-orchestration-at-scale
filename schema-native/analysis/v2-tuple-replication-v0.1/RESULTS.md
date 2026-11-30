# Fresh tuple presentation results

Qwen3-1.7B Q8_0 completed all 96 free-decoding calls on 2026-11-28 under the
[locked protocol](README.md). The slot summary got both schema versions exactly
right on **9/12 paired comparisons** versus **3/12** for the equal-length generic
schema reminder. Six pairs improved, none regressed, and those six improvements
came from four of the six intents.

| Prompt | Exact calls / 24 | Both versions exact / 12 | Exact conflict cells / 12 | All four exact / 6 intents |
| --- | ---: | ---: | ---: | ---: |
| Raw schema | 18 | 6 | 7 | 2 |
| Format-only note | 15 | 4 | 6 | 1 |
| Generic schema reminder | 14 | 3 | 6 | 0 |
| Slot summary | 21 | 9 | 10 | 4 |

The generic schema reminder lost one paired comparison against the format-only
note and won zero. The format-only note won one pair and lost three against raw.
The generic note's improvement in the original K08 example did not carry over
to these six new intents. With the tested slot summary, Qwen more often placed the
request's values according to the schema, including where schema and mention
order disagree.

All three slot-summary misses violated the raw schema. In one, Qwen included both
requested integers in the wrong order. In the other two, both from the reversed
nested archive tuple, Qwen emitted an object with schema syntax such as `enum`
where the instance should contain the cadence string. No arm completed both
schema versions for that intent. These are six synthetic intents around one
keyword, `prefixItems`. The experiment measures response differences under these
specific renderings. A wider claim about prompt wording, model capability,
generalization, or deployment cost requires a separate comparison.

## Verification

- The offline check verified a single valid permutation of the supplied values
  for each of the 24 cells. The three added notes matched in token count and
  placement within each cell. Mock responses exercised exact pair scoring,
  wrong-order classification, and paired wins and losses before generation.
- All 96 live prompt lengths matched the locked plan, spanning 435 to 548 tokens.
  The ledger contains exactly 193 preflight charges and 96 generation charges.
- The M4 Mac passed admission at 8.25 GiB available and offloaded all 29
  layers to Metal. Across 385 recorded resource samples, memory pressure was
  normal, thermal state was nominal and system swapout growth was zero. The
  server unloaded before scoring.
- The [machine-readable report](report.json) reproduced byte for byte from the
  same plan and local response ledger. Report SHA-256
  `10bed26d4662d87163dbc5cf497e9c2d65274e595c6453b58f502157facc87e7`.
- All 280 tracked tests passed (260 package, 12 original evaluator and eight
  power-planning).

Raw responses and resource logs stay local. The frozen v2 response ledger retains
its published hash. Training remains gated.
