# Paired dependency presentation results

Qwen3-1.7B Q8_0 completed all 36 free-decoding requests on 2026-11-28 under
the [locked protocol](README.md). The dependency summary, the equal-length
generic reminder, and the raw schema each scored **3/12 exact calls** and
**0/6 pairs with both versions exact**. The summary won or lost no complete
pairs against either comparator.

| Prompt | Exact calls / 12 | Exact required cases / 6 | Exact optional cases / 6 | Both versions exact / 6 | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Raw schema | 3 | 3 | 0 | 0 | 6,145 |
| Generic schema reminder | 3 | 3 | 0 | 0 | 6,463 |
| Dependency summary | 3 | 3 | 0 | 0 | 6,482 |

The summary produced the other schema version's exact answer in five of the
six optional cases. These five outputs passed the optional schema while adding
fields the request asked to omit when optional. In the availability pair, the
summary explicitly said that `override` triggers `reason` in version B.
The supplied field was `available: false`, with no `override`. Qwen still
sent `reason: "maintenance"`. In other cases it introduced an empty string
for an unrequested trigger field. For example, it sent `instrument: ""`
with the meter reading in the required-schema version.

Across arms, each set of 12 calls had seven schema-valid argument errors and
two schema-invalid errors. The error counts alone do not show that each arm
produced the same outputs. The optional version of the map case, for example,
was schema-invalid with the raw schema and generic reminder and became valid
but remained inexact with the summary.

The result differs from the [tuple test](../v2-tuple-replication-v0.1/RESULTS.md).
The tested rule summary helped with slot placement and produced no exact-call
gain for these field dependencies. The result is bounded to these six
synthetic intents, one model, and the locked note wording. The test did not
measure grammar enforcement or a request-specific dependency solver.

## Verification

- Offline validation checked all six schema pairs and selected a unique
  smallest valid subset of the supplied fields in each cell. A's answer
  validated under both schemas, and B's answer validated only under B. Removing
  each dependency map left the A and B schemas identical.
- The live context preflight matched all 36 prompt lengths (426 to 589 tokens).
  The ledger records 73 metadata charges and 36 generation charges.
- The Mac passed admission at 8.26 GiB available and offloaded all 29 layers to
  Metal. Across 145 resource samples, memory pressure was normal, thermal state
  was nominal, and system swapout growth was zero. The server unloaded before scoring.
- The [machine-readable report](report.json) reproduced byte for byte.
  Report SHA-256
  `14b07ba09b99885aa0785c75f3cbf59897d8f8bd1941bac9a0013cd6d2284ad1`.
- All 280 tracked tests passed across the package, original evaluator and
  power-planning suites.

Raw responses and host logs stay local. The earlier exploratory results
retain their published hash. Training remains gated.
