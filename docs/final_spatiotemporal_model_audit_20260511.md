# Final spatiotemporal model audit

Overall score: 100/100.
Readiness: pass.

| Check | Pass | Score | Evidence |
|---|---:|---:|---|
| route outlet and carbon-fate fields | 1 | 12/12 | profit rows=172,745; missing=[] |
| dynamic source availability | 1 | 10/10 | years=[2030, 2035, 2040, 2045, 2050, 2055, 2060]; 2030=6911.6; 2060=960.6 MtCO2 yr-1 |
| dynamic destination capacity | 1 | 8/8 | rows=42; unique scaled capacities=42 |
| multi-year multi-scenario LP | 1 | 12/12 | years=31; scenarios=12; objectives=['climate_constrained_profit_max', 'durable_target_min_cost', 'profit_max']; target rows=310; policy managed series=[0.0, 0.0, 0.0, 1.1795693354105925, 6.26297986201996, 7.941775704381888, 9.530130845258267, 11.118485986134642, 12.706841127011021, 14.295196267887398, 15.883551408763775, 17.9090818234691, 19.934167094497226, 21.95925236552535, 26.35555578821874, 38.590414907581604, 43.30497499322275, 47.66720902528926, 52.386183106525635, 56.25958960615051, 60.18093048100094, 62.99359733532128, 65.96189134284376, 68.95089431228271, 72.00072441236372, 75.08530335836394, 77.07052792666575, 79.21109829655954, 81.42194207206016, 84.1621024540789, 86.20439305409383] |
| route-specific spatial resource constraints | 1 | 16/16 | mineral_construction_market_capacity: rows=25296, positive=528; mineral_feedstock_availability: rows=25296, positive=528; regional_green_h2_supply: rows=25296, positive=1802; regional_low_carbon_power: rows=25296, positive=6896; regional_water: rows=25296, positive=2376; saf_certified_offtake_capacity: rows=25296, positive=92; saf_refinery_integration_capacity: rows=25296, positive=92; storage_basin_annual_injection: rows=25296, positive=4560; storage_pressure_risk_budget: rows=25296, positive=4560; storage_well_drilling_capacity: rows=25296, positive=4560; transport_corridor_capacity: rows=99784, positive=8710 |
| reviewer gates | 1 | 12/12 | model credibility gate and strict reviewer traceability gate checked |
| interactive map regenerated | 1 | 10/10 | model cities=167; boundaries=370; expanded overlay=344; DAC fallback=56; map managed=86.204; LP managed=86.20439305409383; positive_2060=9; allocated_cities_2060=9; stale unallocated timelines=0; stale boundary margins=0; data unnamed=False; html unnamed=False |
| evidence-grade and outlet ledger | 1 | 10/10 | outlet types=['durable_sink', 'recycled_carbon_product', 'transition_revenue_overlay']; grades=['B', 'C', 'D'] |
| stress and EOR sensitivity rerun | 1 | 10/10 | stress scenarios=['accelerated_clean_energy_low_h2', 'commodity_only_no_support', 'compound_stress_no_support', 'earthquake_pipeline_disruption', 'pandemic_demand_slump', 'policy_exit_green_premium', 'policy_supported_effort', 'slow_clean_energy_high_h2', 'strict_storage_pressure_slow_wells', 'strong_product_markets_hub_scale', 'war_energy_security_shock', 'weak_product_markets']; EOR oil prices=[55.0, 75.0, 95.0, 120.0] |
| overall final spatiotemporal model gate | 1 | 100/100 | pass |
