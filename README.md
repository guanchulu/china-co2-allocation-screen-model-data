# China CO2 Allocation Screen Model and Data

This repository contains the current reduced-order, city-resolved CO2 allocation screening model and the model-ready data used for the 2030-2060 China captured-CO2 route-choice analysis.

This is a reproducibility package for the new allocation model. It is not the complete manuscript submission package. Manuscript Word files, Supplementary Information Word files, PowerPoint files, reviewer drafts, high-resolution submission figures and old figure rollback folders are intentionally excluded.

## Contents

```text
src/                      Python package implementing the reduced-order screening model
scripts/                  Current model-building, scenario, audit and figure-source scripts
tests/                    Regression tests for model balances
data/                     Compatibility copy of model-ready inputs used by tests/scripts
data/model_ready/         Model-ready CSV inputs and scenario assumptions
data/processed/           Processed derivatives from public or literature-derived sources
data/real_inputs_top300_with_dac/
                           Current top-source plus DAC model-ready spatial input layer
data/figure_source_data/  Source-data CSV files used for the main figures
output/                   Lightweight reproducibility outputs, summaries and audit tables
docs/                     Model-lineage, data-availability and claim-boundary documents
```

## Current Model Boundary

The current model is a national screening framework, not a final investment model, plant-level engineering design, reservoir simulator, legal policy audit or permitting-grade siting map. It evaluates captured CO2 route choices using annualized screening margin, carbon-fate accounting, product-market ceilings, spatial transport, low-carbon electricity, hydrogen, storage and mineralization constraints, DAC fallback, EOR overlays, uncertainty and LP-based allocation.

The key claim boundary is that profitable CO2 throughput and durable climate service are not equivalent. In the current 2060 policy-supported portfolio, the model reports:

- managed CO2: 86.2 MtCO2 yr-1
- durable CO2: 54.6 MtCO2 yr-1
- net avoided emissions: 72.2 MtCO2e yr-1
- profit: 49.7 BUSD yr-1

These values are rounded manuscript values. The underlying audit values are stored in the source-data and output CSV files.

## New Model Versus Old Model

This repository is for the new 2030-2060 annual dynamic allocation model. It supersedes older static, pre-dynamic or figure-prototype model folders.

The new model includes:

- annual 2030-2060 trajectories rather than decadal-only or static route outputs;
- a unified carbon-fate ledger separating managed CO2, durable retained CO2, recycled carbon, end-of-life release and net avoided CO2e;
- separate private-profit and durable-climate-service accounting;
- lower-threshold city screening, micro-source classification and DAC fallback diagnostics;
- LP allocation and durable target build-out diagnostics;
- H2, low-carbon electricity, product-market, storage and deployment constraints;
- C-grade recycled-carbon product-revenue sensitivity;
- figure-source data and audit manifests for manuscript traceability.

Older manuscript drafts, old figure systems, rollback figures, raw third-party downloads and pre-dynamic source packages are not part of this repository. See `docs/MODEL_VERSION_AND_LINEAGE.md`.

## Quick Start

Install the package locally:

```powershell
py -3 -m pip install -e .
```

Run tests:

```powershell
$env:PYTHONPATH = "src"
py -3 -m pytest -q
```

Typical current-model entry points:

```powershell
$env:PYTHONPATH = "src"
py -3 scripts/run_annual_optimistic_proxy_pipeline.py
py -3 scripts/run_china2060_optimistic_profitability.py
py -3 scripts/run_model_credibility_constraint_audit.py
py -3 scripts/run_c_grade_recycled_premium_sensitivity_20260516.py
py -3 scripts/validate_manuscript_conclusions.py
```

Some scripts require raw third-party data or large hourly intermediate files that are not stored in this GitHub repository. The lightweight source-data and audit files needed to verify the reported figures and headline values are included.

## Data and Code Availability Statement

For manuscript use:

The model code, model-ready inputs, processed source-data files and lightweight reproducibility outputs are available at this repository. Large raw third-party datasets and large intermediate hourly/scenario files are not redistributed here; the repository provides processed derivatives, source registries and reproduction notes where redistribution is restricted or impractical. A DOI-backed archival release should be created before publication.

## Repository Status

Release staging date: 2026-05-21

Current status: GitHub model/data release candidate. Before formal publication, freeze a tagged release, generate a DOI archive, and record the exact commit hash in the manuscript.
