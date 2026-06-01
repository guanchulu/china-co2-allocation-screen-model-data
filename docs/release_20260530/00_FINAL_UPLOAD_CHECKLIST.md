# Final Model/Data Upload Checklist

## Repository Scope

- [x] Current model code is present in `src/` and `scripts/`.
- [x] Current model inputs are present under `data/real_inputs*`.
- [x] Current model outputs are present under `output/`.
- [x] AI/ML support-layer inventory, predictions and artifacts are present under `output/ai_enhancement_layer_optimistic_proxy_v2`.
- [x] Manuscript, Supporting Information, figure slide decks and journal-upload artwork are excluded from this repository.

## Scientific Consistency Checks

- [x] Current 2060 LP headline row matches the manuscript boundary: 86.204 managed, 54.617 durable, 72.157 net avoided and 49.716 profit.
- [x] Negative-net-avoided selected flow is zero.
- [x] Profitable climate-negative selected flow is zero.
- [x] AI/ML artifacts are described as support/proxy evidence, not as autonomous final allocation results.
- [x] Interactive-map data are synchronized with current model output.

## Technical Checks

- [x] Python compile check passed for `src/` and `scripts/`.
- [x] Test suite passed.
- [x] Map JSON parse and root/static hash checks passed.
- [x] Repository artifact scan found no manuscript, SI or slide-deck files.
- [x] Model-only manifests were regenerated after cleanup.
