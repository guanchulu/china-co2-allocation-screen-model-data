"""Build annual 2030-2060 optimistic-proxy input tables.

The optimistic proxy is an upper-bound sensitivity, not a forecast. This script
writes annual model inputs before any figure or post-processing step uses them.
It also mirrors the annual tables to the older ``china2060_optimistic`` names so
existing downstream model code can consume the annualized inputs.
"""

from __future__ import annotations

import csv
import math
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "scripts"
SRC = ROOT / "src"
for path in (SCRIPT_DIR, SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from build_china2060_optimistic_inputs import (  # noqa: E402
    CDR_FYI_URL,
    DUAL_CARBON_URL,
    EFFORTS,
    EIA_JET_URL,
    IRENA_H2_URL,
    LEARNING,
    PRICE_CURVES,
    PRODUCT_BASE,
    SAF_EKEROSENE_URL,
)
from co2alloc.hourly import load_hourly_profiles  # noqa: E402
from co2alloc.realdata import build_real_inputs  # noqa: E402
from co2alloc.spatial import load_destinations  # noqa: E402
from run_china2060_optimistic_profitability import (  # noqa: E402
    EXTRA_SOURCES,
    INPUT_DIR,
    SOURCE_CALIBRATION,
    optimistic_destinations,
)
from temporal_scenario import scale_destinations_for_year  # noqa: E402


DATA = ROOT / "data"
PROCESSED = DATA / "processed"
YEARS = list(range(2030, 2061))
ANCHOR_YEARS = sorted(EFFORTS)


SCENARIO_NAME = "optimistic_proxy"
SCENARIO_TYPE = "upper_bound_sensitivity"
ASSUMPTION_LEVEL = "proxy_not_observed"


PRICE_ELASTICITY = {
    "none": 0.0,
    "carbonate_product": 0.65,
    "carbon_monoxide": 0.45,
    "methanol": 0.35,
    "formic_acid_equivalent": 0.55,
    "ethylene": 0.25,
    "methane": 0.30,
    "sustainable_aviation_fuel": 0.25,
}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def f(value: Any, default: float = 0.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bracket(year: int, anchors: list[int] | None = None) -> tuple[int, int, float]:
    anchors = anchors or ANCHOR_YEARS
    if year <= anchors[0]:
        return anchors[0], anchors[0], 0.0
    if year >= anchors[-1]:
        return anchors[-1], anchors[-1], 0.0
    for y0, y1 in zip(anchors, anchors[1:]):
        if y0 <= year <= y1:
            return y0, y1, (year - y0) / (y1 - y0)
    return anchors[-1], anchors[-1], 0.0


def lerp(v0: float, v1: float, t: float) -> float:
    return v0 + (v1 - v0) * t


def smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def effort_for_year(year: int) -> dict[str, Any]:
    y0, y1, t = bracket(year)
    row = {"year": year}
    for key in EFFORTS[y0]:
        row[key] = lerp(float(EFFORTS[y0][key]), float(EFFORTS[y1][key]), t)
    return row


def price_triplet(product: str, year: int) -> tuple[float, float, float]:
    anchors = sorted(PRICE_CURVES[product])
    y0, y1, t = bracket(year, anchors)
    values0 = PRICE_CURVES[product][y0]
    values1 = PRICE_CURVES[product][y1]
    low, base, high = tuple(lerp(float(values0[i]), float(values1[i]), t) for i in range(3))
    decay = premium_decay_factor(product, year)
    if product in {"sustainable_aviation_fuel", "formic_acid_equivalent", "ethylene", "carbon_monoxide"}:
        base = low + (base - low) * decay
        high = low + (high - low) * decay
    return low, base, high


def premium_decay_factor(product: str, year: int) -> float:
    t = (year - 2030) / 30.0
    if product == "sustainable_aviation_fuel":
        return 1.00 - 0.32 * smoothstep(t)
    if product in {"formic_acid_equivalent", "ethylene", "carbon_monoxide"}:
        return 1.00 - 0.15 * smoothstep(t)
    if product in {"methanol", "methane"}:
        return 1.00 - 0.08 * smoothstep(t)
    return 1.0


def market_saturation_fraction(product: str, year: int) -> float:
    t = (year - 2030) / 30.0
    if product == "none":
        return 0.0
    if product == "sustainable_aviation_fuel":
        return 0.12 + 0.83 * smoothstep(t)
    if product == "carbonate_product":
        return 0.62 + 0.53 * smoothstep(t)
    if product in {"formic_acid_equivalent", "ethylene", "carbon_monoxide"}:
        return 0.50 + 0.52 * smoothstep(t)
    return 0.72 + 0.28 * smoothstep(t)


def product_capacity_t_per_year(product: str, year: int) -> int:
    base = int(PRODUCT_BASE[product]["volume"])
    if base <= 0:
        return 0
    return int(round(base * market_saturation_fraction(product, year)))


def build_effort_table() -> None:
    rows = []
    for year in YEARS:
        rows.append(
            {
                **effort_for_year(year),
                "available_green_h2_mt_per_year": round(2.0 + 58.0 * smoothstep((year - 2030) / 30.0), 3),
                "available_low_carbon_power_twh_per_year": round(280.0 + 3120.0 * smoothstep((year - 2030) / 30.0), 3),
                "storage_injection_capacity_mtco2_per_year": round(30.0 + 720.0 * smoothstep((year - 2030) / 30.0), 3),
                "storage_wellfield_ramp_limit_mtco2_per_year": round(20.0 + 580.0 * smoothstep((year - 2030) / 30.0), 3),
                "scenario_name": SCENARIO_NAME,
                "scenario_type": SCENARIO_TYPE,
                "assumption_level": ASSUMPTION_LEVEL,
                "evidence_basis": (
                    "Annual interpolation of dual-carbon optimistic-proxy anchor values; "
                    "upper-bound sensitivity, not measured forecast."
                ),
                "source_url": f"{DUAL_CARBON_URL}; {IRENA_H2_URL}; {CDR_FYI_URL}; {SAF_EKEROSENE_URL}",
            }
        )
    write_csv(DATA / "china2060_optimistic_effort_scenario.csv", rows)
    write_csv(DATA / "optimistic_proxy_effort_scenario_annual_2030_2060.csv", rows)


def build_product_prices() -> None:
    rows = []
    for year in YEARS:
        for product, meta in PRODUCT_BASE.items():
            low, base, high = price_triplet(product, year)
            volume = product_capacity_t_per_year(product, year)
            rows.append(
                {
                    "year": year,
                    "run_year": year,
                    "scenario_name": SCENARIO_NAME,
                    "scenario_type": SCENARIO_TYPE,
                    "assumption_level": ASSUMPTION_LEVEL,
                    "region": "all",
                    "product": product,
                    "grade": meta["grade"],
                    "market_type": meta["market"],
                    "price_low_usd_per_kg": round(low, 5),
                    "price_base_usd_per_kg": round(base, 5),
                    "price_high_usd_per_kg": round(high, 5),
                    "price_distribution": "annual_interpolated_triangular",
                    "price_driver": "optimistic_proxy_with_premium_decay",
                    "volume_limit_t_per_year": volume,
                    "maximum_addressable_market": volume,
                    "market_saturation_fraction": round(market_saturation_fraction(product, year), 4),
                    "premium_decay_factor": round(premium_decay_factor(product, year), 4),
                    "price_elasticity": PRICE_ELASTICITY[product],
                    "source": "annual_optimistic_proxy",
                    "notes": "Annual upper-bound sensitivity; replace with audited regional market series before investment use.",
                    "evidence_grade": "C_scenario" if product != "none" else "none",
                    "source_url": f"{EIA_JET_URL}; {SAF_EKEROSENE_URL}",
                }
            )
    write_csv(DATA / "product_prices_optimistic_proxy.csv", rows)
    write_csv(DATA / "product_prices_china2060_optimistic.csv", rows)


def build_policy_rules() -> None:
    rows = []
    cases = []
    for year in YEARS:
        effort = effort_for_year(year)
        t = (year - 2030) / 30.0
        saf_premium = 0.55 + 1.65 * smoothstep(t)
        clean_fuel_credit = 0.16 + 0.55 * smoothstep(t)
        eligibility = min(0.88, 0.48 + 0.38 * smoothstep(t))
        main = {
            "policy_id": f"optimistic_proxy_non_stackable_{year}",
            "jurisdiction": "China/export",
            "target_market": "china",
            "product": "sustainable_aviation_fuel",
            "pathway": "all",
            "start_year": year,
            "end_year": year,
            "credit_usd_per_tco2_avoided": 0.0,
            "durable_credit_usd_per_tco2": 0.0,
            "carbon_tax_usd_per_tco2": 0.0,
            "saf_premium_usd_per_kg": round(saf_premium, 5),
            "clean_fuel_credit_usd_per_kg": round(clean_fuel_credit, 5),
            "eligibility_fraction": round(eligibility, 5),
            "stacking_allowed": "false",
            "certificate_transfer_allowed": "true",
            "policy_case": "non_stackable_policy",
            "scenario_name": SCENARIO_NAME,
            "scenario_type": SCENARIO_TYPE,
            "assumption_level": ASSUMPTION_LEVEL,
            "notes": "Main annual policy case; product-specific SAF premium is not stacked with durable-removal credit.",
        }
        rows.append(main)
        cases.extend(
            [
                {**main, "policy_case": "china_policy_only", "saf_premium_usd_per_kg": 0.0, "clean_fuel_credit_usd_per_kg": 0.0, "credit_usd_per_tco2_avoided": round(effort["carbon_price_usd_per_tco2"], 5)},
                {**main, "policy_case": "global_voluntary_only", "saf_premium_usd_per_kg": 0.0, "clean_fuel_credit_usd_per_kg": 0.0, "durable_credit_usd_per_tco2": round(effort["durable_removal_credit_usd_per_tco2"], 5)},
                {**main, "policy_case": "export_market_saf"},
                {**main, "policy_case": "stackable_policy_sensitivity", "stacking_allowed": "true", "credit_usd_per_tco2_avoided": round(effort["carbon_price_usd_per_tco2"], 5), "durable_credit_usd_per_tco2": round(effort["durable_removal_credit_usd_per_tco2"], 5)},
            ]
        )
    write_csv(DATA / "policy_eligibility_rules_optimistic_proxy.csv", rows)
    write_csv(DATA / "policy_eligibility_rules_china2060_optimistic.csv", rows)
    write_csv(DATA / "policy_eligibility_cases_optimistic_proxy.csv", cases)


def learning_for(selector: str, year: int) -> tuple[float, float, float]:
    anchor = {year_key: LEARNING[year_key][selector] for year_key in LEARNING if selector in LEARNING[year_key]}
    years = sorted(anchor)
    y0, y1, t = bracket(year, years)
    return tuple(lerp(anchor[y0][idx], anchor[y1][idx], t) for idx in range(3))


def build_learning_rows() -> None:
    selectors = sorted({selector for value in LEARNING.values() for selector in value})
    rows = []
    for year in YEARS:
        for selector in selectors:
            capex, fixed, variable = learning_for(selector, year)
            rows.append(
                {
                    "year": year,
                    "run_year": year,
                    "scenario_name": SCENARIO_NAME,
                    "scenario_type": SCENARIO_TYPE,
                    "assumption_level": ASSUMPTION_LEVEL,
                    "selector_type": "all" if selector == "all" else "technology_family",
                    "selector": selector,
                    "capex_multiplier": round(capex, 5),
                    "fixed_opex_multiplier": round(fixed, 5),
                    "variable_opex_multiplier": round(variable, 5),
                    "notes": "Annual interpolated learning curve with route-specific upper-bound sensitivity.",
                }
            )
    write_csv(DATA / "technology_scenarios_optimistic_proxy.csv", rows)
    write_csv(DATA / "technology_scenarios_china2060_optimistic.csv", rows)


def reliability_targets() -> dict[str, dict[int, tuple[float, float, float, float, float]]]:
    return {
        "electrolysis_to_co": {2040: (0.84, 12000, 0.16, 0.018, 0.22), 2050: (0.88, 30000, 0.10, 0.010, 0.16), 2060: (0.90, 50000, 0.08, 0.007, 0.12)},
        "electrolysis_to_formate": {2040: (0.86, 20000, 0.14, 0.012, 0.20), 2050: (0.90, 40000, 0.09, 0.008, 0.14), 2060: (0.92, 60000, 0.07, 0.006, 0.11)},
        "electrolysis_to_ethylene": {2040: (0.76, 6000, 0.25, 0.030, 0.34), 2050: (0.82, 16000, 0.18, 0.020, 0.25), 2060: (0.86, 30000, 0.13, 0.014, 0.20)},
        "photocatalytic_to_co": {2040: (0.68, 0, 0.30, 0.045, 0.42), 2050: (0.76, 0, 0.22, 0.028, 0.30), 2060: (0.82, 0, 0.16, 0.020, 0.24)},
        "photoelectrochemical_to_formate": {2040: (0.70, 0, 0.28, 0.040, 0.40), 2050: (0.78, 0, 0.20, 0.026, 0.29), 2060: (0.84, 0, 0.15, 0.018, 0.23)},
    }


def build_reliability_rows() -> None:
    base_rows = read_csv(DATA / "technology_reliability_evidence_upgraded.csv")
    target_map = reliability_targets()
    rows = []
    for base in base_rows:
        pathway = base["pathway"]
        anchors: dict[int, tuple[float, float, float, float, float]] = {
            2030: (
                f(base.get("availability_fraction"), 0.9),
                f(base.get("stack_lifetime_hours"), 0.0),
                f(base.get("replacement_cost_fraction"), 0.0),
                f(base.get("performance_degradation_per_year"), 0.0),
                f(base.get("contingency_fraction"), 0.0),
            )
        }
        anchors.update(target_map.get(pathway, {}))
        years = sorted(anchors)
        for year in YEARS:
            y0, y1, t = bracket(year, years)
            values = tuple(lerp(anchors[y0][idx], anchors[y1][idx], t) for idx in range(5))
            row = dict(base)
            row.update(
                {
                    "year": year,
                    "run_year": year,
                    "scenario_name": SCENARIO_NAME,
                    "scenario_type": SCENARIO_TYPE,
                    "assumption_level": ASSUMPTION_LEVEL,
                    "availability_fraction": round(values[0], 5),
                    "stack_lifetime_hours": round(values[1], 3),
                    "replacement_cost_fraction": round(values[2], 5),
                    "performance_degradation_per_year": round(values[3], 5),
                    "contingency_fraction": round(values[4], 5),
                    "evidence_grade": row.get("evidence_grade", "C") if year == 2030 else "D_scenario_target",
                    "notes": "Annual reliability interpolation; future values remain scenario targets, not observed deployment evidence.",
                }
            )
            rows.append(row)
    write_csv(DATA / "technology_reliability_optimistic_proxy.csv", rows)
    write_csv(DATA / "technology_reliability_china2060_optimistic.csv", rows)


def build_finance_rows() -> None:
    base_rows = [row for row in read_csv(DATA / "finance_assumptions.csv") if int(float(row.get("year", 2030))) == 2030]
    rows = []
    for base in base_rows:
        family = base.get("technology_family", "all")
        for year in YEARS:
            t = smoothstep((year - 2030) / 30.0)
            row = dict(base)
            wacc = f(base.get("wacc_base"), 0.09)
            merchant = f(base.get("merchant_risk_premium"), 0.02)
            policy = f(base.get("policy_risk_premium"), 0.02)
            learning_strength = 0.12 if family in {"storage", "mineralization"} else 0.22 if family == "thermochemical" else 0.32
            row.update(
                {
                    "year": year,
                    "run_year": year,
                    "scenario_name": SCENARIO_NAME,
                    "scenario_type": SCENARIO_TYPE,
                    "assumption_level": ASSUMPTION_LEVEL,
                    "wacc_base": round(max(0.045, wacc * (1.0 - learning_strength * t)), 5),
                    "merchant_risk_premium": round(max(0.002, merchant * (1.0 - 0.45 * t)), 5),
                    "policy_risk_premium": round(max(0.003, policy * (1.0 - 0.35 * t)), 5),
                    "notes": "Annual optimistic proxy financing curve; not a project-specific capital-market quote.",
                }
            )
            rows.append(row)
    write_csv(DATA / "finance_assumptions_optimistic_proxy.csv", rows)


def ensure_real_inputs() -> None:
    build_real_inputs(
        data_dir=DATA,
        out_dir=INPUT_DIR,
        source_year=2024,
        top_sources=300,
        capture_rate=0.90,
        exchange_rate_cny_per_usd=7.2,
        storage_horizon_years=20,
        source_calibration_path=SOURCE_CALIBRATION,
        extra_sources_path=EXTRA_SOURCES,
    )


def serialize_destination(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    if isinstance(out.get("allowed_pathways"), tuple):
        out["allowed_pathways"] = ";".join(out["allowed_pathways"])
    return out


def build_spatial_destination_files() -> None:
    ensure_real_inputs()
    base_destinations = load_destinations(INPUT_DIR / "spatial_destinations_real.csv")
    for year in YEARS:
        destinations = optimistic_destinations(base_destinations, effort_for_year(year))
        destinations = scale_destinations_for_year(destinations, year)
        rows = []
        for destination in destinations:
            row = serialize_destination(asdict(destination))
            row.update(
                {
                    "run_year": year,
                    "scenario_name": SCENARIO_NAME,
                    "scenario_type": SCENARIO_TYPE,
                    "assumption_level": ASSUMPTION_LEVEL,
                }
            )
            rows.append(row)
        write_csv(DATA / f"spatial_destinations_optimistic_proxy_{year}.csv", rows)


def build_hourly_profile_files() -> None:
    ensure_real_inputs()
    base_profiles = load_hourly_profiles(INPUT_DIR / "hourly_energy_profiles_real.csv")
    for year in YEARS:
        effort = effort_for_year(year)
        rows: list[dict[str, Any]] = []
        for profile_id, points in base_profiles.items():
            avg_price = sum(point.price_usd_per_mwh for point in points) / len(points)
            avg_emissions = sum(point.emissions_kgco2e_per_mwh for point in points) / len(points)
            for point in points:
                price_shape = point.price_usd_per_mwh / avg_price if avg_price > 0 else 1.0
                emission_shape = point.emissions_kgco2e_per_mwh / avg_emissions if avg_emissions > 0 else 1.0
                rows.append(
                    {
                        "profile_id": profile_id,
                        "hour": point.hour,
                        "price_usd_per_mwh": round(max(0.1, effort["electricity_price_usd_per_mwh"] * min(1.85, max(0.45, price_shape))), 5),
                        "emissions_kgco2e_per_mwh": round(max(0.0, effort["grid_emissions_kgco2e_per_mwh"] * min(2.00, max(0.20, emission_shape))), 5),
                        "run_year": year,
                        "scenario_name": SCENARIO_NAME,
                        "scenario_type": SCENARIO_TYPE,
                        "assumption_level": ASSUMPTION_LEVEL,
                        "marginal_electricity_case": "marginal_proxy",
                        "hourly_profile_method": "annual_shape_preserving_proxy_not_dispatch_model",
                    }
                )
        write_csv(DATA / f"hourly_energy_profiles_optimistic_proxy_{year}.csv", rows)


def build_electricity_profile_cases() -> None:
    rows = []
    for year in YEARS:
        effort = effort_for_year(year)
        for case, price_mult, emissions_mult, label in [
            ("average_grid", 1.00, 1.00, "average annual grid proxy"),
            ("low_carbon_contract", 1.08, 0.35, "contracted low-carbon procurement proxy"),
            ("marginal_proxy", 0.92, 1.18, "screening marginal proxy"),
            ("high_renewable_curtailment", 0.62, 0.12, "curtailment-rich flexible operation proxy"),
        ]:
            rows.append(
                {
                    "year": year,
                    "electricity_profile_case": case,
                    "electricity_price_usd_per_mwh": round(effort["electricity_price_usd_per_mwh"] * price_mult, 4),
                    "grid_emissions_kgco2e_per_mwh": round(effort["grid_emissions_kgco2e_per_mwh"] * emissions_mult, 4),
                    "description": label,
                    "scenario_name": SCENARIO_NAME,
                    "scenario_type": SCENARIO_TYPE,
                    "assumption_level": ASSUMPTION_LEVEL,
                }
            )
    write_csv(DATA / "marginal_electricity_profile_cases_optimistic_proxy.csv", rows)


def build_source_notes() -> None:
    rows = [
        {
            "source_id": "annual_optimistic_proxy_caveat",
            "claim": (
                "The optimistic proxy case is reported annually from 2030 to 2060 and represents an upper-bound "
                "sensitivity for uncertain future inputs. It does not replace measured market prices, project-specific "
                "CAPEX/OPEX, dispatch-modeled marginal electricity, or numerical reservoir simulations."
            ),
            "model_use": "required manuscript caveat and audit guardrail",
            "scenario_name": SCENARIO_NAME,
            "scenario_type": SCENARIO_TYPE,
            "assumption_level": ASSUMPTION_LEVEL,
        },
    ]
    write_csv(PROCESSED / "policy" / "annual_optimistic_proxy_source_notes.csv", rows)


def main() -> None:
    build_effort_table()
    build_product_prices()
    build_policy_rules()
    build_learning_rows()
    build_reliability_rows()
    build_finance_rows()
    build_spatial_destination_files()
    build_hourly_profile_files()
    build_electricity_profile_cases()
    build_source_notes()
    print("Wrote annual optimistic-proxy inputs for 2030-2060.")


if __name__ == "__main__":
    main()
