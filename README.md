# API Orchestration at Scale

This project studies whether small language models can use JSON Schema to select the right API tool and produce the arguments the user intended. The experiments measure schema validity and exact tool-call accuracy separately. A valid call can still contain the wrong value or include a field the user asked to omit.

## Results and current work

| Study | What it tests | Evidence |
| --- | --- | --- |
| Schema representation | How five ways of presenting the same tool catalog affect tool selection and argument accuracy. | [Results](experiment/analysis/full-v2/REPORT.md) · [Reproduction guide](experiment/README.md) |
| E0 | Free versus constrained decoding with raw and minified schemas on 1,200 paired requests. | [Interpretation](schema-native/analysis/e0-clean-v1/INTERPRETATION.md) · [Run report](schema-native/analysis/e0-clean-v1/REPORT.md) |
| E0b | The effect of enforced JSON object key order and a strategy that retries invalid free outputs with constraints. | [Interpretation](schema-native/analysis/e0b-amendment3-v1/INTERPRETATION.md) · [Run report](schema-native/analysis/e0b-amendment3-v1/REPORT.md) |
| v2 | A broader exploratory benchmark and a prototype that extracts the user's intent before applying schema rules in code. | [Exploratory baseline](https://github.com/channi23/api-orchestration-at-scale/blob/bc02559/schema-native/analysis/v2-exploratory-baseline-v0.1/RESULTS.md) · [Prototype results](https://github.com/channi23/api-orchestration-at-scale/blob/bc02559/schema-native/analysis/v2-field-grammar-v0.1/RESULTS.md) · [Draft PR](https://github.com/channi23/api-orchestration-at-scale/pull/7) |

E0b isolated an 18-percentage-point key-order effect on the pooled tool-selection tasks for one model and decoder. The v2 prototype results are exploratory. The next comparison evaluates direct constrained generation and structured extraction followed by code on held-out schemas. Training remains gated pending a larger held-out evaluation.

## Reproduce the experiments

- [Schema-native setup and commands](schema-native/README.md)
- [E0b protocol](schema-native/E0B_PLAN.md)
- [Apple Silicon resource guide](schema-native/RESOURCE_GUIDE.md)
