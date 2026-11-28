"""Formal LP deployment optimization and uncertainty screen for the Joule draft.

The spatial profitability matrix scores each source-destination-pathway route.
This post-processor adds two reviewer-facing checks:

1. A continuous linear program for deployment selection under source,
   destination, and product-market constraints.
2. A Monte Carlo screen for pathway profitability probability and key drivers.
"""

from __future__ import annotations

import csv
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import lil_matrix


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "scripts"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from analyze_market_stress_scenarios import (  # noqa: E402
    CATEGORY_BY_PATHWAY,
    CATEGORY_COLORS,
    CATEGORY_LABELS,
    H2_KG_PER_TCO2,
    PATHWAY_LABELS,
    PLANT_SIZE_MTCO2_PER_YEAR,
    STRESS_SCENARIOS,
    adjusted_margin,
    f,
    load_capacities,
    load_price_table,
    read_csv,
    target_product_price,
    write_csv,
)
from temporal_scenario import city_non_dac_cap_factor  # noqa: E402


CHINA = ROOT / "output" / "china2060_optimistic_profitability"
OUT = ROOT / "output" / "china2060_deployment_optimization"
FIG_OUT = ROOT / "docs" / "joule_submission" / "figures_composite"
CEADS_CITY_CAPS = ROOT / "data" / "processed" / "co2_sources" / "ceads_city_emission_lp_caps.csv"


LP_YEARS = [2030, 2035, 2040, 2045, 2050, 2055, 2060]
LP_SCENARIOS = [scenario.name for scenario in STRESS_SCENARIOS]
DURABLE_TARGETS_MTCO2 = [80.0, 100.0, 250.0, 500.0, 1000.0]
MC_YEAR = 2060
MC_SAMPLES = 5000
RANDOM_SEED = 2602060
EPS = 1e-9
CONSTRAINT_REPORTS: list[dict[str, Any]] = []

RESOURCE_RAMP = {
    2030: 0.06,
    2035: 0.14,
    2040: 0.28,
    2045: 0.46,
    2050: 0.66,
    2055: 0.84,
    2060: 1.00,
}

H2_SUPPLY_2060_MT = {
    "Inner Mongolia": 8.5,
    "Xinjiang": 8.0,
    "Gansu": 4.5,
    "Qinghai": 3.5,
    "Ningxia": 2.4,
    "Shaanxi": 2.2,
    "Shanxi": 1.8,
    "Hebei": 1.6,
    "Shandong": 1.6,
    "Jiangsu": 1.1,
    "Guangdong": 1.0,
    "Shanghai": 0.35,
    "Tianjin": 0.35,
    "Beijing": 0.25,
}

LOW_CARBON_POWER_2060_TWH = {
    "Inner Mongolia": 520.0,
    "Xinjiang": 500.0,
    "Gansu": 260.0,
    "Qinghai": 210.0,
    "Ningxia": 140.0,
    "Shaanxi": 130.0,
    "Shanxi": 120.0,
    "Hebei": 115.0,
    "Shandong": 150.0,
    "Jiangsu": 95.0,
    "Guangdong": 90.0,
    "Shanghai": 25.0,
    "Tianjin": 25.0,
    "Beijing": 20.0,
}

WATER_LIMIT_2060_MILLION_M3 = {
    "Inner Mongolia": 240.0,
    "Xinjiang": 210.0,
    "Gansu": 130.0,
    "Qinghai": 120.0,
    "Ningxia": 90.0,
    "Shaanxi": 130.0,
    "Shanxi": 120.0,
    "Hebei": 150.0,
    "Shandong": 180.0,
    "Jiangsu": 210.0,
    "Guangdong": 230.0,
}

STORAGE_INJECTION_2060_MT = {
    "Inner Mongolia": 90.0,
    "Shaanxi": 85.0,
    "Shandong": 75.0,
    "Hebei": 65.0,
    "Xinjiang": 65.0,
    "Jilin": 45.0,
    "Liaoning": 45.0,
    "Heilongjiang": 42.0,
    "Sichuan": 35.0,
    "Jiangsu": 30.0,
}

SAF_OFFTAKE_2060_MT_PRODUCT = {
    "Guangdong": 3.8,
    "Shanghai": 2.8,
    "Jiangsu": 2.6,
    "Zhejiang": 2.4,
    "Shandong": 2.2,
    "Beijing": 1.5,
    "Tianjin": 1.2,
    "Sichuan": 1.1,
    "Hubei": 0.9,
    "Inner Mongolia": 0.6,
    "Xinjiang": 0.5,
}

SAF_REFINERY_2060_MT_PRODUCT = {
    "Guangdong": 3.0,
    "Shanghai": 2.3,
    "Jiangsu": 2.1,
    "Zhejiang": 2.0,
    "Shandong": 2.4,
    "Tianjin": 1.1,
    "Sichuan": 0.9,
    "Hubei": 0.7,
    "Inner Mongolia": 0.5,
    "Xinjiang": 0.4,
}

MINERAL_FEEDSTOCK_2060_MT = {
    "Hebei": 150.0,
    "Shandong": 135.0,
    "Jiangsu": 120.0,
    "Guangdong": 115.0,
    "Zhejiang": 95.0,
    "Anhui": 90.0,
    "Hubei": 85.0,
    "Sichuan": 80.0,
    "Shaanxi": 78.0,
    "Inner Mongolia": 70.0,
    "Xinjiang": 55.0,
    "Gansu": 42.0,
}

MINERAL_CONSTRUCTION_MARKET_2060_MT_PRODUCT = {
    "Hebei": 110.0,
    "Shandong": 125.0,
    "Jiangsu": 130.0,
    "Guangdong": 145.0,
    "Zhejiang": 115.0,
    "Anhui": 80.0,
    "Hubei": 90.0,
    "Sichuan": 95.0,
    "Shaanxi": 62.0,
    "Inner Mongolia": 48.0,
    "Xinjiang": 40.0,
    "Gansu": 35.0,
}

STORAGE_WELL_DRILLING_2060_WELLS = {
    "Inner Mongolia": 260.0,
    "Shaanxi": 250.0,
    "Shandong": 210.0,
    "Hebei": 190.0,
    "Xinjiang": 180.0,
    "Jilin": 130.0,
    "Liaoning": 125.0,
    "Heilongjiang": 120.0,
    "Sichuan": 105.0,
    "Jiangsu": 90.0,
}

STORAGE_PRESSURE_BUDGET_2060_INDEX = {
    "Inner Mongolia": 2.1,
    "Shaanxi": 2.0,
    "Shandong": 1.8,
    "Hebei": 1.6,
    "Xinjiang": 1.5,
    "Jilin": 1.2,
    "Liaoning": 1.2,
    "Heilongjiang": 1.1,
    "Sichuan": 1.0,
    "Jiangsu": 0.9,
}

DEFAULT_RESOURCE = {
    "h2_mt": 0.55,
    "power_twh": 50.0,
    "water_million_m3": 110.0,
    "storage_mt": 18.0,
    "mrv_mt": 25.0,
    "electrolyzer_gw": 2.0,
    "capex_busd": 15.0,
    "saf_offtake_mt_product": 0.35,
    "saf_refinery_mt_product": 0.28,
    "mineral_feedstock_mt": 18.0,
    "mineral_market_mt_product": 12.0,
    "storage_wells": 32.0,
    "storage_pressure_index": 0.35,
}

MIN_PROJECT_SCALE_MTCO2 = {
    "geological_storage": 1.5,
    "synthetic_fuels": 0.35,
    "mineral_products": 0.08,
    "chemicals": 0.05,
}

# FIX 2026-11 (stock vs. rate). DEFAULT_RESOURCE["electrolyzer_gw"] and ["capex_busd"] are annual BUILD and
# DEPLOYMENT rates per region (uniform placeholders pending policy grounding), but each annual LP constrains the
# installed stock that serves that year's flows. The stock is therefore bounded by what the stated rates could have
# built within one asset lifetime. CO2 electrolysers draw on the same electrochemical stack-build budget as water
# electrolysers.
ASSET_LIFETIME_YEARS = 20
FIRST_BUILD_YEAR = 2030
SLOW_RESOURCE_SCAN = False  # True reproduces the original per-column scan over all resource specs (for verification)


def cumulative_build_limit(rate_per_year: float, year: int, scenario: Any) -> float:
    start = max(FIRST_BUILD_YEAR, year - ASSET_LIFETIME_YEARS + 1)
    return rate_per_year * sum(ramp_for_year(t) for t in range(start, year + 1)) * scenario.destination_capacity_multiplier


def esc(value: Any) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def svg_text(
    x: float,
    y: float,
    value: Any,
    size: int = 12,
    weight: int = 400,
    anchor: str = "start",
    color: str = "#202426",
) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}" fill="{color}">{esc(value)}</text>'
    )


def rect(x: float, y: float, w: float, h: float, fill: str, stroke: str = "none", sw: float = 1.0) -> str:
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(0.0, w):.1f}" height="{max(0.0, h):.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def line(x1: float, y1: float, x2: float, y2: float, stroke: str = "#dfe6e8", sw: float = 1.0) -> str:
    return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" stroke-width="{sw}"/>'


def panel_label(letter: str, title: str, x: float, y: float) -> list[str]:
    return [svg_text(x, y, letter, 16, 700), svg_text(x + 24, y, title, 14, 700)]


def scenario_by_name() -> dict[str, Any]:
    return {scenario.name: scenario for scenario in STRESS_SCENARIOS}


def province_key(region: str) -> str:
    value = str(region or "").strip()
    if " EOR " in value:
        return value.split(" EOR ", 1)[0]
    return value


def ramp_for_year(year: int) -> float:
    if year in RESOURCE_RAMP:
        return RESOURCE_RAMP[year]
    years = sorted(RESOURCE_RAMP)
    if year <= years[0]:
        return RESOURCE_RAMP[years[0]]
    if year >= years[-1]:
        return RESOURCE_RAMP[years[-1]]
    for y0, y1 in zip(years, years[1:]):
        if y0 <= year <= y1:
            frac = (year - y0) / (y1 - y0)
            return RESOURCE_RAMP[y0] + frac * (RESOURCE_RAMP[y1] - RESOURCE_RAMP[y0])
    return 1.0


def limit_for_region(table: dict[str, float], region: str, default_key: str, year: int, scenario: Any) -> float:
    province = province_key(region)
    base = table.get(province, DEFAULT_RESOURCE[default_key])
    return max(0.0, base * ramp_for_year(year) * scenario.destination_capacity_multiplier)


def h2_demand_mt_per_mtco2(row: dict[str, str]) -> float:
    return f(row.get("h2_kg_per_tco2")) / 1000.0


def low_carbon_power_twh_per_mtco2(row: dict[str, str]) -> float:
    total = f(row.get("total_low_carbon_electricity_kwh_per_tco2"))
    if total <= EPS:
        total = f(row.get("process_electricity_kwh_per_tco2")) + f(row.get("h2_kg_per_tco2")) * f(row.get("h2_electrolysis_kwh_per_kg"), 52.0)
    return total / 1000.0


def water_million_m3_per_mtco2(row: dict[str, str]) -> float:
    return f(row.get("water_m3_per_tco2"))


def electrolyzer_gw_per_mtco2(row: dict[str, str]) -> float:
    h2_kg = f(row.get("h2_kg_per_tco2"))
    if h2_kg <= EPS:
        return 0.0
    kwh_per_kg = f(row.get("h2_electrolysis_kwh_per_kg"), 52.0)
    capacity_factor = max(0.35, min(0.85, f(row.get("effective_electricity_capacity_factor"), 0.55) or 0.55))
    return h2_kg * kwh_per_kg / (8760.0 * capacity_factor)


def co2_electrolyzer_gw_per_mtco2(row: dict[str, str]) -> float:
    """FIX 2026-11: stack capacity of direct CO2 electrolysis routes (previously exempt from the stack limit)."""
    if not str(row.get("pathway", "")).startswith("electrolysis_"):
        return 0.0
    kwh = f(row.get("process_electricity_kwh_per_tco2"))
    capacity_factor = max(0.35, min(0.85, f(row.get("effective_electricity_capacity_factor"), 0.55) or 0.55))
    return kwh / (8760.0 * capacity_factor)


def annual_capex_busd_per_mtco2(row: dict[str, str]) -> float:
    return f(row.get("capex_usd_per_tpa_co2")) / 1000.0


def minimum_project_scale_mtco2(row: dict[str, str]) -> float:
    category = CATEGORY_BY_PATHWAY.get(row["pathway"], "other")
    return MIN_PROJECT_SCALE_MTCO2.get(category, 0.0)


def standalone_scale_pass(row: dict[str, str], ub: float) -> bool:
    threshold = minimum_project_scale_mtco2(row)
    if threshold <= EPS:
        return True
    if row.get("hub_id"):
        return True
    return ub + EPS >= threshold


def storage_route(row: dict[str, str]) -> bool:
    return CATEGORY_BY_PATHWAY.get(row["pathway"]) == "geological_storage"


def saf_route(row: dict[str, str]) -> bool:
    return CATEGORY_BY_PATHWAY.get(row["pathway"]) == "synthetic_fuels" or str(row.get("pathway", "")).endswith("_saf")


def mineral_route(row: dict[str, str]) -> bool:
    return CATEGORY_BY_PATHWAY.get(row["pathway"]) == "mineral_products"


def mrv_credit_route(row: dict[str, str]) -> bool:
    return f(row.get("policy_revenue_usd_per_tco2")) > EPS or f(row.get("net_durable_retained_kgco2e_per_tco2")) > EPS


def saf_product_mt_per_mtco2(row: dict[str, str]) -> float:
    value = f(row.get("saf_output_t_per_tco2"))
    if value <= EPS:
        value = f(row.get("marketable_product_kg_per_tco2")) / 1000.0
    return value if saf_route(row) else 0.0


def mineral_feedstock_mt_per_mtco2(row: dict[str, str]) -> float:
    value = f(row.get("mineral_feedstock_required_t_per_tco2"))
    return value if mineral_route(row) and value > EPS else (3.125 if mineral_route(row) else 0.0)


def mineral_product_mt_per_mtco2(row: dict[str, str]) -> float:
    value = f(row.get("mineral_product_output_t_per_tco2"))
    if value <= EPS:
        value = f(row.get("marketable_product_kg_per_tco2")) / 1000.0
    return value if mineral_route(row) else 0.0


def storage_wells_per_mtco2(row: dict[str, str]) -> float:
    value = f(row.get("storage_well_count_required_per_mtco2_yr"))
    return value if storage_route(row) and value > EPS else (4.0 if storage_route(row) else 0.0)


def storage_pressure_index_per_mtco2(row: dict[str, str]) -> float:
    value = f(row.get("storage_pressure_proxy"))
    if value <= EPS:
        value = 0.025
    return value if storage_route(row) else 0.0


def resource_constraint_specs(
    variables: list[dict[str, Any]],
    year: int,
    scenario: Any,
) -> list[dict[str, Any]]:
    destination_regions = sorted({province_key(item["row"].get("destination_region", "")) for item in variables})
    corridors = sorted(
        {
            f"{province_key(item['row'].get('source_region', ''))}->{province_key(item['row'].get('destination_region', ''))}"
            for item in variables
            if f(item["row"].get("routed_distance_km")) > 50.0
        }
    )
    specs: list[dict[str, Any]] = []
    for region in destination_regions:
        specs.extend(
            [
                {
                    "constraint_type": "regional_green_h2_supply",
                    "constraint_key": region,
                    "unit": "MtH2 yr-1",
                    "limit": limit_for_region(H2_SUPPLY_2060_MT, region, "h2_mt", year, scenario),
                },
                {
                    "constraint_type": "regional_low_carbon_power",
                    "constraint_key": region,
                    "unit": "TWh yr-1",
                    "limit": limit_for_region(LOW_CARBON_POWER_2060_TWH, region, "power_twh", year, scenario),
                },
                {
                    "constraint_type": "regional_water",
                    "constraint_key": region,
                    "unit": "million m3 yr-1",
                    "limit": limit_for_region(WATER_LIMIT_2060_MILLION_M3, region, "water_million_m3", year, scenario),
                },
                {
                    "constraint_type": "regional_mrv_capacity",
                    "constraint_key": region,
                    "unit": "MtCO2 yr-1",
                    "limit": DEFAULT_RESOURCE["mrv_mt"] * ramp_for_year(year) * scenario.destination_capacity_multiplier,
                },
                {
                    "constraint_type": "regional_electrolyzer_installed_capacity",
                    "constraint_key": region,
                    "unit": "GW installed (H2 + CO2 electrolysers; cumulative build-rate limit)",
                    "limit": cumulative_build_limit(DEFAULT_RESOURCE["electrolyzer_gw"], year, scenario),
                },
                {
                    "constraint_type": "regional_capital_stock",
                    "constraint_key": region,
                    "unit": "BUSD installed capital (cumulative deployment-rate limit)",
                    "limit": cumulative_build_limit(DEFAULT_RESOURCE["capex_busd"], year, scenario),
                },
                {
                    "constraint_type": "saf_certified_offtake_capacity",
                    "constraint_key": region,
                    "unit": "Mt SAF yr-1",
                    "limit": limit_for_region(SAF_OFFTAKE_2060_MT_PRODUCT, region, "saf_offtake_mt_product", year, scenario),
                },
                {
                    "constraint_type": "saf_refinery_integration_capacity",
                    "constraint_key": region,
                    "unit": "Mt SAF yr-1",
                    "limit": limit_for_region(SAF_REFINERY_2060_MT_PRODUCT, region, "saf_refinery_mt_product", year, scenario),
                },
                {
                    "constraint_type": "mineral_feedstock_availability",
                    "constraint_key": region,
                    "unit": "Mt alkaline feedstock yr-1",
                    "limit": limit_for_region(MINERAL_FEEDSTOCK_2060_MT, region, "mineral_feedstock_mt", year, scenario),
                },
                {
                    "constraint_type": "mineral_construction_market_capacity",
                    "constraint_key": region,
                    "unit": "Mt mineral product yr-1",
                    "limit": limit_for_region(MINERAL_CONSTRUCTION_MARKET_2060_MT_PRODUCT, region, "mineral_market_mt_product", year, scenario),
                },
            ]
        )
        specs.extend(
            [
                {
                    "constraint_type": "storage_basin_annual_injection",
                    "constraint_key": region,
                    "unit": "MtCO2 yr-1",
                    "limit": limit_for_region(STORAGE_INJECTION_2060_MT, region, "storage_mt", year, scenario),
                },
                {
                    "constraint_type": "storage_well_drilling_capacity",
                    "constraint_key": region,
                    "unit": "screening wells yr-1",
                    "limit": limit_for_region(STORAGE_WELL_DRILLING_2060_WELLS, region, "storage_wells", year, scenario),
                },
                {
                    "constraint_type": "storage_pressure_risk_budget",
                    "constraint_key": region,
                    "unit": "screening pressure index yr-1",
                    "limit": limit_for_region(STORAGE_PRESSURE_BUDGET_2060_INDEX, region, "storage_pressure_index", year, scenario),
                },
            ]
        )
    for corridor in corridors:
        source_region, destination_region = corridor.split("->", 1)
        same_region = source_region == destination_region
        base_limit = 32.0 if same_region else 18.0
        specs.append(
            {
                "constraint_type": "transport_corridor_capacity",
                "constraint_key": corridor,
                "unit": "MtCO2 yr-1",
                "limit": base_limit * ramp_for_year(year) * scenario.destination_capacity_multiplier,
            }
        )
    return [spec for spec in specs if spec["limit"] > EPS]


def resource_coefficient(row: dict[str, str], spec: dict[str, Any]) -> float:
    region = province_key(row.get("destination_region", ""))
    ctype = spec["constraint_type"]
    if ctype != "transport_corridor_capacity" and region != spec["constraint_key"]:
        return 0.0
    if ctype == "regional_green_h2_supply":
        return h2_demand_mt_per_mtco2(row)
    if ctype == "regional_low_carbon_power":
        return low_carbon_power_twh_per_mtco2(row)
    if ctype == "regional_water":
        return water_million_m3_per_mtco2(row)
    if ctype == "regional_mrv_capacity":
        return 1.0 if mrv_credit_route(row) else 0.0
    if ctype == "regional_electrolyzer_installed_capacity":
        return electrolyzer_gw_per_mtco2(row) + co2_electrolyzer_gw_per_mtco2(row)
    if ctype == "regional_capital_stock":
        return annual_capex_busd_per_mtco2(row)
    if ctype == "storage_basin_annual_injection":
        return 1.0 if storage_route(row) else 0.0
    if ctype == "saf_certified_offtake_capacity":
        return saf_product_mt_per_mtco2(row)
    if ctype == "saf_refinery_integration_capacity":
        return saf_product_mt_per_mtco2(row)
    if ctype == "mineral_feedstock_availability":
        return mineral_feedstock_mt_per_mtco2(row)
    if ctype == "mineral_construction_market_capacity":
        return mineral_product_mt_per_mtco2(row)
    if ctype == "storage_well_drilling_capacity":
        return storage_wells_per_mtco2(row)
    if ctype == "storage_pressure_risk_budget":
        return storage_pressure_index_per_mtco2(row)
    if ctype == "transport_corridor_capacity":
        corridor = f"{province_key(row.get('source_region', ''))}->{province_key(row.get('destination_region', ''))}"
        return 1.0 if corridor == spec["constraint_key"] and f(row.get("routed_distance_km")) > 50.0 else 0.0
    return 0.0


def product_capacity_mtco2(
    row: dict[str, str],
    scenario: Any,
    prices: dict[tuple[int, str], dict[str, float]],
) -> float:
    product = row["product"]
    if product == "none":
        return math.inf
    marketable = f(row["marketable_product_kg_per_tco2"])
    if marketable <= EPS:
        return math.inf
    price_row = prices.get((int(row["year"]), product), {})
    product_mt = price_row.get("volume_limit_mt_product", math.inf)
    return product_mt * scenario.market_volume_multiplier * 1000.0 / marketable


def is_eor_row(row: dict[str, str]) -> bool:
    return row.get("sink_type") == "eor_oilfield" or row.get("destination_id", "").startswith("EOR_")


def is_dac_row(row: dict[str, str]) -> bool:
    return row.get("source_type") == "dac" or row.get("source_id", "").startswith("DAC_")


def is_durable(row: dict[str, str]) -> bool:
    return (
        not is_eor_row(row)
        and CATEGORY_BY_PATHWAY.get(row["pathway"]) in {"geological_storage", "mineral_products"}
    )


def net_avoided_tco2e(row: dict[str, str]) -> float:
    if "adjusted_net_avoided_tco2e_per_tco2" in row:
        return f(row.get("adjusted_net_avoided_tco2e_per_tco2"))
    if "adjusted_net_avoided_kgco2e_per_tco2" in row:
        return f(row.get("adjusted_net_avoided_kgco2e_per_tco2")) / 1000.0
    return 0.0


def append_constraint_usage_reports(
    *,
    year: int,
    scenario: Any,
    durable_target_mtco2: float | None,
    climate_constraint: str,
    objective_mode: str,
    result: Any,
    matrix: lil_matrix,
    rhs: np.ndarray,
    solution: np.ndarray | None,
    constraint_meta: list[dict[str, Any]],
) -> int:
    if solution is not None and result.success:
        usage = np.asarray(matrix.tocsr().dot(solution), dtype=float).ravel()
    else:
        usage = np.full(len(rhs), math.nan, dtype=float)
    try:
        marginals = np.atleast_1d(np.asarray(result.ineqlin.marginals, dtype=float))
    except Exception:
        marginals = np.full(len(rhs), math.nan, dtype=float)

    binding_resource_count = 0
    for meta in constraint_meta:
        row_index = int(meta["row_index"])
        raw_limit = float(rhs[row_index])
        raw_used = float(usage[row_index]) if row_index < len(usage) else math.nan
        constraint_type = str(meta["constraint_type"])
        if constraint_type == "durable_target_lower_bound":
            effective_limit = -raw_limit
            effective_used = -raw_used if math.isfinite(raw_used) else math.nan
            slack = effective_used - effective_limit if math.isfinite(effective_used) else math.nan
        else:
            effective_limit = raw_limit
            effective_used = raw_used
            slack = effective_limit - effective_used if math.isfinite(effective_used) else math.nan
        utilization = (
            effective_used / effective_limit
            if math.isfinite(effective_used) and math.isfinite(effective_limit) and abs(effective_limit) > EPS
            else ""
        )
        binding = (
            bool(result.success)
            and math.isfinite(slack)
            and abs(slack) <= 1e-6 * max(1.0, abs(effective_limit))
        )
        if binding and constraint_type not in {
            "source_availability",
            "destination_capacity",
            "ceads_city_capture_cap",
            "product_market_capacity",
            "durable_target_lower_bound",
        }:
            binding_resource_count += 1
        CONSTRAINT_REPORTS.append(
            {
                "year": year,
                "scenario": scenario.name,
                "scenario_label": scenario.label,
                "objective": objective_mode,
                "climate_constraint": climate_constraint,
                "durable_target_mtco2_per_year": "" if durable_target_mtco2 is None else durable_target_mtco2,
                "solution_success": int(bool(result.success)),
                "constraint_type": constraint_type,
                "constraint_key": meta["constraint_key"],
                "unit": meta["unit"],
                "resource_used": "" if not math.isfinite(effective_used) else effective_used,
                "resource_limit": "" if not math.isfinite(effective_limit) else effective_limit,
                "slack": "" if not math.isfinite(slack) else slack,
                "utilization_fraction": utilization,
                "binding_or_not": int(binding),
                # FIX 2026-11: LP objective is in MUSD (USD/t x Mt), so raw duals are MUSD per unit of the constraint.
                "shadow_price_musd_per_unit": (
                    "" if row_index >= len(marginals) or not math.isfinite(marginals[row_index]) else -float(marginals[row_index])
                ),
                "shadow_price_usd_per_unit": (
                    "" if row_index >= len(marginals) or not math.isfinite(marginals[row_index]) else -float(marginals[row_index]) * 1e6
                ),
            }
        )
    return binding_resource_count


def load_city_emission_caps(year: int | None = None) -> dict[str, float]:
    if not CEADS_CITY_CAPS.exists():
        return {}
    factor = city_non_dac_cap_factor(year) if year is not None else 1.0
    caps: dict[str, float] = {}
    for row in read_csv(CEADS_CITY_CAPS):
        cap = f(row.get("city_non_dac_capture_cap_mtco2_per_year")) * factor
        if cap > EPS:
            caps[str(row["prefecture_code"])] = cap
    return caps


def build_lp(
    records: list[dict[str, str]],
    scenario: Any,
    source_caps: dict[str, float],
    dest_caps: dict[str, float],
    prices: dict[tuple[int, str], dict[str, float]],
    durable_target_mtco2: float | None = None,
    city_caps: dict[str, float] | None = None,
    climate_constraint: str = "none",
    objective_mode: str = "profit_max",
) -> tuple[np.ndarray, lil_matrix, np.ndarray, list[tuple[float, float]], list[dict[str, Any]], list[dict[str, Any]]]:
    city_caps = city_caps if city_caps is not None else load_city_emission_caps()
    year = int(records[0]["year"])
    products = sorted({row["product"] for row in records if row["product"] != "none"})
    sources = sorted(source_caps)
    destinations = sorted(dest_caps)
    capped_cities = sorted(city_caps)
    source_index = {value: i for i, value in enumerate(sources)}
    dest_index = {value: len(sources) + i for i, value in enumerate(destinations)}
    city_index = {
        value: len(sources) + len(destinations) + i for i, value in enumerate(capped_cities)
    }
    product_index = {
        value: len(sources) + len(destinations) + len(capped_cities) + i
        for i, value in enumerate(products)
    }
    row_count = len(sources) + len(destinations) + len(capped_cities) + len(products)
    if durable_target_mtco2 is not None:
        durable_row = row_count
        row_count += 1
    else:
        durable_row = -1
    constraint_meta: list[dict[str, Any]] = []
    for source, idx in source_index.items():
        constraint_meta.append(
            {
                "row_index": idx,
                "constraint_type": "source_availability",
                "constraint_key": source,
                "unit": "MtCO2 yr-1",
                "limit": source_caps[source] * scenario.source_capacity_multiplier,
            }
        )
    for destination, idx in dest_index.items():
        constraint_meta.append(
            {
                "row_index": idx,
                "constraint_type": "destination_capacity",
                "constraint_key": destination,
                "unit": "MtCO2 yr-1",
                "limit": dest_caps[destination] * scenario.destination_capacity_multiplier,
            }
        )
    for city_id, idx in city_index.items():
        constraint_meta.append(
            {
                "row_index": idx,
                "constraint_type": "ceads_city_capture_cap",
                "constraint_key": city_id,
                "unit": "MtCO2 yr-1",
                "limit": city_caps[city_id] * scenario.source_capacity_multiplier,
            }
        )
    for product, idx in product_index.items():
        product_limit = prices.get((year, product), {}).get("volume_limit_mt_product", math.inf) * scenario.market_volume_multiplier
        constraint_meta.append(
            {
                "row_index": idx,
                "constraint_type": "product_market_capacity",
                "constraint_key": product,
                "unit": "Mt product yr-1",
                "limit": product_limit,
            }
        )
    if durable_target_mtco2 is not None:
        constraint_meta.append(
            {
                "row_index": durable_row,
                "constraint_type": "durable_target_lower_bound",
                "constraint_key": f"{durable_target_mtco2:.0f}_MtCO2",
                "unit": "MtCO2 yr-1",
                "limit": -durable_target_mtco2,
            }
        )

    variables: list[dict[str, Any]] = []
    for row in records:
        if is_eor_row(row):
            continue
        if str(row.get("impurity_hard_screen_pass", "1")).strip().lower() not in {"1", "1.0", "true", "yes"}:
            continue
        if saf_route(row) and str(row.get("saf_certification_pass", "1")).strip().lower() not in {"1", "1.0", "true", "yes"}:
            continue
        if mineral_route(row):
            if str(row.get("construction_standard_pass", "1")).strip().lower() not in {"1", "1.0", "true", "yes"}:
                continue
            if str(row.get("leaching_risk_flag", "0")).strip().lower() in {"1", "1.0", "true", "yes"}:
                continue
        row_net_avoided = net_avoided_tco2e(row)
        if climate_constraint == "positive_net_avoided" and row_net_avoided <= EPS:
            continue
        ub = min(
            f(row["deployable_mtco2_per_year"]),
            source_caps.get(row["source_id"], 0.0) * scenario.source_capacity_multiplier,
            dest_caps.get(row["destination_id"], 0.0) * scenario.destination_capacity_multiplier,
            product_capacity_mtco2(row, scenario, prices),
        )
        if ub <= EPS:
            continue
        if not standalone_scale_pass(row, ub):
            continue
        margin = adjusted_margin(row, scenario, prices)
        cost = f(row.get("risk_adjusted_gross_cost_usd_per_tco2"), f(row.get("adjusted_gross_cost_usd_per_tco2")))
        variables.append(
            {
                "row": row,
                "margin": margin,
                "cost": cost,
                "ub": ub,
                "durable": 1.0 if is_durable(row) else 0.0,
                "net_avoided_tco2e_per_tco2": row_net_avoided,
                "category": CATEGORY_BY_PATHWAY.get(row["pathway"], "other"),
                "target_product_price": target_product_price(row, scenario, prices),
            }
        )

    indexed_resource_specs: list[dict[str, Any]] = []
    for spec in resource_constraint_specs(variables, year, scenario):
        spec = dict(spec)
        spec["row_index"] = row_count
        row_count += 1
        constraint_meta.append(spec)
        indexed_resource_specs.append(spec)
    resource_specs = indexed_resource_specs

    if objective_mode == "durable_target_min_cost":
        c = np.array([item["cost"] for item in variables], dtype=float)
    else:
        c = -np.array([item["margin"] for item in variables], dtype=float)
    bounds = [(0.0, item["ub"]) for item in variables]
    a = lil_matrix((row_count, len(variables)), dtype=float)
    b = np.zeros(row_count, dtype=float)
    for source, idx in source_index.items():
        b[idx] = source_caps[source] * scenario.source_capacity_multiplier
    for destination, idx in dest_index.items():
        b[idx] = dest_caps[destination] * scenario.destination_capacity_multiplier
    for city_id, idx in city_index.items():
        b[idx] = city_caps[city_id] * scenario.source_capacity_multiplier
    for product, idx in product_index.items():
        b[idx] = prices.get((year, product), {}).get("volume_limit_mt_product", math.inf) * scenario.market_volume_multiplier
    for spec in resource_specs:
        b[spec["row_index"]] = spec["limit"]

    # PERF 2026-11 (no semantic change): resource_coefficient() is non-zero only for specs keyed to the variable's
    # destination region or to its transport corridor, so index the specs instead of scanning all of them per column.
    specs_by_region: dict[str, list[dict[str, Any]]] = {}
    specs_by_corridor: dict[str, dict[str, Any]] = {}
    for spec in resource_specs:
        if spec["constraint_type"] == "transport_corridor_capacity":
            specs_by_corridor[spec["constraint_key"]] = spec
        else:
            specs_by_region.setdefault(spec["constraint_key"], []).append(spec)

    for col, item in enumerate(variables):
        row = item["row"]
        a[source_index[row["source_id"]], col] = 1.0
        a[dest_index[row["destination_id"]], col] = 1.0
        if not is_dac_row(row) and row["city_id"] in city_index:
            a[city_index[row["city_id"]], col] = 1.0
        product = row["product"]
        if product != "none":
            a[product_index[product], col] = f(row["marketable_product_kg_per_tco2"]) / 1000.0
        if durable_target_mtco2 is not None:
            a[durable_row, col] = -item["durable"]
        if SLOW_RESOURCE_SCAN:
            candidate_specs = resource_specs
        else:
            region = province_key(row.get("destination_region", ""))
            candidate_specs = list(specs_by_region.get(region, []))
            corridor_spec = specs_by_corridor.get(f"{province_key(row.get('source_region', ''))}->{region}")
            if corridor_spec is not None:
                candidate_specs.append(corridor_spec)
        for spec in candidate_specs:
            coeff = resource_coefficient(row, spec)
            if coeff > EPS:
                a[spec["row_index"], col] = coeff
    if durable_target_mtco2 is not None:
        b[durable_row] = -durable_target_mtco2
    return c, a, b, bounds, variables, constraint_meta


def solve_lp(
    year: int,
    scenario: Any,
    records: list[dict[str, str]],
    source_caps: dict[str, float],
    dest_caps: dict[str, float],
    prices: dict[tuple[int, str], dict[str, float]],
    durable_target_mtco2: float | None = None,
    climate_constraint: str = "none",
    objective_mode: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    city_caps = load_city_emission_caps(year)
    if objective_mode is None:
        if durable_target_mtco2 is not None:
            objective_mode = "durable_target_min_cost"
        elif climate_constraint == "positive_net_avoided":
            objective_mode = "climate_constrained_profit_max"
        else:
            objective_mode = "profit_max"
    c, a, b, bounds, variables, constraint_meta = build_lp(
        records,
        scenario,
        source_caps,
        dest_caps,
        prices,
        durable_target_mtco2,
        city_caps,
        climate_constraint,
        objective_mode,
    )
    result = linprog(c, A_ub=a.tocsr(), b_ub=b, bounds=bounds, method="highs")
    summary: dict[str, Any] = {
        "year": year,
        "scenario": scenario.name,
        "scenario_label": scenario.label,
        "objective": objective_mode,
        "climate_constraint": climate_constraint,
        "durable_target_mtco2_per_year": "" if durable_target_mtco2 is None else durable_target_mtco2,
        "status": result.message,
        "success": int(bool(result.success)),
        "variable_count": len(variables),
        "allocated_mtco2_per_year": 0.0,
        "durable_allocated_mtco2_per_year": 0.0,
        "net_avoided_allocated_mtco2e_per_year": 0.0,
        "negative_net_avoided_allocated_mtco2_per_year": 0.0,
        "profitable_but_climate_negative_mtco2_per_year": 0.0,
        "profit_busd_per_year": 0.0,
        "average_margin_usd_per_tco2": 0.0,
        "factory_count": 0,
        "required_support_busd_per_year_if_negative": 0.0,
        "ceads_city_cap_count": len(city_caps),
        "ceads_city_cap_status": "applied_to_non_dac_sources" if city_caps else "not_available",
        "constraint_count": len(constraint_meta),
        "resource_constraint_count": sum(
            1
            for item in constraint_meta
            if item["constraint_type"]
            not in {
                "source_availability",
                "destination_capacity",
                "ceads_city_capture_cap",
                "product_market_capacity",
                "durable_target_lower_bound",
            }
        ),
        "binding_resource_constraint_count": 0,
    }
    rows: list[dict[str, Any]] = []
    if not result.success:
        append_constraint_usage_reports(
            year=year,
            scenario=scenario,
            durable_target_mtco2=durable_target_mtco2,
            climate_constraint=climate_constraint,
            objective_mode=objective_mode,
            result=result,
            matrix=a,
            rhs=b,
            solution=None,
            constraint_meta=constraint_meta,
        )
        for key in (
            "allocated_mtco2_per_year",
            "durable_allocated_mtco2_per_year",
            "net_avoided_allocated_mtco2e_per_year",
            "negative_net_avoided_allocated_mtco2_per_year",
            "profitable_but_climate_negative_mtco2_per_year",
            "profit_busd_per_year",
            "average_margin_usd_per_tco2",
            "factory_count",
            "required_support_busd_per_year_if_negative",
            "binding_resource_constraint_count",
        ):
            summary[key] = ""
        return summary, rows
    x = np.asarray(result.x, dtype=float)
    summary["binding_resource_constraint_count"] = append_constraint_usage_reports(
        year=year,
        scenario=scenario,
        durable_target_mtco2=durable_target_mtco2,
        climate_constraint=climate_constraint,
        objective_mode=objective_mode,
        result=result,
        matrix=a,
        rhs=b,
        solution=x,
        constraint_meta=constraint_meta,
    )
    total = float(x.sum())
    durable = 0.0
    net_avoided = 0.0
    negative_net_avoided_allocated = 0.0
    profitable_but_climate_negative = 0.0
    profit_busd = 0.0
    factory_by_category: dict[str, float] = {}
    for value, item in zip(x, variables):
        if value <= 1e-5:
            continue
        row = item["row"]
        category = item["category"]
        row_net_avoided = float(item["net_avoided_tco2e_per_tco2"])
        durable += value * item["durable"]
        net_avoided += value * row_net_avoided
        if row_net_avoided < 0:
            negative_net_avoided_allocated += value
            if item["margin"] > 0:
                profitable_but_climate_negative += value
        profit_busd += item["margin"] * value / 1000.0
        factory_by_category[category] = factory_by_category.get(category, 0.0) + value
        rows.append(
            {
                "year": year,
                "scenario": scenario.name,
                "scenario_label": scenario.label,
                "objective": objective_mode,
                "climate_constraint": climate_constraint,
                "durable_target_mtco2_per_year": "" if durable_target_mtco2 is None else durable_target_mtco2,
                "source_id": row["source_id"],
                "destination_id": row["destination_id"],
                "city_id": row["city_id"],
                "city_name": row["city_name"],
                "ceads_city_cap_mtco2_per_year": city_caps.get(str(row["city_id"]), ""),
                "category": category,
                "pathway": row["pathway"],
                "pathway_label": PATHWAY_LABELS.get(row["pathway"], row["pathway"]),
                "product": row["product"],
                "outlet_type": row.get("outlet_type", ""),
                "result_evidence_grade": row.get("result_evidence_grade", ""),
                "allocated_mtco2_per_year": value,
                "adjusted_margin_usd_per_tco2": item["margin"],
                "profit_musd_per_year": item["margin"] * value,
                "product_revenue_usd_per_tco2": f(row.get("product_revenue_usd_per_tco2")),
                "policy_revenue_usd_per_tco2": f(row.get("policy_revenue_usd_per_tco2")) * scenario.policy_multiplier,
                "capture_cost_usd_per_tco2": f(row.get("capture_cost_usd_per_tco2")),
                "capture_energy_cost_usd_per_tco2": f(row.get("capture_energy_cost_usd_per_tco2")) * scenario.capture_energy_cost_multiplier,
                "transport_cost_usd_per_tco2": f(row.get("transport_cost_usd_per_tco2")) * scenario.transport_cost_multiplier,
                "h2_kg_per_tco2": f(row.get("h2_kg_per_tco2")),
                "h2_price_usd_per_kg": f(row.get("h2_price_usd_per_kg")) * scenario.h2_price_multiplier,
                "h2_cost_usd_per_tco2": f(row.get("h2_kg_per_tco2")) * f(row.get("h2_price_usd_per_kg")) * scenario.h2_price_multiplier,
                "electricity_price_usd_per_mwh": f(row.get("electricity_price_usd_per_mwh")),
                "total_low_carbon_electricity_kwh_per_tco2": f(row.get("total_low_carbon_electricity_kwh_per_tco2")),
                "low_carbon_electricity_cost_usd_per_tco2": f(row.get("total_low_carbon_electricity_kwh_per_tco2")) * f(row.get("electricity_price_usd_per_mwh")) / 1000.0 * scenario.capture_energy_cost_multiplier,
                "durable_flag": int(bool(item["durable"])),
                "net_avoided_tco2e_per_tco2": row_net_avoided,
                "net_avoided_mtco2e_per_year": value * row_net_avoided,
                "negative_net_avoided_flag": int(row_net_avoided < 0),
                "profitable_but_climate_negative_flag": int(item["margin"] > 0 and row_net_avoided < 0),
                "target_product_price_usd_per_kg": item["target_product_price"],
                "distance_km": row["distance_km"],
            }
        )
    summary["allocated_mtco2_per_year"] = total
    summary["durable_allocated_mtco2_per_year"] = durable
    summary["net_avoided_allocated_mtco2e_per_year"] = net_avoided
    summary["negative_net_avoided_allocated_mtco2_per_year"] = negative_net_avoided_allocated
    summary["profitable_but_climate_negative_mtco2_per_year"] = profitable_but_climate_negative
    summary["profit_busd_per_year"] = profit_busd
    summary["average_margin_usd_per_tco2"] = profit_busd * 1000.0 / total if total > EPS else 0.0
    summary["factory_count"] = sum(
        int(math.ceil(value / PLANT_SIZE_MTCO2_PER_YEAR.get(category, 1.0) - EPS))
        for category, value in factory_by_category.items()
    )
    summary["required_support_busd_per_year_if_negative"] = max(0.0, -profit_busd)
    rows.sort(key=lambda item: float(item["profit_musd_per_year"]), reverse=True)
    return summary, rows[:500]


def run_lp_suite() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    prices = load_price_table()
    scenarios = scenario_by_name()
    summaries: list[dict[str, Any]] = []
    allocations: list[dict[str, Any]] = []
    for year in LP_YEARS:
        source_caps, dest_caps = load_capacities(year)
        records = read_csv(CHINA / f"china2060_{year}_profit_detail.csv")
        for scenario_name in LP_SCENARIOS:
            scenario = scenarios[scenario_name]
            for climate_constraint in ("none", "positive_net_avoided"):
                summary, rows = solve_lp(
                    year,
                    scenario,
                    records,
                    source_caps,
                    dest_caps,
                    prices,
                    climate_constraint=climate_constraint,
                )
                summaries.append(summary)
                allocations.extend(rows)
                if year == 2060:
                    for target in DURABLE_TARGETS_MTCO2:
                        summary, rows = solve_lp(
                            year,
                            scenario,
                            records,
                            source_caps,
                            dest_caps,
                            prices,
                            target,
                            climate_constraint=climate_constraint,
                        )
                        summaries.append(summary)
                        allocations.extend(rows)
    return summaries, allocations


def best_rows_by_pathway(year: int) -> list[dict[str, str]]:
    best: dict[str, dict[str, str]] = {}
    for row in read_csv(CHINA / f"china2060_{year}_profit_detail.csv"):
        pathway = row["pathway"]
        if pathway not in best or f(row["margin_usd_per_tco2"], -math.inf) > f(best[pathway]["margin_usd_per_tco2"], -math.inf):
            best[pathway] = row
    return [best[key] for key in sorted(best)]


def quantile(values: np.ndarray, q: float) -> float:
    return float(np.quantile(values, q))


def uncertainty_screen() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rng = np.random.default_rng(RANDOM_SEED)
    rows = best_rows_by_pathway(MC_YEAR)
    summary_rows: list[dict[str, Any]] = []
    driver_rows: list[dict[str, Any]] = []

    for row in rows:
        product_mult = rng.lognormal(mean=-0.5 * 0.30**2, sigma=0.30, size=MC_SAMPLES)
        policy_mult = rng.triangular(left=0.0, mode=1.0, right=1.2, size=MC_SAMPLES)
        h2_mult = rng.lognormal(mean=-0.5 * 0.35**2, sigma=0.35, size=MC_SAMPLES)
        transport_mult = rng.lognormal(mean=-0.5 * 0.25**2, sigma=0.25, size=MC_SAMPLES)
        capture_energy_mult = rng.lognormal(mean=-0.5 * 0.25**2, sigma=0.25, size=MC_SAMPLES)
        reliability_mult = rng.lognormal(mean=-0.5 * 0.35**2, sigma=0.35, size=MC_SAMPLES)
        shock_extra = rng.exponential(scale=6.0, size=MC_SAMPLES)

        pathway = row["pathway"]
        h2_delta = H2_KG_PER_TCO2.get(pathway, 0.0) * f(row["h2_price_usd_per_kg"]) * (h2_mult - 1.0)
        margins = (
            f(row["margin_usd_per_tco2"])
            + f(row["product_revenue_usd_per_tco2"]) * (product_mult - 1.0)
            + f(row["policy_revenue_usd_per_tco2"]) * (policy_mult - 1.0)
            - h2_delta
            - f(row["transport_cost_usd_per_tco2"]) * (transport_mult - 1.0)
            - f(row["capture_energy_cost_usd_per_tco2"]) * (capture_energy_mult - 1.0)
            - f(row["reliability_cost_usd_per_tco2"]) * (reliability_mult - 1.0)
            - shock_extra
        )
        summary_rows.append(
            {
                "year": MC_YEAR,
                "technology_family": row["technology_family"],
                "pathway": pathway,
                "pathway_label": PATHWAY_LABELS.get(pathway, pathway),
                "product": row["product"],
                "best_city": row["city_name"],
                "base_margin_usd_per_tco2": row["margin_usd_per_tco2"],
                "probability_positive": float(np.mean(margins > 0.0)),
                "margin_p05_usd_per_tco2": quantile(margins, 0.05),
                "margin_p50_usd_per_tco2": quantile(margins, 0.50),
                "margin_p95_usd_per_tco2": quantile(margins, 0.95),
            }
        )
        drivers = {
            "product_price": product_mult,
            "policy_credit": policy_mult,
            "h2_price": h2_mult,
            "transport_cost": transport_mult,
            "capture_energy_cost": capture_energy_mult,
            "reliability_cost": reliability_mult,
            "shock_extra": shock_extra,
        }
        ranked = []
        for name, values in drivers.items():
            corr = float(np.corrcoef(values, margins)[0, 1])
            if math.isnan(corr):
                corr = 0.0
            ranked.append((abs(corr), corr, name))
        ranked.sort(reverse=True)
        for rank, (abs_corr, corr, name) in enumerate(ranked[:4], start=1):
            driver_rows.append(
                {
                    "year": MC_YEAR,
                    "pathway": pathway,
                    "pathway_label": PATHWAY_LABELS.get(pathway, pathway),
                    "driver_rank": rank,
                    "driver": name,
                    "correlation_with_margin": corr,
                    "abs_correlation_with_margin": abs_corr,
                }
            )
    summary_rows.sort(key=lambda item: float(item["probability_positive"]), reverse=True)
    return summary_rows, driver_rows


def lp_profit_panel(lp_rows: list[dict[str, Any]], x: float, y: float, w: float, h: float) -> list[str]:
    parts = panel_label("A", "Formal LP: maximum-profit deployment", x, y)
    rows = [
        row
        for row in lp_rows
        if row["objective"] == "profit_max" and row["scenario"] in LP_SCENARIOS
        and row.get("climate_constraint", "none") == "none"
    ]
    max_capacity = max([float(row["allocated_mtco2_per_year"]) for row in rows] + [1.0])
    plot_x, plot_y = x + 55, y + 40
    plot_w, plot_h = w - 90, h - 78
    groups = [(2040, "#7d63a6"), (2060, "#2f8f83")]
    scenarios = LP_SCENARIOS
    group_w = plot_w / len(scenarios)
    bar_w = min(26.0, max(8.0, (group_w - 8.0) / 2.0))
    lookup = {(int(row["year"]), row["scenario"]): row for row in rows}
    for i, scenario in enumerate(scenarios):
        gx = plot_x + i * group_w
        for j, (year, color) in enumerate(groups):
            value = float(lookup.get((year, scenario), {}).get("allocated_mtco2_per_year", 0.0))
            bh = value / max_capacity * plot_h
            bx = gx + 22 + j * (bar_w + 4)
            parts.append(rect(bx, plot_y + plot_h - bh, bar_w, bh, color))
        parts.append(svg_text(gx + group_w / 2, plot_y + plot_h + 18, scenario.replace("_", "\n")[:18], 9, 400, "middle", "#5f6b70"))
    parts.append(line(plot_x, plot_y + plot_h, plot_x + plot_w, plot_y + plot_h, "#9aa6aa", 1))
    parts.append(svg_text(plot_x, y + h - 12, "Bars: 2040 purple, 2060 green; source, sink and product-market constraints active.", 10, 400, "start", "#5f6b70"))
    return parts


def target_panel(lp_rows: list[dict[str, Any]], x: float, y: float, w: float, h: float) -> list[str]:
    parts = panel_label("B", "Durable carbon-neutrality target feasibility", x, y)
    rows = [
        row
        for row in lp_rows
        if row["objective"] == "durable_target_min_cost"
        and row["scenario"] == "policy_supported_effort"
        and row.get("climate_constraint", "none") == "none"
    ]
    max_target = max([float(row["durable_target_mtco2_per_year"]) for row in rows] + [1.0])
    plot_x, plot_y = x + 62, y + 44
    plot_w = w - 105
    for i, row in enumerate(sorted(rows, key=lambda item: float(item["durable_target_mtco2_per_year"]))):
        yy = plot_y + i * 42
        target = float(row["durable_target_mtco2_per_year"])
        success = bool(int(row["success"]))
        allocated = f(row.get("durable_allocated_mtco2_per_year"))
        parts.append(svg_text(x + 8, yy + 16, f"{target:.0f} Mt", 10, 600, "start", "#5f6b70"))
        parts.append(rect(plot_x, yy, plot_w * target / max_target, 18, "#e8edf0"))
        color = "#2f8f83" if success else "#b94d5a"
        parts.append(rect(plot_x, yy, plot_w * min(target, allocated) / max_target, 18, color))
        label = "feasible" if success else "infeasible"
        parts.append(svg_text(plot_x + plot_w * target / max_target + 6, yy + 14, label, 10, 700, "start", color))
    parts.append(svg_text(plot_x, y + h - 14, "Result: current screened durable capacity cannot satisfy 0.5-1.0 GtCO2/yr targets.", 10, 400, "start", "#5f6b70"))
    return parts


def probability_panel(mc_rows: list[dict[str, Any]], x: float, y: float, w: float, h: float) -> list[str]:
    parts = panel_label("C", "Monte Carlo probability of positive margin", x, y)
    rows = sorted(mc_rows, key=lambda item: float(item["probability_positive"]), reverse=True)[:10]
    plot_x, plot_y = x + 128, y + 34
    row_h = (h - 58) / len(rows)
    for i, row in enumerate(rows):
        yy = plot_y + i * row_h
        probability = float(row["probability_positive"])
        parts.append(svg_text(x + 4, yy + row_h * 0.62, row["pathway_label"], 10, 500))
        parts.append(rect(plot_x, yy + 4, (w - 165) * probability, row_h - 8, "#2f8f83"))
        parts.append(rect(plot_x + (w - 165) * probability, yy + 4, (w - 165) * (1 - probability), row_h - 8, "#e8edf0"))
        parts.append(svg_text(x + w - 24, yy + row_h * 0.62, f"{probability:.0%}", 10, 700, "end"))
    return parts


def driver_panel(driver_rows: list[dict[str, Any]], x: float, y: float, w: float, h: float) -> list[str]:
    parts = panel_label("D", "Top uncertainty drivers", x, y)
    pathways = ["co2_h2_ft_saf", "mineralization", "geological_storage", "electrolysis_to_formate", "rwgs_to_co", "co2_to_methanol"]
    drivers = ["product_price", "policy_credit", "h2_price", "transport_cost", "capture_energy_cost", "reliability_cost", "shock_extra"]
    lookup = {
        (row["pathway"], row["driver"]): float(row["abs_correlation_with_margin"])
        for row in driver_rows
    }
    cell_w = (w - 145) / len(drivers)
    cell_h = (h - 58) / len(pathways)
    start_x, start_y = x + 126, y + 38
    for j, driver in enumerate(drivers):
        parts.append(svg_text(start_x + j * cell_w + cell_w / 2, y + 26, driver.replace("_", " ")[:10], 8, 600, "middle", "#5f6b70"))
    for i, pathway in enumerate(pathways):
        parts.append(svg_text(x + 4, start_y + i * cell_h + cell_h * 0.62, PATHWAY_LABELS.get(pathway, pathway), 9, 500))
        for j, driver in enumerate(drivers):
            value = lookup.get((pathway, driver), 0.0)
            intensity = min(1.0, value)
            color = f"rgb({int(240 - 178 * intensity)},{int(246 - 98 * intensity)},{int(242 - 130 * intensity)})"
            parts.append(rect(start_x + j * cell_w, start_y + i * cell_h, cell_w - 2, cell_h - 2, color, "#ffffff", 0.4))
            if value > 0.10:
                parts.append(svg_text(start_x + j * cell_w + cell_w / 2, start_y + i * cell_h + cell_h * 0.62, f"{value:.2f}", 8, 600, "middle"))
    return parts


def render_figure(lp_rows: list[dict[str, Any]], mc_rows: list[dict[str, Any]], driver_rows: list[dict[str, Any]]) -> None:
    FIG_OUT.mkdir(parents=True, exist_ok=True)
    width, height = 1420, 920
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        "<style>text{font-family:Arial,Helvetica,sans-serif;white-space:pre;} .title{font-size:25px;font-weight:700;}</style>",
        rect(0, 0, width, height, "#ffffff"),
        '<text x="40" y="44" class="title">Formal deployment optimization and uncertainty screen</text>',
        svg_text(40, 68, "LP separates profit maximization from durable carbon-neutrality targets; Monte Carlo tests whether best routes survive uncertainty.", 13, 400, "start", "#5f6b70"),
    ]
    parts.extend(lp_profit_panel(lp_rows, 40, 105, 650, 320))
    parts.extend(target_panel(lp_rows, 730, 105, 620, 320))
    parts.extend(probability_panel(mc_rows, 40, 475, 610, 340))
    parts.extend(driver_panel(driver_rows, 690, 475, 670, 340))
    parts.append(svg_text(40, 860, "Reviewer-facing conclusion: profitable managed CO2 and durable carbon-neutrality capacity are not the same optimization problem.", 13, 700))
    parts.append("</svg>")
    (FIG_OUT / "figure8_optimization_uncertainty_composite.svg").write_text("\n".join(parts), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    lp_rows, lp_allocations = run_lp_suite()
    mc_rows, driver_rows = uncertainty_screen()
    write_csv(OUT / "lp_deployment_summary.csv", lp_rows)
    write_csv(OUT / "lp_top_allocations.csv", lp_allocations)
    write_csv(OUT / "lp_constraint_binding_report.csv", CONSTRAINT_REPORTS)
    write_csv(
        OUT / "h2_binding_constraint_report.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "regional_green_h2_supply"],
    )
    write_csv(
        OUT / "regional_h2_balance.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "regional_green_h2_supply"],
    )
    write_csv(
        OUT / "storage_constraint_binding_report.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "storage_basin_annual_injection"],
    )
    write_csv(
        OUT / "regional_power_constraint_report.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "regional_low_carbon_power"],
    )
    write_csv(
        OUT / "regional_water_constraint_report.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "regional_water"],
    )
    write_csv(
        OUT / "transport_corridor_constraint_report.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "transport_corridor_capacity"],
    )
    write_csv(
        OUT / "product_market_capacity_constraint_report.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "product_market_capacity"],
    )
    write_csv(
        OUT / "saf_offtake_constraint_report.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "saf_certified_offtake_capacity"],
    )
    write_csv(
        OUT / "saf_refinery_constraint_report.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "saf_refinery_integration_capacity"],
    )
    write_csv(
        OUT / "mineral_feedstock_constraint_report.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "mineral_feedstock_availability"],
    )
    write_csv(
        OUT / "mineral_material_market_constraint_report.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "mineral_construction_market_capacity"],
    )
    write_csv(
        OUT / "storage_well_drilling_constraint_report.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "storage_well_drilling_capacity"],
    )
    write_csv(
        OUT / "storage_pressure_constraint_report.csv",
        [row for row in CONSTRAINT_REPORTS if row["constraint_type"] == "storage_pressure_risk_budget"],
    )
    write_csv(OUT / "uncertainty_positive_probability.csv", mc_rows)
    write_csv(OUT / "uncertainty_driver_rank.csv", driver_rows)
    render_figure(lp_rows, mc_rows, driver_rows)
    print(f"Wrote LP and uncertainty outputs to {OUT}")
    print(f"Wrote Figure 8 to {FIG_OUT / 'figure8_optimization_uncertainty_composite.svg'}")


if __name__ == "__main__":
    main()
