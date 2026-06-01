"""Build 2030-2060 optimistic proxy inputs for uncertain model layers.

This layer is deliberately optimistic for parameters without firm public data:
SAF premiums, route CAPEX/OPEX, marginal electricity, H2 buildout, reservoir
pressure constraints, product premiums, financing and reliability.

The files are not observational data. They are upper-bound screening inputs and
must be reported with assumptions and limitations.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PROCESSED = DATA / "processed" / "optimistic_proxy"
DOC = ROOT / "docs" / "release_20260530" / "model_generated_docs" / "optimistic_proxy_assumptions_2030_2060_20260512.md"
YEARS = [2030, 2040, 2050, 2060]


PRODUCTS = {
    "none": {
        "grade": "none",
        "market_type": "none",
        "prices": {2030: (0, 0, 0), 2040: (0, 0, 0), 2050: (0, 0, 0), 2060: (0, 0, 0)},
        "volumes": {2030: 0, 2040: 0, 2050: 0, 2060: 0},
        "driver": "none",
        "evidence": "A",
    },
    "carbonate_product": {
        "grade": "aggregate",
        "market_type": "domestic",
        "prices": {2030: (0.018, 0.035, 0.075), 2040: (0.022, 0.045, 0.090), 2050: (0.025, 0.055, 0.110), 2060: (0.030, 0.065, 0.130)},
        "volumes": {2030: 900_000_000, 2040: 1_300_000_000, 2050: 1_700_000_000, 2060: 2_000_000_000},
        "driver": "construction_materials_plus_durable_carbon_premium_proxy",
        "evidence": "C",
    },
    "carbon_monoxide": {
        "grade": "chemical_grade",
        "market_type": "domestic",
        "prices": {2030: (0.24, 0.42, 0.80), 2040: (0.24, 0.46, 0.86), 2050: (0.22, 0.48, 0.90), 2060: (0.22, 0.50, 0.95)},
        "volumes": {2030: 30_000_000, 2040: 50_000_000, 2050: 75_000_000, 2060: 95_000_000},
        "driver": "low_carbon_syngas_intermediate_proxy",
        "evidence": "C/D",
    },
    "methanol": {
        "grade": "chemical_grade",
        "market_type": "domestic",
        "prices": {2030: (0.40, 0.72, 1.10), 2040: (0.42, 0.78, 1.18), 2050: (0.42, 0.82, 1.25), 2060: (0.42, 0.85, 1.30)},
        "volumes": {2030: 140_000_000, 2040: 180_000_000, 2050: 230_000_000, 2060: 280_000_000},
        "driver": "low_carbon_methanol_premium_proxy",
        "evidence": "B/C",
    },
    "formic_acid_equivalent": {
        "grade": "industrial_grade",
        "market_type": "domestic",
        "prices": {2030: (0.65, 1.05, 1.80), 2040: (0.68, 1.12, 1.95), 2050: (0.70, 1.18, 2.05), 2060: (0.72, 1.22, 2.10)},
        "volumes": {2030: 12_000_000, 2040: 22_000_000, 2050: 34_000_000, 2060: 45_000_000},
        "driver": "specialty_chemical_optimistic_proxy",
        "evidence": "D",
    },
    "ethylene": {
        "grade": "polymer_grade",
        "market_type": "domestic",
        "prices": {2030: (0.95, 1.45, 2.10), 2040: (0.95, 1.50, 2.20), 2050: (0.92, 1.55, 2.30), 2060: (0.90, 1.60, 2.40)},
        "volumes": {2030: 55_000_000, 2040: 70_000_000, 2050: 85_000_000, 2060: 100_000_000},
        "driver": "low_carbon_olefin_premium_proxy",
        "evidence": "C/D",
    },
    "methane": {
        "grade": "grid_grade",
        "market_type": "domestic",
        "prices": {2030: (0.22, 0.42, 0.90), 2040: (0.20, 0.45, 0.95), 2050: (0.18, 0.48, 1.00), 2060: (0.18, 0.50, 1.05)},
        "volumes": {2030: 350_000_000, 2040: 600_000_000, 2050: 900_000_000, 2060: 1_100_000_000},
        "driver": "e_methane_grid_balancing_premium_proxy",
        "evidence": "C",
    },
    "sustainable_aviation_fuel": {
        "grade": "astm_blending_component",
        "market_type": "domestic",
        "prices": {2030: (0.78, 1.05, 1.35), 2040: (0.72, 1.00, 1.28), 2050: (0.68, 0.96, 1.22), 2060: (0.65, 0.94, 1.18)},
        "volumes": {2030: 35_000_000, 2040: 90_000_000, 2050: 180_000_000, 2060: 260_000_000},
        "driver": "fossil_jet_benchmark_only_saf_premium_in_policy",
        "evidence": "B_for_fossil_jet_C_for_SAF_premium",
    },
}


CAPACITY_BY_YEAR = {
    2030: {
        "CN_BOHAI_STORAGE": 100.0,
        "CN_ORDOS_STORAGE": 25.0,
        "CN_NW_RENEW_H2": 8.0,
        "CN_EAST_CHEM": 3.0,
        "CN_SOUTH_FUELS": 4.0,
        "CN_CONCRETE_MARKET": 45.0,
    },
    2040: {
        "CN_BOHAI_STORAGE": 160.0,
        "CN_ORDOS_STORAGE": 60.0,
        "CN_NW_RENEW_H2": 25.0,
        "CN_EAST_CHEM": 10.0,
        "CN_SOUTH_FUELS": 14.0,
        "CN_CONCRETE_MARKET": 70.0,
    },
    2050: {
        "CN_BOHAI_STORAGE": 220.0,
        "CN_ORDOS_STORAGE": 100.0,
        "CN_NW_RENEW_H2": 50.0,
        "CN_EAST_CHEM": 18.0,
        "CN_SOUTH_FUELS": 25.0,
        "CN_CONCRETE_MARKET": 100.0,
    },
    2060: {
        "CN_BOHAI_STORAGE": 260.0,
        "CN_ORDOS_STORAGE": 140.0,
        "CN_NW_RENEW_H2": 75.0,
        "CN_EAST_CHEM": 25.0,
        "CN_SOUTH_FUELS": 35.0,
        "CN_CONCRETE_MARKET": 130.0,
    },
}


ELECTRICITY_SCALE = {
    2030: {"price": 0.78, "emissions": 0.55},
    2040: {"price": 0.64, "emissions": 0.35},
    2050: {"price": 0.54, "emissions": 0.20},
    2060: {"price": 0.48, "emissions": 0.12},
}


H2_BY_YEAR = {
    2030: {"low": 1.00, "market": 2.10, "emissions_low": 0.35, "emissions_market": 2.2},
    2040: {"low": 0.72, "market": 1.50, "emissions_low": 0.20, "emissions_market": 1.3},
    2050: {"low": 0.55, "market": 1.05, "emissions_low": 0.10, "emissions_market": 0.7},
    2060: {"low": 0.45, "market": 0.82, "emissions_low": 0.05, "emissions_market": 0.4},
}


def write_csv(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def build_product_prices() -> Path:
    rows = []
    observations = []
    for product, spec in PRODUCTS.items():
        for year in YEARS:
            low, base, high = spec["prices"][year]
            row = {
                    "year": year,
                    "region": "all",
                    "product": product,
                    "grade": spec["grade"],
                    "market_type": spec["market_type"],
                    "price_low_usd_per_kg": low,
                    "price_base_usd_per_kg": base,
                    "price_high_usd_per_kg": high,
                    "price_distribution": "triangular",
                    "price_driver": spec["driver"],
                    "volume_limit_t_per_year": spec["volumes"][year],
                    "source": "optimistic_proxy_upper_bound",
                    "notes": "Optimistic proxy for 2030-2060 screening; not an observed domestic spot-price dataset.",
                    "price_evidence_grade": spec["evidence"],
                    "capacity_evidence_grade": "C/D",
                    "source_url": "data/processed/real_data_supplements/; literature and market proxy assumptions",
                    "replacement_status": "optimistic_proxy_assumption",
                }
            rows.append(row)
            for price_case, value in [("low", low), ("base", base), ("high", high)]:
                if product != "none":
                    observations.append(
                        {
                            "product": product,
                            "region": "all",
                            "observation_date": f"{year}-01-01",
                            "year": year,
                            "price_case": price_case,
                            "converted_usd_per_kg": value,
                            "source": "optimistic_proxy_upper_bound",
                            "source_url": row["source_url"],
                            "evidence_grade": spec["evidence"],
                            "notes": row["notes"],
                        }
                    )
    path = DATA / "product_prices_optimistic_proxy.csv"
    write_csv(path, pd.DataFrame(rows))
    write_csv(PROCESSED / "optimistic_product_price_observations_2030_2060.csv", pd.DataFrame(observations))
    return path


def build_policy_rules() -> Path:
    rows = [
        {
            "policy_id": "optimistic_default_no_credit",
            "jurisdiction": "China",
            "target_market": "china",
            "product": "all",
            "pathway": "all",
            "start_year": 2025,
            "end_year": 2060,
            "credit_usd_per_tco2_avoided": 0,
            "durable_credit_usd_per_tco2": 0,
            "carbon_tax_usd_per_tco2": 0,
            "saf_premium_usd_per_kg": 0,
            "clean_fuel_credit_usd_per_kg": 0,
            "eligibility_fraction": 0,
            "stacking_allowed": False,
            "certificate_transfer_allowed": False,
            "notes": "Default row keeps unmapped routes ineligible.",
        }
    ]
    bands = [
        (2025, 2035, 25, 45, 35, 2.4, 0.20, 0.60),
        (2036, 2045, 45, 75, 55, 2.0, 0.28, 0.72),
        (2046, 2060, 65, 105, 75, 1.7, 0.35, 0.82),
    ]
    utilization = {
        "co2_to_methanol": ("methanol", 0.50),
        "rwgs_to_co": ("carbon_monoxide", 0.48),
        "co2_to_methane": ("methane", 0.40),
        "electrolysis_to_co": ("carbon_monoxide", 0.45),
        "electrolysis_to_formate": ("formic_acid_equivalent", 0.42),
        "electrolysis_to_ethylene": ("ethylene", 0.34),
        "photocatalytic_to_co": ("carbon_monoxide", 0.30),
        "photoelectrochemical_to_formate": ("formic_acid_equivalent", 0.30),
    }
    for start, end, avoided, durable, mineral_durable, saf_premium, clean_fuel, elig_base in bands:
        rows.extend(
            [
                {
                    "policy_id": f"optimistic_china_storage_{start}_{end}",
                    "jurisdiction": "China",
                    "target_market": "china",
                    "product": "none",
                    "pathway": "geological_storage",
                    "start_year": start,
                    "end_year": end,
                    "credit_usd_per_tco2_avoided": avoided,
                    "durable_credit_usd_per_tco2": durable,
                    "carbon_tax_usd_per_tco2": 0,
                    "saf_premium_usd_per_kg": 0,
                    "clean_fuel_credit_usd_per_kg": 0,
                    "eligibility_fraction": elig_base,
                    "stacking_allowed": False,
                    "certificate_transfer_allowed": True,
                    "notes": "Optimistic China durable-storage support proxy; not current law.",
                },
                {
                    "policy_id": f"optimistic_china_mineralization_{start}_{end}",
                    "jurisdiction": "China",
                    "target_market": "china",
                    "product": "carbonate_product",
                    "pathway": "mineralization",
                    "start_year": start,
                    "end_year": end,
                    "credit_usd_per_tco2_avoided": avoided * 0.65,
                    "durable_credit_usd_per_tco2": mineral_durable,
                    "carbon_tax_usd_per_tco2": 0,
                    "saf_premium_usd_per_kg": 0,
                    "clean_fuel_credit_usd_per_kg": 0,
                    "eligibility_fraction": min(0.85, elig_base + 0.05),
                    "stacking_allowed": False,
                    "certificate_transfer_allowed": True,
                    "notes": "Optimistic mineralization durable-credit proxy with MRV eligibility.",
                },
            ]
        )
        for pathway, (product, route_elig) in utilization.items():
            rows.append(
                {
                    "policy_id": f"optimistic_china_utilization_{pathway}_{start}_{end}",
                    "jurisdiction": "China",
                    "target_market": "china",
                    "product": product,
                    "pathway": pathway,
                    "start_year": start,
                    "end_year": end,
                    "credit_usd_per_tco2_avoided": avoided,
                    "durable_credit_usd_per_tco2": 0,
                    "carbon_tax_usd_per_tco2": 0,
                    "saf_premium_usd_per_kg": 0,
                    "clean_fuel_credit_usd_per_kg": 0,
                    "eligibility_fraction": min(0.80, route_elig + (elig_base - 0.60) * 0.6),
                    "stacking_allowed": False,
                    "certificate_transfer_allowed": True,
                    "notes": "Optimistic China low-carbon product eligibility proxy.",
                }
            )
        for pathway in ["co2_h2_ft_saf", "co2_methanol_to_jet_saf"]:
            rows.append(
                {
                    "policy_id": f"optimistic_china_saf_{pathway}_{start}_{end}",
                    "jurisdiction": "China",
                    "target_market": "china",
                    "product": "sustainable_aviation_fuel",
                    "pathway": pathway,
                    "start_year": start,
                    "end_year": end,
                    "credit_usd_per_tco2_avoided": avoided * 0.35,
                    "durable_credit_usd_per_tco2": 0,
                    "carbon_tax_usd_per_tco2": 0,
                    "saf_premium_usd_per_kg": saf_premium,
                    "clean_fuel_credit_usd_per_kg": clean_fuel,
                    "eligibility_fraction": min(0.90, elig_base + 0.08),
                    "stacking_allowed": False,
                    "certificate_transfer_allowed": True,
                    "notes": "Optimistic SAF mandate/premium proxy; not observed China offtake.",
                }
            )
    path = DATA / "policy_eligibility_rules_optimistic_proxy.csv"
    policy = pd.DataFrame(rows)
    write_csv(path, policy)
    matrix_rows = []
    saf_rows = []
    for year in YEARS:
        for row in rows:
            if not (row["start_year"] <= year <= row["end_year"]):
                continue
            if row["target_market"] != "china":
                continue
            matrix_rows.append(
                {
                    "scenario": "optimistic_proxy",
                    "year": year,
                    "target_market": "china",
                    "product": row["product"],
                    "pathway": row["pathway"],
                    "eligibility_fraction": row["eligibility_fraction"],
                    "credit_usd_per_tco2_avoided": row["credit_usd_per_tco2_avoided"],
                    "durable_credit_usd_per_tco2": row["durable_credit_usd_per_tco2"],
                    "saf_premium_usd_per_kg": row["saf_premium_usd_per_kg"],
                    "clean_fuel_credit_usd_per_kg": row["clean_fuel_credit_usd_per_kg"],
                    "policy_id": row["policy_id"],
                    "evidence_grade": "C/D",
                    "source_url": "optimistic_proxy_assumption",
                    "limitation": row["notes"],
                }
            )
            if row["product"] == "sustainable_aviation_fuel":
                fossil_jet = PRODUCTS["sustainable_aviation_fuel"]["prices"][year][1]
                saf_rows.append(
                    {
                        "market": "china",
                        "pathway": row["pathway"],
                        "year": year,
                        "price_case": "optimistic_proxy",
                        "fossil_jet_benchmark_usd_per_kg": fossil_jet,
                        "saf_premium_usd_per_kg": row["saf_premium_usd_per_kg"],
                        "clean_fuel_credit_usd_per_kg": row["clean_fuel_credit_usd_per_kg"],
                        "effective_policy_premium_usd_per_kg": (
                            row["saf_premium_usd_per_kg"] + row["clean_fuel_credit_usd_per_kg"]
                        )
                        * row["eligibility_fraction"],
                        "eligibility_fraction": row["eligibility_fraction"],
                        "source_url": "optimistic_proxy_assumption",
                        "evidence_grade": "C/D",
                        "limitation": row["notes"],
                    }
                )
    write_csv(PROCESSED / "optimistic_policy_eligibility_matrix_2030_2060.csv", pd.DataFrame(matrix_rows))
    write_csv(PROCESSED / "optimistic_saf_premium_proxy_cases_2030_2060.csv", pd.DataFrame(saf_rows))
    return path


def build_technology_scenarios() -> Path:
    base = pd.read_csv(DATA / "technology_scenarios.csv")
    if not (base["year"] == 2060).any():
        base = pd.concat(
            [
                base,
                pd.DataFrame(
                    [
                        {"year": 2060, "selector_type": "all", "selector": "all", "capex_multiplier": 0.78, "fixed_opex_multiplier": 0.86, "variable_opex_multiplier": 0.92},
                        {"year": 2060, "selector_type": "technology_family", "selector": "electrochemical", "capex_multiplier": 0.32, "fixed_opex_multiplier": 0.50, "variable_opex_multiplier": 0.72},
                        {"year": 2060, "selector_type": "technology_family", "selector": "photochemical", "capex_multiplier": 0.26, "fixed_opex_multiplier": 0.45, "variable_opex_multiplier": 0.70},
                        {"year": 2060, "selector_type": "technology_family", "selector": "thermochemical", "capex_multiplier": 0.62, "fixed_opex_multiplier": 0.75, "variable_opex_multiplier": 0.84},
                        {"year": 2060, "selector_type": "technology_family", "selector": "storage", "capex_multiplier": 0.74, "fixed_opex_multiplier": 0.82, "variable_opex_multiplier": 0.90},
                    ]
                ),
            ],
            ignore_index=True,
        )
    benchmark = pd.read_csv(PROCESSED.parent / "reviewer_enhanced" / "route_capex_opex_benchmark_reviewer_enhanced.csv")
    low = benchmark[benchmark["cost_case"] == "low"].copy()
    year_factor = {2030: 0.92, 2040: 0.78, 2050: 0.66, 2060: 0.58}
    rows = []
    benchmark_rows = []
    for _, row in low.iterrows():
        for year in YEARS:
            factor = year_factor[year]
            capex = float(row["capex_usd_per_tpa_co2"]) * factor
            fixed = float(row["fixed_opex_usd_per_tco2"]) * (0.90 + 0.10 * factor)
            variable = float(row["variable_opex_usd_per_tco2"]) * (0.92 + 0.08 * factor)
            rows.append(
                {
                    "year": year,
                    "selector_type": "pathway",
                    "selector": row["pathway"],
                    "capex_multiplier": round(float(row["capex_multiplier_vs_current"]) * factor, 6),
                    "fixed_opex_multiplier": round(float(row["fixed_opex_multiplier_vs_current"]) * (0.90 + 0.10 * factor), 6),
                    "variable_opex_multiplier": round(float(row["variable_opex_multiplier_vs_current"]) * (0.92 + 0.08 * factor), 6),
                }
            )
            benchmark_rows.append(
                {
                    "year": year,
                    "pathway": row["pathway"],
                    "technology_family": row["technology_family"],
                    "cost_case": "optimistic_proxy",
                    "capex_usd_per_tpa_co2": capex,
                    "fixed_opex_usd_per_tco2": fixed,
                    "variable_opex_usd_per_tco2": variable,
                    "current_model_capex_usd_per_tpa_co2": row["current_model_capex_usd_per_tpa_co2"],
                    "capex_multiplier_vs_current": capex / max(float(row["current_model_capex_usd_per_tpa_co2"]), 1e-9),
                    "fixed_opex_multiplier_vs_current": fixed / max(float(row["current_model_fixed_opex_usd_per_tco2"]), 1e-9),
                    "variable_opex_multiplier_vs_current": variable / max(float(row["current_model_variable_opex_usd_per_tco2"]), 1e-9),
                    "annualized_cost_usd_per_tco2": capex * 0.10185 / 0.9 + fixed + variable,
                    "evidence_grade": "optimistic_proxy_C/D",
                    "source_url": "data/processed/reviewer_enhanced/route_capex_opex_benchmark_reviewer_enhanced.csv",
                    "limitation": "Optimistic low-cost future learning case, not project EPC data.",
                }
            )
    out = pd.concat([base, pd.DataFrame(rows)], ignore_index=True, sort=False)
    path = DATA / "technology_scenarios_optimistic_proxy.csv"
    write_csv(path, out)
    write_csv(PROCESSED / "optimistic_route_capex_opex_benchmark_2030_2060.csv", pd.DataFrame(benchmark_rows))
    return path


def build_hourly_profiles_by_year() -> dict[int, Path]:
    reviewer = pd.read_csv(DATA / "hourly_energy_profiles_reviewer_enhanced.csv")
    paths: dict[int, Path] = {}
    combined = []
    for year in YEARS:
        df = reviewer.copy()
        df["year"] = year
        df["price_usd_per_mwh"] = (pd.to_numeric(df["price_usd_per_mwh"], errors="coerce") * ELECTRICITY_SCALE[year]["price"]).clip(lower=0)
        df["emissions_kgco2e_per_mwh"] = (pd.to_numeric(df["emissions_kgco2e_per_mwh"], errors="coerce") * ELECTRICITY_SCALE[year]["emissions"]).clip(lower=2)
        df["profile_type"] = "optimistic_marginal_electricity_proxy"
        df["evidence_grade"] = "C/D"
        df["limitation"] = f"Optimistic {year} marginal-electricity proxy; not measured dispatch."
        path = DATA / f"hourly_energy_profiles_optimistic_proxy_{year}.csv"
        write_csv(path, df)
        paths[year] = path
        combined.append(df)
    write_csv(PROCESSED / "optimistic_marginal_electricity_profiles_2030_2060.csv", pd.concat(combined, ignore_index=True))
    return paths


def build_destinations_by_year(hourly_paths: dict[int, Path]) -> dict[int, Path]:
    reviewer = pd.read_csv(DATA / "spatial_destinations_reviewer_enhanced.csv")
    numeric_cols = [
        "capacity_mtco2_per_year",
        "electricity_price_usd_per_mwh",
        "grid_emissions_kgco2e_per_mwh",
        "h2_price_usd_per_kg",
        "h2_emissions_kgco2e_per_kg",
        "electrolyzer_capex_usd_per_kw",
        "electrolyzer_kwh_per_kg_h2",
        "permit_risk_cost_usd_per_tco2",
        "trl_risk_premium_fraction",
    ]
    for col in numeric_cols:
        if col in reviewer.columns:
            reviewer[col] = pd.to_numeric(reviewer[col], errors="coerce").astype(float)
    paths: dict[int, Path] = {}
    for year in YEARS:
        df = reviewer.copy()
        hourly = pd.read_csv(hourly_paths[year])
        means = hourly.groupby("profile_id")[["price_usd_per_mwh", "emissions_kgco2e_per_mwh"]].mean()
        for idx, row in df.iterrows():
            destination = row["destination_id"]
            if destination in CAPACITY_BY_YEAR[year]:
                df.at[idx, "capacity_mtco2_per_year"] = CAPACITY_BY_YEAR[year][destination]
            profile_id = row["hourly_profile_id"]
            if profile_id in means.index:
                df.at[idx, "electricity_price_usd_per_mwh"] = round(float(means.loc[profile_id, "price_usd_per_mwh"]), 4)
                df.at[idx, "grid_emissions_kgco2e_per_mwh"] = round(float(means.loc[profile_id, "emissions_kgco2e_per_mwh"]), 4)
            if destination == "CN_NW_RENEW_H2":
                df.at[idx, "h2_price_usd_per_kg"] = H2_BY_YEAR[year]["low"]
                df.at[idx, "h2_emissions_kgco2e_per_kg"] = H2_BY_YEAR[year]["emissions_low"]
                df.at[idx, "h2_supply_mode"] = "electrolysis"
                df.at[idx, "electrolyzer_capex_usd_per_kw"] = max(220, 520 * {2030: 0.85, 2040: 0.62, 2050: 0.45, 2060: 0.36}[year])
                df.at[idx, "electrolyzer_kwh_per_kg_h2"] = {2030: 47, 2040: 44, 2050: 41, 2060: 39}[year]
            elif destination in {"CN_EAST_CHEM", "CN_SOUTH_FUELS"}:
                df.at[idx, "h2_price_usd_per_kg"] = H2_BY_YEAR[year]["market"]
                df.at[idx, "h2_emissions_kgco2e_per_kg"] = H2_BY_YEAR[year]["emissions_market"]
            df.at[idx, "permit_risk_cost_usd_per_tco2"] = max(0.5, float(row.get("permit_risk_cost_usd_per_tco2", 0)) * {2030: 0.75, 2040: 0.55, 2050: 0.38, 2060: 0.28}[year])
            df.at[idx, "trl_risk_premium_fraction"] = max(0.0, float(row.get("trl_risk_premium_fraction", 0)) * {2030: 0.70, 2040: 0.48, 2050: 0.30, 2060: 0.20}[year])
        path = DATA / f"spatial_destinations_optimistic_proxy_{year}.csv"
        write_csv(path, df)
        paths[year] = path
    return paths


def build_finance_reliability() -> tuple[Path, Path]:
    finance = pd.read_csv(DATA / "finance_assumptions_reviewer_enhanced.csv")
    reliability = pd.read_csv(DATA / "technology_reliability_reviewer_enhanced.csv")
    for col in ["wacc_low", "wacc_base", "wacc_high", "merchant_risk_premium", "policy_risk_premium"]:
        if col in finance.columns:
            finance[col] = pd.to_numeric(finance[col], errors="coerce").mul(0.78).clip(lower=0.025)
    for col in ["capex_contingency_fraction", "owner_cost_fraction"]:
        if col in finance.columns:
            finance[col] = pd.to_numeric(finance[col], errors="coerce").mul(0.70)
    finance["notes"] = finance["notes"].astype(str) + " Optimistic proxy financing case."

    reliability["availability_fraction"] = pd.to_numeric(reliability["availability_fraction"], errors="coerce").add(0.06).clip(upper=0.95)
    reliability["replacement_cost_fraction"] = pd.to_numeric(reliability["replacement_cost_fraction"], errors="coerce").mul(0.70)
    reliability["performance_degradation_per_year"] = pd.to_numeric(reliability["performance_degradation_per_year"], errors="coerce").mul(0.70)
    reliability["contingency_fraction"] = pd.to_numeric(reliability["contingency_fraction"], errors="coerce").mul(0.68)
    reliability["trl"] = pd.to_numeric(reliability["trl"], errors="coerce").add(0.8).clip(upper=9.0)
    reliability["notes"] = reliability["notes"].astype(str) + " Optimistic proxy reliability case."

    finance_path = DATA / "finance_assumptions_optimistic_proxy.csv"
    reliability_path = DATA / "technology_reliability_optimistic_proxy.csv"
    write_csv(finance_path, finance)
    write_csv(reliability_path, reliability)
    return finance_path, reliability_path


def write_manifest(paths: list[tuple[Path, str]]) -> None:
    rows = []
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    for path, model_use in paths:
        df = pd.read_csv(path)
        rows.append({"path": str(path.relative_to(ROOT)), "rows": len(df), "model_use": model_use, "generated_at": now})
    write_csv(PROCESSED / "optimistic_proxy_input_manifest.csv", pd.DataFrame(rows))


def write_doc(paths: list[tuple[Path, str]]) -> None:
    lines = [
        "# Optimistic proxy assumptions for 2030-2060",
        "",
        f"Generated: {datetime.now(timezone.utc).replace(microsecond=0).isoformat()}",
        "",
        "## Claim boundary",
        "",
        "This layer intentionally uses optimistic assumptions where firm public data are missing. It is an upper-bound scenario, not a real-data replacement.",
        "",
        "## Files",
        "",
    ]
    for path, model_use in paths:
        lines.append(f"- `{path.relative_to(ROOT)}`: {model_use}")
    lines.extend(
        [
            "",
            "## Optimistic assumptions",
            "",
            "- SAF premium: assumed China mandate/offtake premium declines from 2030 to 2060 while eligibility rises; not observed contract data.",
            "- Route CAPEX/OPEX: uses low benchmark cases plus future learning; not project EPC or vendor quotes.",
            "- Marginal electricity: lower price and lower emissions by year; not a dispatch or unit-commitment model.",
            "- H2 buildout: assumes fast green-H2 scale-up and lower H2 cost; not guaranteed project delivery.",
            "- Reservoir pressure: assumes pressure-management, wellfield buildout and monitoring improve storage injectivity; not numerical simulation.",
            "- Product markets: assumes low-carbon premiums and larger market saturation limits; specialty chemicals remain C/D evidence.",
            "",
        ]
    )
    DOC.parent.mkdir(parents=True, exist_ok=True)
    DOC.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    product = build_product_prices()
    policy = build_policy_rules()
    technology = build_technology_scenarios()
    hourly = build_hourly_profiles_by_year()
    destinations = build_destinations_by_year(hourly)
    finance, reliability = build_finance_reliability()
    paths: list[tuple[Path, str]] = [
        (product, "Optimistic product price and market capacity proxy."),
        (policy, "Optimistic China policy eligibility and SAF premium proxy."),
        (technology, "Optimistic route CAPEX/OPEX and learning proxy."),
        (finance, "Optimistic finance assumptions."),
        (reliability, "Optimistic reliability assumptions."),
    ]
    for year in YEARS:
        paths.append((hourly[year], f"Optimistic marginal-electricity profile for {year}."))
        paths.append((destinations[year], f"Optimistic destinations/H2/storage constraints for {year}."))
    write_manifest(paths)
    write_doc(paths)
    print("Optimistic proxy model input layer built.")
    print(f"Manifest: {PROCESSED / 'optimistic_proxy_input_manifest.csv'}")
    print(f"Assumptions: {DOC}")


if __name__ == "__main__":
    main()
