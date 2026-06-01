# Model/Data GitHub Release Package

Generated from the 2026-05-30 reproducibility package and synchronized to GitHub on 2026-06-01.

This repository is the public model, data and code release for the China captured-CO2 allocation screening framework. It is intentionally narrower than the journal submission package. It contains reproducible model code, model inputs, model outputs, validation traces, and synchronized interactive-map data references. It does not contain manuscript files, Supporting Information documents, figure slide decks, journal-upload artwork, or submission administrative files.

## Included Scope

- `src/`: reusable model package code.
- `scripts/`: model-building, validation, stress-test, map-data and support-layer scripts.
- `tests/`: smoke and regression tests for the current model package.
- `data/real_inputs*`: current model-ready input trees and provenance inputs retained for reproducibility.
- `output/`: current model outputs, including LP summaries, stress tests, AI/ML support-layer artifacts and validation reports.
- `docs/release_20260530/`: model-repository manifests and GitHub synchronization validation notes.
- `pyproject.toml`, `README.md`, `DATA_AVAILABILITY.md`, and reproducibility documentation.

## Excluded Scope

The journal manuscript, Supporting Information document, figure presentation files, exported submission figures and editorial revision notes are excluded from this model/data repository. They remain part of the private submission workspace and are not needed to run or inspect the model code.

## Current Headline Row

The current policy-supported 2060 climate-constrained LP row reports 86.204 Mt CO2 yr-1 managed, 54.617 Mt CO2 yr-1 durable, 72.157 Mt CO2e yr-1 net avoided and 49.716 BUSD yr-1 profit. Negative-net-avoided selected flow and profitable climate-negative selected flow are both zero in that row.

## Integrity Files

- `00_FILE_MANIFEST.csv`: repository-relative model/data files with size and SHA-256.
- `00_SHA256_MANIFEST.csv`: same model-repository checksum table for audit use.
- `00_LARGE_FILES_NOT_COPIED_manifest.csv`: model-repository exclusion statement for the GitHub sync.
- `github_sync_validation_20260601.md`: validation commands and results from the GitHub replacement pass.

## Interactive Map

The interactive map is maintained in a separate repository. Its root data and static-site data were synchronized from the current model output and verified by JSON parsing plus SHA-256 equality checks.
