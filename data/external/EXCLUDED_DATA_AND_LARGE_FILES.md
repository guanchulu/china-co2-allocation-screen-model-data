# Excluded Data and Large Files

This repository is a GitHub model/data release, not a full local working archive. The following material is intentionally excluded.

## Raw Third-Party Data

Raw third-party folders under the local package were not copied, including:

- raw CO2 source archives and full emissions-source downloads;
- raw electricity, transport, hydrogen, storage, reservoir, policy and market data;
- cloned external repositories;
- raw geospatial and zipped provider files.

Processed derivatives and source registries are included where suitable.

## Large Model-Ready Intermediates

The annual hourly electricity files were not copied:

```text
hourly_energy_profiles_optimistic_proxy_2030.csv
...
hourly_energy_profiles_optimistic_proxy_2060.csv
```

These are large intermediate files. The release keeps the smaller templates, assumptions, marginal-electricity profile cases and processed summaries.

## Large Scenario Outputs

Large complete scenario matrices and full Monte Carlo or AI intermediate artifacts were not copied if they exceeded GitHub-friendly size limits. Lightweight summaries, manifests, audit outputs and figure-source data are included.

## Manuscript Working Files

The following are excluded because they are not model/data reproducibility artifacts:

- manuscript Word files;
- Supplementary Information Word files;
- PowerPoint and Origin working files;
- reviewer-response drafts;
- old figure rollback folders;
- high-resolution submission panels.

## Rule Used for This Release

Include files that help reproduce or audit the current model and manuscript figures. Exclude files that are old, local-only, raw third-party, too large for GitHub, or manuscript-layout artifacts.
