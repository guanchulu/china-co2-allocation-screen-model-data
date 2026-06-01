# Model Version and Lineage

## Current Release

This repository contains the current 2030-2060 dynamic China CO2 allocation screening model and its lightweight reproducibility data package.

It was assembled from the current local upload-ready reproducibility package.

The release is intentionally curated. It contains model code, selected current scripts, model-ready inputs, processed derivatives, lightweight output summaries and audit files. It does not contain the complete local working package, manuscript files, SI documents, PowerPoint files or submission artwork.

## What Counts as the New Model

The new model is defined by these features:

1. Annual 2030-2060 dynamic route screening.
2. Common carbon-fate ledger across storage, mineralization, fuels, chemicals, DAC and EOR overlay.
3. Separate accounting for managed CO2, durable CO2, net avoided CO2e, recycled carbon, end-of-life release, product revenue and policy revenue.
4. Linear-programming allocation rather than route ranking alone.
5. Product-market ceilings converted to CO2-equivalent outlet capacity.
6. H2, low-carbon electricity, storage, mineralization, product-market and deployment constraints.
7. Lower-threshold city screening, micro-source diagnostics and DAC fallback classification.
8. Conservative sensitivity for C-grade recycled-carbon product revenue.
9. Figure-source data and claim-to-evidence traceability files.

## What Is Excluded as Old or Non-Release Material

The following are deliberately excluded:

- old static route-ranking prototypes;
- pre-dynamic model outputs;
- old figure rollback folders;
- old manuscript drafts and reviewer working files;
- Word, PowerPoint and Origin working products;
- high-resolution submission figures;
- raw third-party downloads;
- very large hourly/scenario intermediate files;
- local scratch folders and Python cache files.

This separation is important. The manuscript claims should be checked against the current source-data and output files in this repository, not against old figures or old local model folders.

## Relation to Earlier GitHub Repositories

This repository should be treated as the current model/data release candidate. Earlier repositories or local folders may contain useful development history, but they should not be cited as the final source for manuscript values unless a file is explicitly copied into this release.

## Claim Boundary

The model supports screening-level claims such as:

- the 2060 policy-supported portfolio manages 86.2 MtCO2 yr-1 and retains 54.6 MtCO2 yr-1 durably under stated assumptions;
- private profit and durable climate service diverge;
- C-grade recycled-carbon routes contribute profit and throughput but no durable retained CO2;
- durable targets above the selected portfolio require additional storage, mineralization, H2, low-carbon power, hubs and MRV;
- city-chain selection is spatially heterogeneous and constrained.

The model does not support final project siting, reservoir-permitting decisions, legal credit eligibility, bankable SAF plant economics or vendor-grade process design.
