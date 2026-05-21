# Data Availability

The processed data required to reproduce the figures, tables and headline results are included in this repository as model-ready CSV files, processed derivatives, figure-source CSV files and lightweight output summaries.

The most important data locations are:

```text
data/model_ready/
data/processed/
data/real_inputs_top300_with_dac/
data/figure_source_data/
output/
```

These files include annual allocation outputs, selected city-chain tables, carbon-fate ledgers, product-market ceilings, route-margin tables, uncertainty summaries, resource-constraint outputs, durable-target build-out requirements, figure-source mappings and audit manifests. Numerical values in the manuscript are rounded for readability.

## Third-Party Data

The model uses public, third-party or literature-derived information, including industrial CO2 source inventories, product-market estimates, route-level techno-economic parameters, policy assumptions, storage and injectivity proxies, electricity and hydrogen assumptions and public geospatial references.

Raw third-party datasets are not fully redistributed in this repository. The excluded raw files include large public data downloads, raw geospatial products, full emissions-source archives, raw electricity or transport data, and provider-specific archives. Where redistribution is restricted or impractical, this repository provides processed derivatives, variable definitions, source registries, access notes and reproduction scripts.

See:

```text
data/catalog/
data/external/EXCLUDED_DATA_AND_LARGE_FILES.md
docs/MODEL_VERSION_AND_LINEAGE.md
```

## Large Intermediate Files

Some large hourly and scenario intermediate files are not stored in GitHub because they are too large for a clean source-data repository. These files can be regenerated from the scripts and model-ready assumptions or deposited later in a DOI-backed archive if exact raw intermediate preservation is required.

## Manuscript Statement

Suggested manuscript text:

The model code, model-ready inputs, processed source-data files and lightweight reproducibility outputs are available at the project GitHub repository. Large raw third-party datasets and large intermediate hourly/scenario files are not redistributed through GitHub; the repository provides processed derivatives, source registries and reproduction notes where redistribution is restricted or impractical. A DOI-backed archival release of the repository will be created before publication and linked in the final version.
