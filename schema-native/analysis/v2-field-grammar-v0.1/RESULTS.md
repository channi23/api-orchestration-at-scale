# Order-flexible per-field grammar results

Qwen3-1.7B Q8_0 completed the six constrained requests on 2026-11-28
under the [locked protocol](README.md). The same per-field prompts went from
**0/6 to 6/6 valid extraction contracts** and from **0/12 to 12/12 exact calls**
across the two schema versions. Only the constrained requests supplied the
explicit output grammar. The earlier free outputs and scores are preserved.

| Method | Valid extraction contract / 6 | Exact calls / 12 | Complete pairs / 6 | Total tokens |
| --- | ---: | ---: | ---: | ---: |
| Saved free per-field | 0 | 0 | 0 | 5,891 |
| Saved free two groups | 5 | 7 | 3 | 5,587 |
| Per-field with order-flexible grammar | 6 | 12 | 6 | 5,986 |

The constrained arm won six pairs against the free per-field arm and
three against the free two-group arm, with zero pair losses. All six live
replies terminated normally and passed the native grammar and strict
extraction parser. Five extractions matched the expected placement of
values into the two groups. In the closure case, Qwen put both
unconditional values into the conditional group. The raw required fields
caused the resolver to include those supplied values, so both finished
calls were still exact.

Total tokens increased by 95 (1.6%) versus free per-field. Median request
wall time was 2.71 seconds versus 2.61 seconds for the saved free per-field
replies, an observation across separate short runs. This was a diagnostic on
six previously observed synthetic requests. It tests a typed extraction
grammar and downstream resolution, with no measured larger-model
comparison or dollar cost.

## Verification

- The pinned native helper accepted 2,460 valid witness checks across the
  six catalog grammars, including all field permutations and both envelope
  member orders. It rejected all 306 invalid checks, including all six
  saved free per-field replies. These were character-level checks.
- All six live prompt lengths reproduced the original per-field lengths.
  The ledger recorded 13 metadata requests and six generation requests.
- The Mac passed at 8.35 GiB available. Across 25 resource samples, pressure
  was normal, thermal state was nominal and system swapout growth was zero.
  The server unloaded before scoring.
- The [machine-readable report](report.json) reproduced byte for byte.
  Report SHA-256
  `3f1caa0a59d0e335b4b2869ae5cb84b41964443c6817fcb297e170b30ce1deea`.
- All 289 tracked tests passed (269 package, 12 original evaluator and eight
  power-planning).

Raw replies and host logs stay local. Training stays gated.
