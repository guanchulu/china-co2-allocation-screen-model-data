# Annual Optimistic Proxy Audit

Score: 100/100

Finalized from annual per-year detail files. Annual detail files are full-stream profiled; large combined detail files are verified by existence, size, and manifest hash rather than loaded into memory.

| Check | Status | Detail |
|---|---:|---|
| annual_year_count | pass | years=2030-2060; count=31 |
| required_detail_fields | pass | missing=[] |
| all_climate_and_net_positive_exist | pass | all=6200; net_positive=3100 |
| source_pool_changes_annually | pass | unique=31 |
| destination_capacity_changes_annually | pass | unique=31 |
| lp_material_nonnegative | pass | lp_rows=1054 |
| eor_not_in_durable | pass | durable positive rows checked |
| profit_max_chain_present | pass | profit_max_none_rows=372/372 |
| climate_constrained_chain_present | pass | climate_positive_rows=372/372 |
| durable_target_rows_present | pass | positive_targets=155; none_targets=155; frontier_targets=310 |
| constraint_reports_present | pass | constraint_rows=1168850 |
| continuous_values_not_integerized | pass | checked first 5000 detail rows |
| final_spatiotemporal_model_audit | pass | score=100/100 |
| annual_detail_full_stream_integrity | pass | profiles=62/62; all_rows=5,355,095; net_rows=4,600,818; max_integer_like_share=0.221; eor_durable_violations=0 |
| annual_detail_and_combined_files | pass | all=31/31; net=31/31; combined=1 |