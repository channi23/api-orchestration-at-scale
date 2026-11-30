# Prospective dependency scope results

Qwen3-1.7B Q8_0 completed all 18 requests on 2026-11-28 under the
[locked protocol](README.md). On six new prose requests, Qwen value extraction
plus deterministic scope and dependency resolution got **9/12 exact calls**
versus **3/12** for direct generation. It got both schema versions right on
**4/6 intents** versus **0/6**. The paired endpoint gained four and lost zero.
At the individual-call level, the new pipeline corrected seven calls and
regressed one.

| Method | Exact calls / 12 | Required version exact / 6 | Optional version exact / 6 | Complete pairs / 6 |
| --- | ---: | ---: | ---: | ---: |
| Raw schema | 3 | 3 | 0 | 0 |
| Qwen value extraction plus resolution | 9 | 5 | 4 | 4 |
| Known values plus resolution, model-free | 12 | 6 | 6 | 6 |

Qwen extracted both value groups exactly on **3/6** requests. The resolver
completed both export calls despite a group error because the model captured
all values and the schema's ordinary required fields restored the two
unconditional arguments. In the sensor case, Qwen incorrectly put voltage
in the unconditional group, so it passed validation while adding an
unrequested field in the optional version. The audit extraction omitted
the audit ID, so both versions were rejected. This includes the one call
that direct generation had gotten right.

The six shared extractions used 1,601 prompt and completion tokens. The
12 direct calls used 6,594. This comparison includes reuse across the A/B
versions and shorter extraction prompts. It uses one known tool and one
dependency scope per schema. The results describe an exploratory prototype on
these six synthetic requests. A multi-tool study or cost claim needs
separate evidence.

## Verification

- All 12 known-input calls passed the raw validator and exact scorer.
  The scope tests covered a root scope, deep nesting, absence, ambiguity,
  and unsupported schema forms. Offline checks verified only the dependency
  maps differ within pairs and the extractor sees no path or dependency rules.
- The live preflight matched all 18 prompt lengths (209 to 599 tokens).
  The ledger recorded 37 metadata requests and 18 generation requests.
- The Mac passed admission at 7.86 GiB available. Across 73 resource samples,
  memory pressure was normal, thermal state was nominal, and system swapout
  growth was zero. The server unloaded before scoring.
- The [machine-readable report](report.json) reproduced byte for byte.
  Report SHA-256
  `875160a57d6aa694fb1757316b646d9150772735cf790e53b8c444c30f93a107`.
- All 289 tracked tests passed (269 package, 12 original evaluator and eight
  power-planning).

Raw responses and host logs stay local. The frozen exploratory response ledger
retained its published hash. Training remains gated.
