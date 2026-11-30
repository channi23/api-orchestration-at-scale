# Per-field extraction results

Qwen3-1.7B Q8_0 completed all 12 extraction requests on 2026-11-28 under
the [locked protocol](README.md). The original two-group format scored
**7/12 exact calls and 3/6 complete pairs**. The per-field format scored
**0/12 exact calls and 0/6 complete pairs**, losing three pairs with no wins.

| Extraction format | Exact calls / 12 | Complete pairs / 6 | Exact extractions / 6 | Total tokens |
| --- | ---: | ---: | ---: | ---: |
| Two groups | 7 | 3 | 2 | 5,587 |
| Per-field decisions | 0 | 0 | 0 | 5,891 |

All six per-field replies named the intended tool and were parseable JSON.
Each violated the required output contract. Three failed the full field-roster
check by leaving out an unspecified field. The remaining three had the full
roster and failed the individual-decision contract. They used scalar values
or JSON inside a string, added a value to an omit decision, or used
`required` in place of the declared label `always`. Some incomplete
replies also mixed plain values and decision objects.

The results locate the loss before dependency resolution. The two-group
format still had an overlapping-group rejection and a missing required
value, and it allowed one schema-valid wrong call. The per-field format
used 304 additional tokens (5.4%) across the six paired requests. This
test covers two prompt and output contracts, one model and six fresh
requests using the same synthetic catalog. It did not measure a grammar
that enforces the per-field contract.

## Verification

- Offline checks reproduced the frozen catalogs and uniquely minimal
  valid arguments for both versions of all six requests. Mock scoring passed
  both contracts and confirmed rejection of incomplete field rosters.
- All 12 live prompt lengths matched the plan (856 to 910 tokens). The
  ledger recorded 25 metadata charges and 12 generation charges.
- The Mac passed admission at 8.48 GiB available. Across 49 resource
  samples, memory pressure was normal, thermal state was nominal and system
  swapout growth was zero. The server unloaded before scoring.
- The [machine-readable report](report.json) reproduced byte for byte.
  Report SHA-256
  `57b44fef90cb636b1f7dfa43eed402c3ef3de75a2707d1211c5e868dba9cb361`.
- All 289 tracked tests passed (269 package, 12 original evaluator and eight
  power-planning).

Raw responses and host logs remain local. The prior exploratory ledger
retains its published hash. Training stays gated.
