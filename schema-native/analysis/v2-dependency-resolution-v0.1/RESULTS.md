# Deterministic dependency resolution results

Qwen3-1.7B Q8_0 completed the six extraction requests on 2026-11-28 under
the [locked protocol](README.md). The end-to-end extraction and resolution
arm scored **0/12 exact calls**. The resolver scored **12/12** when given the
known fixture inputs in the separate model-free control.

| Method | Exact calls / 12 | Both schema versions exact / 6 |
| --- | ---: | ---: |
| Saved raw schema | 3 | 0 |
| Saved dependency summary | 3 | 0 |
| Qwen extraction and deterministic resolution | 0 | 0 |
| Known inputs and deterministic resolution | 12 | 6 |

The resolver rejected five structurally well-formed extractions under both
schema versions. In those five, both value groups were exactly right but
the object path was wrong. Four top-level requests put the supplied field
name in the path, such as `["station"]` instead of `[]`. In the nested
map request, Qwen returned `["profile.export"]` as one property name instead
of `["profile", "export"]`. In the remaining request Qwen emitted lists of
field names where the extraction contract required objects containing values.
The parser rejected that reply before resolution.

## Post-run path replay

An offline diagnostic reused the five well-formed extractions and replaced
only the path. It walked the schema's `properties` tree and used the path
to its unique object that declares `dependentRequired`. It kept both value
groups as emitted. The malformed reply remained a failure for both versions.
This produced **10/12 exact calls and 5/6 complete pairs** without any new
generation. The path replay was chosen after looking at the errors and is
separate from the locked result. The six fixtures all have one such object
scope and explicitly group their supplied values in the request. A future
prospective test is needed for less structured requests or multiple scopes.

## Verification

- Five focused tests exercised false-valued trigger presence, cyclic and
  transitive dependencies, nested paths, missing required values, type
  rejection, and strict extraction parsing. The model-free control verified
  12/12 resolutions against the original validator and the expected calls.
- All six live prompt lengths matched the plan (160 to 173 tokens).
  The ledger has six generation and 13 metadata charges. The model used
  1,254 prompt and completion tokens across the six extractions, shared across
  12 cases. This is a traffic count for a failed end-to-end arm.
- Admission passed at 7.75 GiB available. All 25 resource samples showed
  normal memory pressure, nominal thermal state and zero swapout growth.
  The model unloaded before scoring.
- The [locked report](report.json) reproduced byte for byte. Report SHA-256
  `39de534eb3ddf641e4a8af46ddd373878f84c95132c1aa07137a9c4e1b4c84b7`.
- All 285 tracked tests passed (265 package, 12 original evaluator and eight
  power-planning).

Raw outputs and resource logs remain local. The prior exact scores and
response ledgers remain separate. Training stays gated.
