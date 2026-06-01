"""Build reviewer-enhanced model inputs for high-risk assumptions.

This script does not overwrite the baseline model inputs. It creates a
separate input layer for conservative reviewer-facing runs:

* China ETS/CCER eligibility matrix
* SAF premium proxy cases
* route-specific CAPEX/OPEX benchmark multipliers
* marginal-electricity proxy hourly profiles
* regional green-H2 buildout constraints
* reservoir pressure/injectivity proxy constraints

All weak assumptions are explicitly tagged with evidence grade and limitation.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PROCESSED = DATA / "processed" / "reviewer_enhanced"
DOC = ROOT / "docs" / "release_20260530" / "model_generated_docs" / "reviewer_enhanced_model_assumptions_20260512.md"
OUTPUT = ROOT / "output" / "reviewer_enhanced"

CARBON_PRICING = DATA / "processed" / "real_data_supplements" / "worldbank_carbon_pricing_prices_long.csv"
EIA_MARKETS = DATA / "processed" / "real_data_supplements" / "eia_energy_price_series.csv"
STORAGE_SCREEN = DATA / "processed" / "storage" / "storage_injectivity_screening.csv"


@dataclass(frozen=True)
class RouteCost:
    pathway: str
    technology_family: str
    current_capex: float
    current_fixed_opex: float
    current_variable_opex: float
    low_capex: float
    base_capex: float
    high_capex: float
    low_fixed_opex: float
    base_fixed_opex: float
    high_fixed_opex: float
    low_variable_opex: float
    base_variable_opex: float
    high_variable_opex: float
    evidence_grade: str
    source_url: str
    limitation: str


ROUTE_COSTS = [
    RouteCost("geological_storage", "storage", 320, 6, 14, 250, 420, 680, 5, 8, 14, 10, 16, 26, "B/C", "https://www.netl.doe.gov/carbon-management/carbon-storage/worldwide-ccs-database", "Storage cost is benchmarked, not China project bid data."),
    RouteCost("mineralization", "mineralization", 520, 12, 24, 350, 650, 1100, 10, 15, 28, 20, 32, 55, "C", "https://doi.org/10.1038/s41597-025-04875-3", "Mineral uptake kinetics and grinding energy remain site-specific."),
    RouteCost("co2_to_methanol", "thermochemical", 850, 18, 22, 650, 950, 1600, 16, 22, 40, 22, 35, 70, "B/C", "https://www.nrel.gov/docs/fy24osti/87803.pdf", "CO2 methanol values are literature-range proxies, not China plant EPC quotes."),
    RouteCost("rwgs_to_co", "thermochemical", 620, 15, 18, 520, 760, 1250, 14, 20, 36, 18, 28, 55, "C", "https://www.netl.doe.gov/ea/CCRS", "RWGS cost depends strongly on heat integration and recycle design."),
    RouteCost("co2_to_methane", "thermochemical", 700, 16, 18, 580, 900, 1500, 14, 22, 38, 18, 30, 60, "C", "https://www.iea.org/reports/global-hydrogen-review-2025", "Methanation cost is proxy-calibrated; China e-methane offtake is uncertain."),
    RouteCost("co2_h2_ft_saf", "thermochemical", 1900, 55, 85, 1700, 2800, 4800, 55, 85, 150, 85, 140, 260, "C", "https://www.energy.gov/articles/us-department-energy-releases-new-report-pathways-commercial-liftoff-sustainable-aviation", "CO2-derived FT-SAF is reduced-order; not an Aspen/IDAES plant model."),
    RouteCost("co2_methanol_to_jet_saf", "thermochemical", 2300, 70, 105, 2100, 3400, 5600, 70, 100, 180, 105, 160, 300, "C", "https://atb.nrel.gov/transportation/2024/Aviation_Fuels", "MTJ SAF cost is proxy-calibrated; product slate and separations remain simplified."),
    RouteCost("electrolysis_to_co", "electrochemical", 1450, 35, 28, 1100, 2200, 3900, 30, 55, 100, 28, 55, 110, "C", "https://doi.org/10.1038/s41560-024-01561-x", "Stack lifetime and balance-of-plant scale-up are weak labels."),
    RouteCost("electrolysis_to_formate", "electrochemical", 1700, 40, 34, 1300, 2600, 4600, 35, 65, 115, 34, 65, 125, "C", "https://doi.org/10.1038/s41560-024-01561-x", "Formate separation and product purity are major unresolved cost drivers."),
    RouteCost("electrolysis_to_ethylene", "electrochemical", 2600, 62, 45, 2000, 4200, 7800, 55, 110, 220, 45, 95, 190, "D/C", "https://doi.org/10.1038/s41560-024-01561-x", "Ethylene electrolysis is lab-to-pilot extrapolation and must be shown as high-risk."),
    RouteCost("photocatalytic_to_co", "photochemical", 2500, 100, 18, 1800, 4200, 9000, 80, 170, 360, 18, 45, 100, "D", "https://doi.org/10.1038/s41560-024-01561-x", "Photochemical module cost is a speculative scale-up screen."),
    RouteCost("photoelectrochemical_to_formate", "photochemical", 3000, 150, 26, 2200, 5200, 11000, 120, 240, 480, 26, 60, 130, "D", "https://doi.org/10.1038/s41560-024-01561-x", "PEC formate remains a proxy technology case, not bankable cost evidence."),
]


PROFILE_SETTINGS = {
    "BOHAI_MARGINAL": {"base_price": 58.0, "base_emissions": 620.0, "volatility": 0.24},
    "ORDOS_MARGINAL": {"base_price": 38.0, "base_emissions": 720.0, "volatility": 0.30},
    "NW_RENEW_MARGINAL": {"base_price": 26.0, "base_emissions": 180.0, "volatility": 0.45},
    "EAST_GRID_MARGINAL": {"base_price": 66.0, "base_emissions": 640.0, "volatility": 0.26},
    "SOUTH_GRID_MARGINAL": {"base_price": 72.0, "base_emissions": 560.0, "volatility": 0.24},
    "YANGTZE_GRID_MARGINAL": {"base_price": 57.0, "base_emissions": 650.0, "volatility": 0.25},
}


DESTINATION_PROFILE_MAP = {
    "CN_BOHAI_STORAGE": "BOHAI_MARGINAL",
    "CN_ORDOS_STORAGE": "ORDOS_MARGINAL",
    "CN_NW_RENEW_H2": "NW_RENEW_MARGINAL",
    "CN_EAST_CHEM": "EAST_GRID_MARGINAL",
    "CN_SOUTH_FUELS": "SOUTH_GRID_MARGINAL",
    "CN_CONCRETE_MARKET": "YANGTZE_GRID_MARGINAL",
}


H2_BUILDOUT = [
    {
        "destination_id": "CN_NW_RENEW_H2",
        "region": "Northwest Renewables",
        "year": 2030,
        "announced_low_carbon_h2_mt_per_year": 1.20,
        "model_available_fraction": 0.55,
        "evidence_grade": "C",
        "source_url": "https://www.iea.org/data-and-statistics/data-product/hydrogen-production-and-infrastructure-projects-database",
        "limitation": "Project-pipeline proxy; not all announced hydrogen reaches CO2 utilization routes.",
    },
    {
        "destination_id": "CN_EAST_CHEM",
        "region": "East China Chemicals",
        "year": 2030,
        "announced_low_carbon_h2_mt_per_year": 0.35,
        "model_available_fraction": 0.45,
        "evidence_grade": "C/D",
        "source_url": "https://www.iea.org/reports/global-hydrogen-review-2025",
        "limitation": "Regional allocation proxy; dedicated chemical-sector green H2 contracts are not open data.",
    },
    {
        "destination_id": "CN_SOUTH_FUELS",
        "region": "South China Fuels",
        "year": 2030,
        "announced_low_carbon_h2_mt_per_year": 0.45,
        "model_available_fraction": 0.45,
        "evidence_grade": "C/D",
        "source_url": "https://www.iea.org/reports/global-hydrogen-review-2025",
        "limitation": "Regional allocation proxy; e-fuel H2 offtake is not directly observed.",
    },
]


def read_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path, low_memory=False)


def write_csv(path: Path, rows: pd.DataFrame | list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    df.to_csv(path, index=False)


def capital_recovery_factor(rate: float, years: int) -> float:
    if rate == 0:
        return 1.0 / years
    return rate * (1.0 + rate) ** years / ((1.0 + rate) ** years - 1.0)


def latest_china_ets_price() -> float:
    carbon = read_csv(CARBON_PRICING)
    if carbon.empty:
        return 12.0
    mask = carbon["initiative"].astype(str).str.contains("China national ETS", case=False, na=False)
    subset = carbon.loc[mask].copy()
    if subset.empty:
        return 12.0
    latest_year = pd.to_numeric(subset["year"], errors="coerce").max()
    latest = subset.loc[pd.to_numeric(subset["year"], errors="coerce") == latest_year]
    value = pd.to_numeric(latest["price_usd_per_tco2e"], errors="coerce").dropna()
    if value.empty:
        return 12.0
    return float(value.median())


def recent_market_stat(commodity: str, value_col: str = "converted_value", years: tuple[int, int] = (2024, 2026)) -> dict[str, float]:
    eia = read_csv(EIA_MARKETS)
    if eia.empty:
        return {"p05": math.nan, "median": math.nan, "p95": math.nan, "mean": math.nan}
    eia["date"] = pd.to_datetime(eia["date"], errors="coerce")
    eia["year"] = eia["date"].dt.year
    mask = (eia["commodity"] == commodity) & eia["year"].between(years[0], years[1])
    values = pd.to_numeric(eia.loc[mask, value_col], errors="coerce").dropna()
    if values.empty:
        return {"p05": math.nan, "median": math.nan, "p95": math.nan, "mean": math.nan}
    return {
        "p05": float(values.quantile(0.05)),
        "median": float(values.median()),
        "p95": float(values.quantile(0.95)),
        "mean": float(values.mean()),
    }


def build_product_prices() -> tuple[Path, pd.DataFrame, pd.DataFrame]:
    base_path = DATA / "product_prices_evidence_upgraded.csv"
    if not base_path.exists():
        base_path = DATA / "product_prices.csv"
    prices = pd.read_csv(base_path)
    for col in ["source", "notes", "price_evidence_grade", "capacity_evidence_grade", "source_url", "replacement_status"]:
        if col not in prices.columns:
            prices[col] = ""

    jet = recent_market_stat("us_gulf_coast_jet_fuel")
    gas = recent_market_stat("henry_hub_natural_gas")
    jet_base = jet["median"] if math.isfinite(jet["median"]) else 0.95
    methane_base = (gas["median"] if math.isfinite(gas["median"]) else 4.0) * 0.0555

    saf_mask = prices["product"].astype(str).eq("sustainable_aviation_fuel")
    prices.loc[saf_mask, "price_low_usd_per_kg"] = round(max(0.45, jet_base * 0.80), 5)
    prices.loc[saf_mask, "price_base_usd_per_kg"] = round(jet_base, 5)
    prices.loc[saf_mask, "price_high_usd_per_kg"] = round(jet_base * 1.35, 5)
    prices.loc[saf_mask, "price_driver"] = "fossil_jet_benchmark_policy_premium_separate"
    prices.loc[saf_mask, "source"] = "eia_jet_fuel_real_series_plus_separate_saf_policy_premium"
    prices.loc[saf_mask, "price_evidence_grade"] = "B_for_fossil_jet_C_for_SAF_premium"
    prices.loc[saf_mask, "source_url"] = "https://www.eia.gov/dnav/pet/hist_xls/EER_EPJK_PF4_RGC_DPGw.xls; https://www.iata.org/en/programs/sustainability/sustainable-aviation-fuels/"
    prices.loc[saf_mask, "replacement_status"] = "SAF_sale_price_demoted_to_fossil_jet_benchmark_policy_premium_separate"
    prices.loc[saf_mask, "notes"] = (
        "Reviewer-enhanced run separates fossil jet benchmark from SAF premium. "
        "Do not count SAF premium both in product price and policy revenue."
    )

    methane_mask = prices["product"].astype(str).eq("methane")
    prices.loc[methane_mask, "price_low_usd_per_kg"] = round(max(0.05, methane_base * 0.55), 5)
    prices.loc[methane_mask, "price_base_usd_per_kg"] = round(max(0.08, methane_base), 5)
    prices.loc[methane_mask, "price_high_usd_per_kg"] = round(max(0.20, methane_base * 2.4), 5)
    prices.loc[methane_mask, "source"] = "eia_henry_hub_real_series_energy_equivalent_proxy"
    prices.loc[methane_mask, "price_evidence_grade"] = "B_for_fossil_gas_benchmark_C_for_e_methane_premium"
    prices.loc[methane_mask, "source_url"] = "https://www.eia.gov/dnav/ng/hist_xls/RNGWHHDd.xls"
    prices.loc[methane_mask, "replacement_status"] = "methane_price_real_energy_anchor_replaced"

    observation_rows = []
    for _, row in prices.iterrows():
        product = str(row.get("product", ""))
        if product in {"none", ""}:
            continue
        for case, col in [
            ("low", "price_low_usd_per_kg"),
            ("base", "price_base_usd_per_kg"),
            ("high", "price_high_usd_per_kg"),
        ]:
            observation_rows.append(
                {
                    "product": product,
                    "region": row.get("region", "all"),
                    "observation_date": "2026-05-12",
                    "price_case": case,
                    "converted_usd_per_kg": row.get(col, np.nan),
                    "source": row.get("source", ""),
                    "source_url": row.get("source_url", ""),
                    "evidence_grade": row.get("price_evidence_grade", "D"),
                    "notes": row.get("notes", ""),
                }
            )
    observations = pd.DataFrame(observation_rows)

    out_path = DATA / "product_prices_reviewer_enhanced.csv"
    obs_path = PROCESSED / "china_domestic_product_price_observations.csv"
    write_csv(out_path, prices)
    write_csv(obs_path, observations)
    return out_path, prices, observations


def build_policy_rules(china_ets_price: float) -> tuple[Path, pd.DataFrame, pd.DataFrame]:
    policy_rows = [
        {
            "policy_id": "china_current_default_no_public_ccer_methodology",
            "jurisdiction": "China",
            "target_market": "china",
            "product": "all",
            "pathway": "all",
            "start_year": 2025,
            "end_year": 2035,
            "credit_usd_per_tco2_avoided": 0.0,
            "durable_credit_usd_per_tco2": 0.0,
            "carbon_tax_usd_per_tco2": 0.0,
            "saf_premium_usd_per_kg": 0.0,
            "clean_fuel_credit_usd_per_kg": 0.0,
            "eligibility_fraction": 0.0,
            "stacking_allowed": False,
            "certificate_transfer_allowed": False,
            "notes": "Default conservative rule: no public CCER methodology is assumed for CO2 utilization/storage unless route-specific rule is listed.",
            "evidence_grade": "A_for_rule_C_for_mapping",
            "source_url": "https://www.mee.gov.cn/gzk/gz/202310/t20231020_1043695.shtml",
        },
        {
            "policy_id": "china_ets_covered_source_storage_allowance_proxy",
            "jurisdiction": "China",
            "target_market": "china",
            "product": "none",
            "pathway": "geological_storage",
            "start_year": 2025,
            "end_year": 2035,
            "credit_usd_per_tco2_avoided": round(china_ets_price, 4),
            "durable_credit_usd_per_tco2": 0.0,
            "carbon_tax_usd_per_tco2": 0.0,
            "saf_premium_usd_per_kg": 0.0,
            "clean_fuel_credit_usd_per_kg": 0.0,
            "eligibility_fraction": 0.45,
            "stacking_allowed": False,
            "certificate_transfer_allowed": False,
            "notes": "ETS allowance-value proxy for covered sources; not a CCER removal credit.",
            "evidence_grade": "B/C",
            "source_url": "https://carbonpricingdashboard.worldbank.org/; https://www.mee.gov.cn/xxgk2018/xxgk/xxgk06/202504/t20250415_1114934.html",
        },
        {
            "policy_id": "china_ets_mineralization_allowance_proxy",
            "jurisdiction": "China",
            "target_market": "china",
            "product": "carbonate_product",
            "pathway": "mineralization",
            "start_year": 2025,
            "end_year": 2035,
            "credit_usd_per_tco2_avoided": round(china_ets_price, 4),
            "durable_credit_usd_per_tco2": 0.0,
            "carbon_tax_usd_per_tco2": 0.0,
            "saf_premium_usd_per_kg": 0.0,
            "clean_fuel_credit_usd_per_kg": 0.0,
            "eligibility_fraction": 0.20,
            "stacking_allowed": False,
            "certificate_transfer_allowed": False,
            "notes": "Mineralization receives only a partial covered-source allowance proxy; no public China CCER mineral carbonation methodology is assumed.",
            "evidence_grade": "C",
            "source_url": "https://www.mee.gov.cn/gzk/gz/202310/t20231020_1043695.shtml",
        },
    ]

    utilization_pathways = [
        ("methanol", "co2_to_methanol", 0.15),
        ("carbon_monoxide", "rwgs_to_co", 0.12),
        ("methane", "co2_to_methane", 0.10),
        ("carbon_monoxide", "electrolysis_to_co", 0.10),
        ("formic_acid_equivalent", "electrolysis_to_formate", 0.08),
        ("ethylene", "electrolysis_to_ethylene", 0.05),
        ("carbon_monoxide", "photocatalytic_to_co", 0.03),
        ("formic_acid_equivalent", "photoelectrochemical_to_formate", 0.03),
    ]
    for product, pathway, eligibility in utilization_pathways:
        policy_rows.append(
            {
                "policy_id": f"china_ets_{pathway}_covered_source_proxy",
                "jurisdiction": "China",
                "target_market": "china",
                "product": product,
                "pathway": pathway,
                "start_year": 2025,
                "end_year": 2035,
                "credit_usd_per_tco2_avoided": round(china_ets_price, 4),
                "durable_credit_usd_per_tco2": 0.0,
                "carbon_tax_usd_per_tco2": 0.0,
                "saf_premium_usd_per_kg": 0.0,
                "clean_fuel_credit_usd_per_kg": 0.0,
                "eligibility_fraction": eligibility,
                "stacking_allowed": False,
                "certificate_transfer_allowed": False,
                "notes": "Low eligibility because China CCER route methodology is not public for this CO2 utilization route.",
                "evidence_grade": "C/D",
                "source_url": "https://www.mee.gov.cn/ywgz/ydqhbh/wsqtkz/202310/t20231025_1043940.shtml",
            }
        )

    for pathway in ["co2_h2_ft_saf", "co2_methanol_to_jet_saf"]:
        policy_rows.append(
            {
                "policy_id": f"china_saf_pilot_premium_proxy_{pathway}",
                "jurisdiction": "China",
                "target_market": "china",
                "product": "sustainable_aviation_fuel",
                "pathway": pathway,
                "start_year": 2025,
                "end_year": 2035,
                "credit_usd_per_tco2_avoided": 0.0,
                "durable_credit_usd_per_tco2": 0.0,
                "carbon_tax_usd_per_tco2": 0.0,
                "saf_premium_usd_per_kg": 1.50,
                "clean_fuel_credit_usd_per_kg": 0.0,
                "eligibility_fraction": 0.25,
                "stacking_allowed": False,
                "certificate_transfer_allowed": False,
                "notes": "SAF premium proxy separated from fossil jet benchmark; effective value is reduced by eligibility fraction.",
                "evidence_grade": "C",
                "source_url": "https://www.iata.org/en/programs/sustainability/sustainable-aviation-fuels/; https://www.spglobal.com/energy/en/pricing-benchmarks/assessments/agriculture/global-sustainable-aviation-fuel-price-explained",
            }
        )
        policy_rows.append(
            {
                "policy_id": f"eu_refueleu_saf_premium_proxy_{pathway}",
                "jurisdiction": "EU",
                "target_market": "eu_saf",
                "product": "sustainable_aviation_fuel",
                "pathway": pathway,
                "start_year": 2025,
                "end_year": 2050,
                "credit_usd_per_tco2_avoided": 0.0,
                "durable_credit_usd_per_tco2": 0.0,
                "carbon_tax_usd_per_tco2": 0.0,
                "saf_premium_usd_per_kg": 1.80,
                "clean_fuel_credit_usd_per_kg": 0.15,
                "eligibility_fraction": 0.75,
                "stacking_allowed": False,
                "certificate_transfer_allowed": True,
                "notes": "Export-market SAF premium sensitivity, not China domestic policy.",
                "evidence_grade": "C",
                "source_url": "https://www.iata.org/en/programs/sustainability/sustainable-aviation-fuels/",
            }
        )

    for product, pathway, durable_credit, eligibility in [
        ("none", "geological_storage", 100.0, 0.60),
        ("carbonate_product", "mineralization", 60.0, 0.45),
    ]:
        policy_rows.append(
            {
                "policy_id": f"global_voluntary_durable_{pathway}_sensitivity",
                "jurisdiction": "voluntary",
                "target_market": "global",
                "product": product,
                "pathway": pathway,
                "start_year": 2025,
                "end_year": 2050,
                "credit_usd_per_tco2_avoided": 0.0,
                "durable_credit_usd_per_tco2": durable_credit,
                "carbon_tax_usd_per_tco2": 0.0,
                "saf_premium_usd_per_kg": 0.0,
                "clean_fuel_credit_usd_per_kg": 0.0,
                "eligibility_fraction": eligibility,
                "stacking_allowed": False,
                "certificate_transfer_allowed": True,
                "notes": "Voluntary durable credit sensitivity. Keep separate from China policy main case.",
                "evidence_grade": "C",
                "source_url": "https://carbonpricingdashboard.worldbank.org/",
            }
        )

    policy = pd.DataFrame(policy_rows)
    out_path = DATA / "policy_eligibility_rules_reviewer_enhanced.csv"
    write_csv(out_path, policy)

    matrix_rows = []
    scenarios = [
        ("china_current", 2025, "china"),
        ("china_2030_screen", 2030, "china"),
        ("eu_saf_export", 2030, "eu_saf"),
        ("global_durable", 2030, "global"),
    ]
    for scenario, year, target in scenarios:
        for row in policy_rows:
            if not (row["start_year"] <= year <= row["end_year"]):
                continue
            if row["target_market"] != target:
                continue
            matrix_rows.append(
                {
                    "scenario": scenario,
                    "year": year,
                    "target_market": target,
                    "product": row["product"],
                    "pathway": row["pathway"],
                    "eligibility_fraction": row["eligibility_fraction"],
                    "credit_usd_per_tco2_avoided": row["credit_usd_per_tco2_avoided"],
                    "durable_credit_usd_per_tco2": row["durable_credit_usd_per_tco2"],
                    "saf_premium_usd_per_kg": row["saf_premium_usd_per_kg"],
                    "policy_id": row["policy_id"],
                    "evidence_grade": row["evidence_grade"],
                    "source_url": row["source_url"],
                    "limitation": row["notes"],
                }
            )
    matrix = pd.DataFrame(matrix_rows)
    write_csv(PROCESSED / "policy_eligibility_matrix_reviewer_enhanced.csv", matrix)
    return out_path, policy, matrix


def build_route_costs_and_learning() -> tuple[Path, pd.DataFrame]:
    rows = []
    case_scale = {
        "low": ("low_capex", "low_fixed_opex", "low_variable_opex"),
        "base": ("base_capex", "base_fixed_opex", "base_variable_opex"),
        "high": ("high_capex", "high_fixed_opex", "high_variable_opex"),
    }
    crf = capital_recovery_factor(0.08, 20)
    for route in ROUTE_COSTS:
        for case, (capex_col, fixed_col, variable_col) in case_scale.items():
            capex = getattr(route, capex_col)
            fixed = getattr(route, fixed_col)
            variable = getattr(route, variable_col)
            rows.append(
                {
                    "pathway": route.pathway,
                    "technology_family": route.technology_family,
                    "cost_case": case,
                    "capex_usd_per_tpa_co2": capex,
                    "fixed_opex_usd_per_tco2": fixed,
                    "variable_opex_usd_per_tco2": variable,
                    "current_model_capex_usd_per_tpa_co2": route.current_capex,
                    "current_model_fixed_opex_usd_per_tco2": route.current_fixed_opex,
                    "current_model_variable_opex_usd_per_tco2": route.current_variable_opex,
                    "capex_multiplier_vs_current": capex / max(route.current_capex, 1e-9),
                    "fixed_opex_multiplier_vs_current": fixed / max(route.current_fixed_opex, 1e-9),
                    "variable_opex_multiplier_vs_current": variable / max(route.current_variable_opex, 1e-9),
                    "annualized_cost_usd_per_tco2": capex * crf / 0.9 + fixed + variable,
                    "evidence_grade": route.evidence_grade,
                    "source_url": route.source_url,
                    "limitation": route.limitation,
                }
            )
    route_costs = pd.DataFrame(rows)
    write_csv(PROCESSED / "route_capex_opex_benchmark_reviewer_enhanced.csv", route_costs)

    learning = pd.read_csv(DATA / "technology_scenarios.csv")
    enhanced_rows = []
    for route in ROUTE_COSTS:
        for year in [2030, 2040, 2050, 2060]:
            enhanced_rows.append(
                {
                    "year": year,
                    "selector_type": "pathway",
                    "selector": route.pathway,
                    "capex_multiplier": round(route.base_capex / max(route.current_capex, 1e-9), 6),
                    "fixed_opex_multiplier": round(route.base_fixed_opex / max(route.current_fixed_opex, 1e-9), 6),
                    "variable_opex_multiplier": round(route.base_variable_opex / max(route.current_variable_opex, 1e-9), 6),
                }
            )
    enhanced = pd.concat([learning, pd.DataFrame(enhanced_rows)], ignore_index=True, sort=False)
    out_path = DATA / "technology_scenarios_reviewer_enhanced.csv"
    write_csv(out_path, enhanced)
    return out_path, route_costs


def build_hourly_profiles() -> tuple[Path, pd.DataFrame]:
    rows = []
    for profile_id, settings in PROFILE_SETTINGS.items():
        base_price = settings["base_price"]
        base_emissions = settings["base_emissions"]
        volatility = settings["volatility"]
        for hour in range(8760):
            day = hour // 24
            hod = hour % 24
            seasonal = math.sin(2 * math.pi * (day - 15) / 365.0)
            solar = max(0.0, math.sin(math.pi * (hod - 6) / 12.0))
            evening_peak = math.exp(-((hod - 20) / 3.0) ** 2)
            wind_like = 0.5 + 0.5 * math.sin(2 * math.pi * hour / 73.0 + 0.7)
            low_carbon_shape = 0.45 * solar + 0.35 * wind_like
            price = base_price * (1 + volatility * (0.35 * seasonal + 0.55 * evening_peak - 0.50 * low_carbon_shape))
            emissions = base_emissions * (1 + 0.22 * evening_peak + 0.12 * seasonal - 0.45 * low_carbon_shape)
            rows.append(
                {
                    "profile_id": profile_id,
                    "hour": hour,
                    "price_usd_per_mwh": round(max(0.0, price), 4),
                    "emissions_kgco2e_per_mwh": round(max(5.0, emissions), 4),
                    "profile_type": "marginal_electricity_proxy",
                    "evidence_grade": "C",
                    "source_url": "https://www.nature.com/articles/s41597-026-07272-6",
                    "limitation": "Synthetic hourly marginal proxy calibrated to published China hourly carbon-factor concept; not a dispatch model.",
                }
            )
    profiles = pd.DataFrame(rows)
    out_path = DATA / "hourly_energy_profiles_reviewer_enhanced.csv"
    write_csv(out_path, profiles)
    write_csv(PROCESSED / "marginal_electricity_proxy_profiles.csv", profiles)
    return out_path, profiles


def _province_storage_capacity(provinces: list[str]) -> dict[str, float]:
    screen = read_csv(STORAGE_SCREEN)
    if screen.empty:
        return {"potential": 0.0, "injectivity": 0.0}
    if "level" in screen.columns:
        screen = screen[screen["level"].astype(str).eq("province")].copy()
    selected = screen[screen["region"].isin(provinces)].copy()
    return {
        "potential": float(pd.to_numeric(selected["storage_potential_all_mt"], errors="coerce").fillna(0).sum()),
        "injectivity": float(pd.to_numeric(selected["screening_injection_capacity_mtpa"], errors="coerce").fillna(0).sum()),
    }


def build_storage_pressure_proxy(destinations: pd.DataFrame) -> pd.DataFrame:
    rows = []
    basin_definitions = {
        "CN_BOHAI_STORAGE": {
            "basin_proxy": "Bohai Bay proxy",
            "provinces": ["Shandong", "Hebei", "Tianjin", "Liaoning"],
            "well_rate": 0.42,
            "max_wells": 180,
            "pressure_limit_fraction": 0.65,
        },
        "CN_ORDOS_STORAGE": {
            "basin_proxy": "Ordos Basin proxy",
            "provinces": ["Inner Mongolia Autonomous Region", "Shaanxi", "Ningxia Hui Autonomous Region", "Gansu"],
            "well_rate": 0.30,
            "max_wells": 90,
            "pressure_limit_fraction": 0.65,
        },
    }
    for destination_id, spec in basin_definitions.items():
        current = destinations.loc[destinations["destination_id"] == destination_id]
        if current.empty:
            continue
        current_capacity = float(current.iloc[0]["capacity_mtco2_per_year"])
        storage = _province_storage_capacity(spec["provinces"])
        well_capacity = spec["well_rate"] * spec["max_wells"]
        injectivity_capacity = storage["injectivity"] * spec["pressure_limit_fraction"]
        constrained_capacity = min(current_capacity, well_capacity, injectivity_capacity)
        stress = current_capacity / max(constrained_capacity, 1e-9)
        pressure_constraint_proxy = max(0.0, min(1.0, 1.0 / max(stress, 1.0)))
        rows.append(
            {
                "destination_id": destination_id,
                "basin_proxy": spec["basin_proxy"],
                "province_group": ";".join(spec["provinces"]),
                "published_storage_potential_mt": round(storage["potential"], 4),
                "published_screening_injection_capacity_mtpa": round(storage["injectivity"], 4),
                "proxy_well_rate_mtpa_per_well": spec["well_rate"],
                "proxy_max_well_count": spec["max_wells"],
                "proxy_wellfield_capacity_mtpa": round(well_capacity, 4),
                "pressure_limit_fraction_of_screening_injectivity": spec["pressure_limit_fraction"],
                "original_model_capacity_mtpa": current_capacity,
                "pressure_constrained_capacity_mtpa": round(constrained_capacity, 4),
                "pressure_constraint_proxy_0_to_1": round(pressure_constraint_proxy, 4),
                "required_wells_for_original_capacity": round(current_capacity / spec["well_rate"], 2),
                "buildout_ramp_years_at_20_wells_per_year": round((current_capacity / spec["well_rate"]) / 20.0, 2),
                "source_url": "https://www.nature.com/articles/s41597-025-04875-3; https://doi.org/10.6084/m9.figshare.27646707",
                "evidence_grade": "B_for_storage_grid_C_for_pressure_proxy",
                "limitation": "This is an injectivity/wellfield pressure proxy, not a numerical reservoir simulation.",
            }
        )
    proxy = pd.DataFrame(rows)
    write_csv(PROCESSED / "storage_pressure_proxy_enhanced.csv", proxy)
    return proxy


def build_h2_constraints() -> pd.DataFrame:
    rows = []
    for item in H2_BUILDOUT:
        available = item["announced_low_carbon_h2_mt_per_year"] * item["model_available_fraction"]
        rows.append(
            {
                **item,
                "model_available_low_carbon_h2_mt_per_year": round(available, 4),
                "co2_capacity_at_170kg_h2_per_tco2_mtco2_per_year": round(available / 0.170, 4),
                "co2_capacity_at_90kg_h2_per_tco2_mtco2_per_year": round(available / 0.090, 4),
            }
        )
    h2 = pd.DataFrame(rows)
    write_csv(PROCESSED / "hydrogen_project_pipeline_constraints_reviewer_enhanced.csv", h2)
    return h2


def build_destinations(hourly: pd.DataFrame, storage_proxy: pd.DataFrame, h2_constraints: pd.DataFrame) -> tuple[Path, pd.DataFrame]:
    destinations = pd.read_csv(DATA / "spatial_destinations.csv")
    numeric_cols = [
        "capacity_mtco2_per_year",
        "electricity_price_usd_per_mwh",
        "grid_emissions_kgco2e_per_mwh",
        "carbon_price_usd_per_tco2",
        "carbon_tax_usd_per_tco2",
        "durable_removal_credit_usd_per_tco2",
        "permit_risk_cost_usd_per_tco2",
        "trl_risk_premium_fraction",
    ]
    for col in numeric_cols:
        if col in destinations.columns:
            destinations[col] = pd.to_numeric(destinations[col], errors="coerce").astype(float)
    profile_means = (
        hourly.groupby("profile_id")[["price_usd_per_mwh", "emissions_kgco2e_per_mwh"]]
        .mean()
        .to_dict(orient="index")
    )

    for idx, row in destinations.iterrows():
        destination_id = row["destination_id"]
        profile_id = DESTINATION_PROFILE_MAP.get(destination_id, row.get("hourly_profile_id", ""))
        if profile_id in profile_means:
            destinations.at[idx, "hourly_profile_id"] = profile_id
            destinations.at[idx, "electricity_price_usd_per_mwh"] = round(profile_means[profile_id]["price_usd_per_mwh"], 4)
            destinations.at[idx, "grid_emissions_kgco2e_per_mwh"] = round(profile_means[profile_id]["emissions_kgco2e_per_mwh"], 4)
        destinations.at[idx, "carbon_price_usd_per_tco2"] = 0.0
        destinations.at[idx, "carbon_tax_usd_per_tco2"] = 0.0
        destinations.at[idx, "durable_removal_credit_usd_per_tco2"] = 0.0

    for _, row in storage_proxy.iterrows():
        mask = destinations["destination_id"].eq(row["destination_id"])
        if not mask.any():
            continue
        destinations.loc[mask, "capacity_mtco2_per_year"] = row["pressure_constrained_capacity_mtpa"]
        pressure_stress = 1.0 / max(float(row["pressure_constraint_proxy_0_to_1"]), 1e-9)
        destinations.loc[mask, "permit_risk_cost_usd_per_tco2"] = 2.0 + min(12.0, 2.5 * pressure_stress)
        destinations.loc[mask, "trl_risk_premium_fraction"] = 0.025

    for _, row in h2_constraints.iterrows():
        mask = destinations["destination_id"].eq(row["destination_id"])
        if not mask.any():
            continue
        current_capacity = float(destinations.loc[mask, "capacity_mtco2_per_year"].iloc[0])
        constrained = min(current_capacity, float(row["co2_capacity_at_170kg_h2_per_tco2_mtco2_per_year"]))
        destinations.loc[mask, "capacity_mtco2_per_year"] = round(constrained, 4)
        destinations.loc[mask, "permit_risk_cost_usd_per_tco2"] = (
            pd.to_numeric(destinations.loc[mask, "permit_risk_cost_usd_per_tco2"], errors="coerce").fillna(0) + 4.0
        ).to_numpy()

    out_path = DATA / "spatial_destinations_reviewer_enhanced.csv"
    write_csv(out_path, destinations)
    return out_path, destinations


def build_saf_premium_cases(jet_base: float) -> pd.DataFrame:
    rows = []
    for market, eligibility, base_premium in [
        ("china", 0.25, 1.50),
        ("eu_saf", 0.75, 1.80),
        ("global_screening", 0.40, 1.65),
    ]:
        for pathway in ["co2_h2_ft_saf", "co2_methanol_to_jet_saf"]:
            for year, scale in [(2030, 1.0), (2040, 0.85), (2050, 0.70)]:
                for case, multiplier in [("low", 0.45), ("base", 1.0), ("high", 1.9)]:
                    premium = base_premium * scale * multiplier
                    rows.append(
                        {
                            "market": market,
                            "pathway": pathway,
                            "year": year,
                            "price_case": case,
                            "fossil_jet_benchmark_usd_per_kg": round(jet_base, 5),
                            "saf_premium_usd_per_kg": round(premium, 5),
                            "effective_policy_premium_usd_per_kg": round(premium * eligibility, 5),
                            "eligibility_fraction": eligibility,
                            "source_url": "https://www.iata.org/en/programs/sustainability/sustainable-aviation-fuels/; https://www.spglobal.com/energy/en/pricing-benchmarks/assessments/agriculture/global-sustainable-aviation-fuel-price-explained",
                            "evidence_grade": "C",
                            "limitation": "Premium is a market proxy, not a public China SAF offtake contract.",
                        }
                    )
    saf = pd.DataFrame(rows)
    write_csv(PROCESSED / "saf_premium_proxy_cases.csv", saf)
    return saf


def build_finance_and_reliability() -> tuple[Path, Path]:
    finance = pd.read_csv(DATA / "finance_assumptions.csv")
    reliability = pd.read_csv(DATA / "technology_reliability.csv")

    finance_extra = [
        {
            "region": "all",
            "pathway": "co2_h2_ft_saf",
            "technology_family": "thermochemical",
            "project_type": "saf_offtake_with_policy_risk",
            "year": 2030,
            "wacc_low": 0.075,
            "wacc_base": 0.115,
            "wacc_high": 0.18,
            "construction_years": 4,
            "capex_contingency_fraction": 0.30,
            "owner_cost_fraction": 0.12,
            "debt_fraction": 0.45,
            "required_dscr": 1.45,
            "offtake_contract_years": 5,
            "merchant_risk_premium": 0.035,
            "policy_risk_premium": 0.045,
            "notes": "Reviewer-enhanced FOAK CO2-derived FT-SAF financing proxy.",
        },
        {
            "region": "all",
            "pathway": "co2_methanol_to_jet_saf",
            "technology_family": "thermochemical",
            "project_type": "saf_offtake_with_policy_risk",
            "year": 2030,
            "wacc_low": 0.08,
            "wacc_base": 0.12,
            "wacc_high": 0.19,
            "construction_years": 4,
            "capex_contingency_fraction": 0.32,
            "owner_cost_fraction": 0.12,
            "debt_fraction": 0.42,
            "required_dscr": 1.50,
            "offtake_contract_years": 5,
            "merchant_risk_premium": 0.04,
            "policy_risk_premium": 0.05,
            "notes": "Reviewer-enhanced MTJ-SAF financing proxy.",
        },
    ]
    reliability_extra = [
        {
            "pathway": "geological_storage",
            "technology_family": "storage",
            "year": 2030,
            "trl": 8,
            "availability_fraction": 0.88,
            "catalyst_lifetime_hours": 0,
            "stack_lifetime_hours": 0,
            "replacement_cost_fraction": 0.03,
            "performance_degradation_per_year": 0.003,
            "contingency_fraction": 0.18,
            "scale_exponent": 0.80,
            "min_commercial_scale_tco2_per_year": 1000000,
            "notes": "Reviewer-enhanced storage reliability includes pressure/injectivity uncertainty.",
        },
        {
            "pathway": "co2_h2_ft_saf",
            "technology_family": "thermochemical",
            "year": 2030,
            "trl": 5.5,
            "availability_fraction": 0.76,
            "catalyst_lifetime_hours": 14000,
            "stack_lifetime_hours": 0,
            "replacement_cost_fraction": 0.18,
            "performance_degradation_per_year": 0.018,
            "contingency_fraction": 0.36,
            "scale_exponent": 0.65,
            "min_commercial_scale_tco2_per_year": 700000,
            "notes": "Reviewer-enhanced FT-SAF reduced-order risk penalty.",
        },
        {
            "pathway": "co2_methanol_to_jet_saf",
            "technology_family": "thermochemical",
            "year": 2030,
            "trl": 5,
            "availability_fraction": 0.72,
            "catalyst_lifetime_hours": 12000,
            "stack_lifetime_hours": 0,
            "replacement_cost_fraction": 0.20,
            "performance_degradation_per_year": 0.02,
            "contingency_fraction": 0.40,
            "scale_exponent": 0.65,
            "min_commercial_scale_tco2_per_year": 500000,
            "notes": "Reviewer-enhanced MTJ-SAF reduced-order risk penalty.",
        },
    ]
    finance_out = pd.concat([finance, pd.DataFrame(finance_extra)], ignore_index=True, sort=False)
    reliability_out = pd.concat([reliability, pd.DataFrame(reliability_extra)], ignore_index=True, sort=False)
    finance_path = DATA / "finance_assumptions_reviewer_enhanced.csv"
    reliability_path = DATA / "technology_reliability_reviewer_enhanced.csv"
    write_csv(finance_path, finance_out)
    write_csv(reliability_path, reliability_out)
    return finance_path, reliability_path


def build_assumptions_limitations(
    product_prices_path: Path,
    policy_path: Path,
    learning_path: Path,
    hourly_path: Path,
    destination_path: Path,
    finance_path: Path,
    reliability_path: Path,
) -> pd.DataFrame:
    rows = [
        {
            "module": "SAF premium",
            "model_input": str(policy_path.relative_to(ROOT)),
            "evidence_grade": "C",
            "assumption": "SAF premium is separated from fossil jet sale price and multiplied by route eligibility.",
            "limitation": "No public China route-specific SAF offtake contract price is available; this is a premium sensitivity.",
        },
        {
            "module": "Route CAPEX/OPEX",
            "model_input": str(learning_path.relative_to(ROOT)),
            "evidence_grade": "B/C/D by route",
            "assumption": "Route benchmark multipliers adjust the existing reduced-order pathway cost model.",
            "limitation": "Not project EPC data; electrochemical and photochemical routes remain weak scale-up assumptions.",
        },
        {
            "module": "Marginal electricity",
            "model_input": str(hourly_path.relative_to(ROOT)),
            "evidence_grade": "C",
            "assumption": "Hourly profiles represent marginal-electricity proxy shapes instead of annual average grid electricity.",
            "limitation": "No unit-commitment dispatch model; do not claim measured marginal emissions.",
        },
        {
            "module": "Reservoir pressure",
            "model_input": str(destination_path.relative_to(ROOT)),
            "evidence_grade": "B/C",
            "assumption": "Storage capacity is capped by regional injectivity, proxy well count, and pressure derating.",
            "limitation": "Pressure buildup, plume migration, and leakage are not simulated numerically.",
        },
        {
            "module": "China ETS/CCER",
            "model_input": str(policy_path.relative_to(ROOT)),
            "evidence_grade": "A for rules; C for route mapping",
            "assumption": "Routes receive no China CCER benefit unless explicitly mapped; ETS allowance value is low and partial.",
            "limitation": "Project-specific registration, source-sector coverage, and method eligibility remain unresolved.",
        },
        {
            "module": "Domestic product prices",
            "model_input": str(product_prices_path.relative_to(ROOT)),
            "evidence_grade": "B/C/D",
            "assumption": "Methane and SAF are anchored to observed fossil benchmarks; low-carbon premiums are separated.",
            "limitation": "Specialty products still need paid/open China spot databases for B-grade evidence.",
        },
        {
            "module": "Finance/reliability",
            "model_input": f"{finance_path.relative_to(ROOT)}; {reliability_path.relative_to(ROOT)}",
            "evidence_grade": "C",
            "assumption": "FOAK and policy-risk premiums are higher for SAF and weak TRL routes.",
            "limitation": "Bank term sheets and project-level availability are not observed.",
        },
    ]
    audit = pd.DataFrame(rows)
    write_csv(PROCESSED / "assumptions_limitations_reviewer_enhanced.csv", audit)
    return audit


def write_doc(audit: pd.DataFrame, manifest: pd.DataFrame) -> None:
    DOC.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Reviewer-enhanced model assumptions",
        "",
        f"Generated: {datetime.now(timezone.utc).replace(microsecond=0).isoformat()}",
        "",
        "## Files generated",
        "",
    ]
    for row in manifest.itertuples(index=False):
        lines.append(f"- `{row.path}`: {row.rows} rows; use: {row.model_use}")
    lines.extend(["", "## Assumptions and limitations", ""])
    for row in audit.itertuples(index=False):
        lines.append(f"### {row.module}")
        lines.append(f"- Input: `{row.model_input}`")
        lines.append(f"- Evidence grade: {row.evidence_grade}")
        lines.append(f"- Assumption: {row.assumption}")
        lines.append(f"- Limitation: {row.limitation}")
        lines.append("")
    lines.extend(
        [
            "## Claim boundary",
            "",
            "The reviewer-enhanced run is suitable for conservative screening. It is not a validated national investment plan. "
            "SAF premium, route CAPEX/OPEX, marginal electricity and reservoir pressure are explicitly treated as proxy/assumption layers.",
            "",
        ]
    )
    DOC.write_text("\n".join(lines), encoding="utf-8")


def build_manifest(paths: list[tuple[Path, str]]) -> pd.DataFrame:
    rows = []
    for path, model_use in paths:
        df = read_csv(path)
        rows.append(
            {
                "path": str(path.relative_to(ROOT)),
                "rows": int(len(df)),
                "model_use": model_use,
                "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            }
        )
    manifest = pd.DataFrame(rows)
    write_csv(PROCESSED / "reviewer_enhanced_input_manifest.csv", manifest)
    return manifest


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)

    china_ets = latest_china_ets_price()
    product_path, _, _ = build_product_prices()
    policy_path, _, _ = build_policy_rules(china_ets)
    learning_path, _ = build_route_costs_and_learning()
    hourly_path, hourly = build_hourly_profiles()
    h2 = build_h2_constraints()
    base_destinations = pd.read_csv(DATA / "spatial_destinations.csv")
    storage_proxy = build_storage_pressure_proxy(base_destinations)
    destination_path, _ = build_destinations(hourly, storage_proxy, h2)
    finance_path, reliability_path = build_finance_and_reliability()
    saf = build_saf_premium_cases(recent_market_stat("us_gulf_coast_jet_fuel")["median"] or 0.95)

    audit = build_assumptions_limitations(
        product_path,
        policy_path,
        learning_path,
        hourly_path,
        destination_path,
        finance_path,
        reliability_path,
    )
    manifest = build_manifest(
        [
            (product_path, "Reviewer-enhanced product price layer."),
            (policy_path, "China ETS/CCER and SAF premium eligibility rules."),
            (learning_path, "Route-specific CAPEX/OPEX benchmark multipliers."),
            (hourly_path, "Marginal-electricity proxy hourly profiles."),
            (destination_path, "Spatial destinations with H2 and reservoir constraints."),
            (finance_path, "Reviewer-enhanced finance assumptions."),
            (reliability_path, "Reviewer-enhanced reliability assumptions."),
            (PROCESSED / "route_capex_opex_benchmark_reviewer_enhanced.csv", "AI route-cost benchmark training data."),
            (PROCESSED / "policy_eligibility_matrix_reviewer_enhanced.csv", "AI policy eligibility training data."),
            (PROCESSED / "saf_premium_proxy_cases.csv", "AI SAF premium training data."),
            (PROCESSED / "storage_pressure_proxy_enhanced.csv", "AI storage pressure proxy training data."),
            (PROCESSED / "hydrogen_project_pipeline_constraints_reviewer_enhanced.csv", "H2 buildout constraint table."),
            (PROCESSED / "assumptions_limitations_reviewer_enhanced.csv", "Assumption and limitation audit."),
        ]
    )
    write_doc(audit, manifest)

    print("Reviewer-enhanced model input layer built.")
    print(f"China ETS price anchor: {china_ets:.4f} USD/tCO2e")
    print(f"SAF premium cases: {len(saf)}")
    print(f"Manifest: {PROCESSED / 'reviewer_enhanced_input_manifest.csv'}")
    print(f"Assumptions document: {DOC}")


if __name__ == "__main__":
    main()
