# Data Availability

The processed data required to reproduce the model checks, headline values, interactive-map records and lightweight audit tables are included in this repository as model-ready CSV files, processed derivatives and output summaries.

The most important data locations are:

```text
data/raw/
data/catalog/
data/processed/
data/real_inputs/
data/real_inputs_top300/
data/real_inputs_top300_with_dac/
output/china2060_deployment_optimization/
output/final_multiscenario_regression/
output/ai_enhancement_layer_optimistic_proxy_v2/
docs/release_20260530/
```

These files include source and destination registries, annual allocation outputs, selected city-chain tables, carbon-fate ledgers, product-market ceilings, route-margin tables, uncertainty summaries, resource-constraint outputs, durable-target build-out requirements, interactive-map JSON data, AI/ML support-layer diagnostics and audit manifests. Numerical values in manuscript text are rounded for readability; audit values should be traced to the CSV/JSON files.

## Third-Party Data

The model uses public, third-party or literature-derived information, including industrial CO2 source inventories, product-market estimates, route-level techno-economic parameters, policy assumptions, storage and injectivity proxies, electricity and hydrogen assumptions and public geospatial references.

Raw third-party datasets are not fully redistributed in this repository. Large public downloads, raw geospatial products, full emissions-source archives, raw electricity or transport data and provider-specific archives may be excluded from GitHub. Where redistribution is restricted or impractical, this repository provides processed derivatives, variable definitions, source registries, access notes and reproduction scripts.

See:

```text
data/catalog/
docs/MODEL_VERSION_AND_LINEAGE.md
docs/release_20260530/00_LARGE_FILES_NOT_COPIED_manifest.csv
docs/release_20260530/00_SHA256_MANIFEST.csv
```

## AI/ML Support-Layer Artifacts

AI/ML artifacts are included only as a support layer for proxy completion, fast screening, uncertainty expansion and QA. They do not replace the governing carbon-fate equations, annualized screening-margin equations, LP constraints or author-reviewed source-data tables.

The AI/ML inventory and outputs are stored in:

```text
output/ai_enhancement_layer_optimistic_proxy_v2/
scripts/support_layer_20260512/
```

ML-derived quantities should be treated as proxy or support data unless independently grounded in public, audited or peer-reviewed sources.

## Large Intermediate Files

Some large hourly and scenario intermediate files are not stored in GitHub because they are too large for a clean source-data repository. These files can be regenerated from the scripts and model-ready assumptions or deposited later in a DOI-backed archive if exact raw intermediate preservation is required.

## Excluded Submission Files

This repository intentionally excludes manuscript Word files, Supplementary Information Word files, PowerPoint files, high-resolution submission figures and review-working drafts. Those files belong to the submission package, not the public model/data repository.

## Manuscript Statement

Suggested manuscript text:

The model code, model-ready inputs, processed source-data files, interactive-map data and lightweight reproducibility outputs are available at the project GitHub repository. Large raw third-party datasets and large intermediate hourly/scenario files are not redistributed through GitHub; the repository provides processed derivatives, source registries and reproduction notes where redistribution is restricted or impractical. A DOI-backed archival release of the repository will be created before publication and linked in the final version.
