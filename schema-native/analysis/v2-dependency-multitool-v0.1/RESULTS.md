# Five-tool dependency resolution results

Qwen3-1.7B Q8_0 completed all 18 requests on 2026-11-28 under the
[locked protocol](README.md). On six fresh synthetic incident-management
requests, extraction plus deterministic resolution got **6/12 exact calls**
versus **3/12** for direct generation. It completed **3/6 pairs** with both
schema versions exact versus **0/6**. The paired endpoint gained three and
lost zero. At the call level it corrected four and regressed one.

| Method | Exact calls / 12 | Required version exact / 6 | Optional version exact / 6 | Complete pairs / 6 |
| --- | ---: | ---: | ---: | ---: |
| Raw five-tool generation | 3 | 2 | 1 | 0 |
| Tool and value extraction, then resolution | 6 | 3 | 3 | 3 |
| Known inputs and resolution, model-free | 12 | 6 | 6 | 6 |

Direct generation selected the intended tool in all 12 calls. Five of six
extractions passed the strict contract and named the intended tool. The
sixth named the intended tool in its text but put the operator ID in both
value groups. Strict parsing rejected it, giving the extraction arm a locked
intended-tool count of 10/12 across the reused variants. Its required-version
call was the one regression from raw.

The resolver rejected both versions of the page and closure cases because the
model omitted an unconditional value. It dropped the message text in one
and the final status in the other. The closure extraction also put conditional
values into the unconditional group. The model-free control verified both
schema versions when given complete authorized values and the intended tool.
These failures locate the remaining problem in the extraction contract and
value recovery on this catalog.

The six shared calls used 5,570 prompt and completion tokens versus 19,302
for the 12 direct calls. This traffic difference includes reuse across the
A/B cases and shorter catalog views. It describes these paired runs and
does not establish a deployment cost reduction. The study covers six synthetic
intents using five closely related tools per request in one domain.

## Verification

- The offline audit confirmed five tools per request, coverage of all five
  target positions and identical A/B catalogs apart from the target's
  dependency map. Mock scoring confirmed the resolver uses the model-selected
  tool and rejects invalid extraction envelopes.
- All 18 live prompt lengths matched the plan (853 to 1,600 tokens). The ledger
  records 37 metadata charges and 18 generation charges.
- The Mac passed admission with 8.11 GiB available. Across 73 resource samples,
  memory pressure was normal, thermal state stayed nominal, and system swapout
  growth was zero. The model unloaded before scoring.
- The [machine-readable report](report.json) reproduced byte for byte.
  Report SHA-256
  `322de4696e8d59f5e04875a64627030cfd1a01d45b35966963fa5f8043c5b3b3`.
- All 289 tracked tests passed (269 package, 12 original evaluator and eight
  power-planning).

Raw responses and host logs remain local. The frozen exploratory ledger retains
its published hash. Training remains gated.
