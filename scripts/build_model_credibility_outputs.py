"""Build reviewer-facing credibility outputs for the dynamic CO2 model.

The files generated here are not decorative appendices. They translate model
inputs, LP constraints, selected allocations, and evidence grades into explicit
tables that can be cited from the manuscript, SI, and main figures.
"""

from __future__ import annotations

import csv
import hashlib
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CHINA = ROOT / "output" / "china2060_optimistic_profitability"
OPT = ROOT / "output" / "china2060_deployment_optimization"
FRONTIER = ROOT / "output" / "china2060_frontier_upgrade"
STRESS = ROOT / "output" / "china2060_market_stress"
REG = ROOT / "output" / "final_multiscenario_regression"
OUT = ROOT / "output" / "model_credibility_upgrade"
DOCS = ROOT / "docs" / "release_20260530" / "model_generated_docs"

YEARS = [2030, 2035, 2040, 2045, 2050, 2055, 2060]
EPS = 1e-9
RUN_ID = f"model_credibility_upgrade_{datetime.now().strftime('%Y%m%d%H%M%S')}"
GENERATED_AT = datetime.now().isoformat(timespec="seconds")
SOURCE_LP_SUMMARY = OPT / "lp_deployment_summary.csv"
SOURCE_LP_ALLOCATIONS = OPT / "lp_top_allocations.csv"
SOURCE_FINAL_MATRIX = REG / "final_scenario_matrix.csv"

PRODUCT_ELASTICITY = {
    "sustainable_aviation_fuel": 0.25,
    "methanol": 0.35,
    "methane": 0.30,
    "carbon_monoxide": 0.45,
    "formic_acid_equivalent": 0.55,
    "ethylene": 0.25,
    "carbonate_product": 0.65,
}

GRADE_BY_FAMILY = {
    "storage": ("B", "Public storage/injectivity inputs with reduced-order pressure and wellfield screening."),
    "mineralization": ("B", "Public construction-material logic with proxy regional market and standards assumptions."),
    "thermochemical": ("C", "Thermochemical fuels and chemicals use reduced-order process and market assumptions."),
    "electrochemical": ("C", "Electrochemical routes rely on product prices, lifetime, and separation proxies."),
    "photochemical": ("D", "Photochemical routes remain exploratory and are treated as sensitivity evidence."),
    "eor": ("C", "EOR is oilfield-constrained private value; durable climate accounting is an overlay."),
    "dac": ("C", "DAC is retained as fallback removal, not cheap feedstock; future cost is scenario-based."),
    "other": ("D", "Exploratory or insufficiently audited route family."),
}

PATHWAY_CATEGORY = {
    "geological_storage": "geological_storage",
    "mineralization": "mineral_products",
    "co2_h2_ft_saf": "synthetic_fuels",
    "co2_methanol_to_jet_saf": "synthetic_fuels",
    "rwgs_to_co": "chemicals",
    "co2_to_methanol": "chemicals",
    "co2_to_methane": "chemicals",
    "electrolysis_to_formate": "chemicals",
    "electrolysis_to_co": "chemicals",
    "electrolysis_to_ethylene": "chemicals",
    "photoelectrochemical_to_formate": "chemicals",
    "photocatalytic_to_co": "chemicals",
}


def f(value: Any, default: float = 0.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def hash_file(path: Path) -> str:
    if not path.exists():
        return ""
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def source_metadata() -> dict[str, str]:
    return {
        "run_id": RUN_ID,
        "generated_at": GENERATED_AT,
        "source_lp_summary_hash": hash_file(SOURCE_LP_SUMMARY),
        "source_lp_allocations_hash": hash_file(SOURCE_LP_ALLOCATIONS),
        "source_final_matrix_hash": hash_file(SOURCE_FINAL_MATRIX),
    }


def stamped_rows(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    meta = source_metadata()
    stamped: list[dict[str, Any]] = []
    for row in rows:
        merged = dict(row)
        for key, value in meta.items():
            merged.setdefault(key, value)
        stamped.append(merged)
    return stamped


def write_csv(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = stamped_rows(rows)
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


def write_stream_csv(path: Path, rows: Iterable[dict[str, Any]], fieldnames: list[str]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            count += 1
    return count


def iter_profit_rows() -> Iterable[dict[str, str]]:
    for year in YEARS:
        path = CHINA / f"china2060_{year}_profit_detail.csv"
        with path.open(newline="", encoding="utf-8-sig") as handle:
            yield from csv.DictReader(handle)


def row_key(row: dict[str, str]) -> tuple[str, str, str, str, str]:
    return (
        str(row.get("year", "")),
        str(row.get("source_id", "")),
        str(row.get("destination_id", "")),
        str(row.get("pathway", "")),
        str(row.get("product", "")),
    )


def route_category(pathway: str) -> str:
    return PATHWAY_CATEGORY.get(pathway, "other")


def build_profit_lookup() -> dict[tuple[str, str, str, str, str], dict[str, str]]:
    lookup: dict[tuple[str, str, str, str, str], dict[str, str]] = {}
    for row in iter_profit_rows():
        key = row_key(row)
        if key not in lookup:
            lookup[key] = row
    return lookup


def carbon_fate_rows() -> Iterable[dict[str, Any]]:
    for row in iter_profit_rows():
        captured = 1.0
        product_embodied = f(row.get("co2_utilized_kg_per_tco2")) / 1000.0
        eol = f(row.get("co2_end_of_life_release_kg_per_tco2")) / 1000.0
        durable = f(row.get("net_durable_retained_kgco2e_per_tco2")) / 1000.0
        induced = f(row.get("induced_emissions_kgco2e_per_tco2")) / 1000.0
        gross_avoided = f(row.get("displaced_emissions_kgco2e_per_tco2")) / 1000.0
        yield {
            "year": row["year"],
            "scenario": "policy_supported_effort",
            "source_id": row["source_id"],
            "destination_id": row["destination_id"],
            "city_id": row["city_id"],
            "city_name": row["city_name"],
            "pathway": row["pathway"],
            "product": row["product"],
            "outlet_type": row.get("outlet_type", ""),
            "result_evidence_grade": row.get("result_evidence_grade", ""),
            "deployable_mtco2_per_year": row.get("deployable_mtco2_per_year", ""),
            "captured_co2_t": captured,
            "managed_co2_t": captured,
            "product_embodied_co2_t": product_embodied,
            "end_of_life_released_co2_t": eol,
            "durable_retained_co2_t": durable,
            "recycled_carbon_t": max(0.0, product_embodied - durable),
            "gross_avoided_co2e_t": gross_avoided,
            "induced_emissions_co2e_t": induced,
            "net_avoided_co2e_t": f(row.get("adjusted_net_avoided_tco2e_per_tco2")),
            "removal_creditable_co2_t": durable if int(f(row.get("mrv_eligible_flag"))) == 1 else 0.0,
            "profit_usd_per_tco2": row.get("margin_usd_per_tco2", ""),
            "product_revenue_usd_per_tco2": row.get("product_revenue_usd_per_tco2", ""),
            "policy_revenue_usd_per_tco2": row.get("policy_revenue_usd_per_tco2", ""),
            "carbon_residence_years": row.get("carbon_residence_years", ""),
            "release_timing_class": row.get("co2_release_timing_class", ""),
        }


def selected_product_use(profit_lookup: dict[tuple[str, str, str, str, str], dict[str, str]]) -> dict[tuple[int, str, str, str], float]:
    out: dict[tuple[int, str, str, str], float] = defaultdict(float)
    for row in read_csv(OPT / "lp_top_allocations.csv"):
        if row.get("scenario") != "policy_supported_effort":
            continue
        if row.get("climate_constraint") != "positive_net_avoided":
            continue
        if row.get("durable_target_mtco2_per_year"):
            continue
        product = row.get("product", "none")
        if product == "none":
            continue
        profit = profit_lookup.get(row_key(row))
        if not profit:
            continue
        product_mt = f(row.get("allocated_mtco2_per_year")) * f(profit.get("marketable_product_kg_per_tco2")) / 1000.0
        out[(int(row["year"]), row.get("category", ""), row["pathway"], product)] += product_mt
    return out


def product_market_audit_rows(profit_lookup: dict[tuple[str, str, str, str, str], dict[str, str]]) -> list[dict[str, Any]]:
    selected = selected_product_use(profit_lookup)
    representative: dict[tuple[int, str, str, str], dict[str, str]] = {}
    for row in profit_lookup.values():
        product = row.get("product", "none")
        if product == "none":
            continue
        key = (int(row["year"]), route_category(row["pathway"]), row["pathway"], product)
        current = representative.get(key)
        if current is None or f(row.get("marketable_product_kg_per_tco2")) > f(current.get("marketable_product_kg_per_tco2")):
            representative[key] = row
    rows = []
    for key, row in sorted(representative.items()):
        year, family, pathway, product = key
        market_t = f(row.get("product_market_volume_t_per_year"))
        market_mt = market_t / 1_000_000.0
        yield_kg = f(row.get("marketable_product_kg_per_tco2"))
        yield_t_product_per_tco2 = yield_kg / 1000.0
        co2_capacity = market_t / yield_t_product_per_tco2 / 1_000_000.0 if yield_t_product_per_tco2 > EPS else math.inf
        selected_mt = selected.get((year, family, pathway, product), 0.0)
        rows.append(
            {
                "year": year,
                "technology_family": family,
                "pathway": pathway,
                "product": product,
                "product_market_size_mt_product_per_year": market_mt,
                "marketable_product_kg_per_tco2": yield_kg,
                "marketable_product_t_per_tco2": yield_t_product_per_tco2,
                "implied_co2_capacity_mtco2_per_year": co2_capacity,
                "selected_product_mt_per_year": selected_mt,
                "saturation_fraction": selected_mt / market_mt if market_mt > EPS else 0.0,
                "base_price_usd_per_kg": row.get("product_price_base_usd_per_kg", row.get("product_price_usd_per_kg", "")),
                "capacity_basis": row.get("product_market_capacity_basis", ""),
                "evidence_grade": "B" if product in {"methanol", "sustainable_aviation_fuel"} else "C",
            }
        )
    return rows


def product_capacity_unit_handcheck_rows(audit_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    market_t = 80_000_000.0
    yield_kg = 162.678
    expected = market_t / (yield_kg / 1000.0) / 1_000_000.0
    formula_pass = 490.0 <= expected <= 493.5
    saf_rows = [
        row for row in audit_rows
        if row.get("product") == "sustainable_aviation_fuel"
        and int(f(row.get("year"))) == 2060
    ]
    closest = min(
        saf_rows,
        key=lambda row: abs(f(row.get("product_market_size_mt_product_per_year")) - 80.0),
        default={},
    )
    reported = f(closest.get("implied_co2_capacity_mtco2_per_year"))
    market_mt = f(closest.get("product_market_size_mt_product_per_year"))
    route_yield = f(closest.get("marketable_product_kg_per_tco2"))
    reported_expected = market_mt / (route_yield / 1000.0) if route_yield > EPS else math.nan
    reported_pass = (
        math.isfinite(reported)
        and math.isfinite(reported_expected)
        and abs(reported - reported_expected) <= max(1e-6, abs(reported_expected) * 1e-6)
        and reported > 100.0
    )
    return [
        {
            "check": "fixed_reference_saf_unit_handcheck",
            "market_mt_product_per_year": 80.0,
            "yield_kg_product_per_tco2": yield_kg,
            "expected_mtco2_per_year": expected,
            "reported_mtco2_per_year": "",
            "pass": int(formula_pass),
            "interpretation": "80 Mt product divided by 0.162678 t product per tCO2 is about 491.8 MtCO2, not 0.492.",
        },
        {
            "check": "model_saf_capacity_table_handcheck",
            "market_mt_product_per_year": market_mt,
            "yield_kg_product_per_tco2": route_yield,
            "expected_mtco2_per_year": reported_expected,
            "reported_mtco2_per_year": reported,
            "pass": int(reported_pass),
            "interpretation": "Product-market audit uses t product per tCO2, not kg/t directly.",
        },
    ]


def outlet_type_ledger_rows() -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, str], dict[str, float]] = defaultdict(lambda: {"route_count": 0.0, "best_margin": -math.inf})
    for row in iter_profit_rows():
        key = (
            row.get("year", ""),
            row.get("outlet_type", "unclassified"),
            row.get("pathway", ""),
            row.get("result_evidence_grade", ""),
        )
        grouped[key]["route_count"] += 1.0
        grouped[key]["best_margin"] = max(grouped[key]["best_margin"], f(row.get("margin_usd_per_tco2"), -math.inf))
    return [
        {
            "year": year,
            "outlet_type": outlet_type,
            "pathway": pathway,
            "result_evidence_grade": grade,
            "candidate_count": int(values["route_count"]),
            "best_margin_usd_per_tco2": values["best_margin"] if math.isfinite(values["best_margin"]) else "",
        }
        for (year, outlet_type, pathway, grade), values in sorted(grouped.items())
    ]


def saf_certification_audit_rows() -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], dict[str, float]] = defaultdict(lambda: {
        "candidate_count": 0.0,
        "certified_count": 0.0,
        "best_lca": math.inf,
        "total_offtake_t": 0.0,
        "total_refinery_t": 0.0,
    })
    for row in iter_profit_rows():
        if row.get("product") != "sustainable_aviation_fuel" and "saf" not in row.get("pathway", ""):
            continue
        key = (row.get("year", ""), row.get("destination_region", ""), row.get("pathway", ""))
        entry = grouped[key]
        entry["candidate_count"] += 1
        entry["certified_count"] += 1 if str(row.get("saf_certification_pass", "")).strip() in {"1", "1.0"} else 0
        entry["best_lca"] = min(entry["best_lca"], f(row.get("saf_lca_gco2e_per_mj"), math.inf))
        entry["total_offtake_t"] = max(entry["total_offtake_t"], f(row.get("certified_saf_offtake_capacity_t_per_year")))
        entry["total_refinery_t"] = max(entry["total_refinery_t"], f(row.get("refinery_integration_capacity_t_per_year")))
    return [
        {
            "year": year,
            "destination_region": region,
            "pathway": pathway,
            "candidate_count": int(values["candidate_count"]),
            "certification_pass_fraction": values["certified_count"] / values["candidate_count"] if values["candidate_count"] > EPS else 0.0,
            "best_lca_gco2e_per_mj": values["best_lca"] if math.isfinite(values["best_lca"]) else "",
            "certified_saf_offtake_capacity_t_per_year": values["total_offtake_t"],
            "refinery_integration_capacity_t_per_year": values["total_refinery_t"],
            "constraint_report": "saf_offtake_constraint_report.csv; saf_refinery_constraint_report.csv",
            "evidence_grade": "C",
        }
        for (year, region, pathway), values in sorted(grouped.items())
    ]


def mineralization_audit_rows() -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], dict[str, float]] = defaultdict(lambda: {
        "candidate_count": 0.0,
        "standard_pass_count": 0.0,
        "leaching_flag_count": 0.0,
        "best_uptake": 0.0,
        "feedstock_required": 0.0,
    })
    for row in iter_profit_rows():
        if route_category(row.get("pathway", "")) != "mineral_products":
            continue
        key = (row.get("year", ""), row.get("destination_region", ""))
        entry = grouped[key]
        entry["candidate_count"] += 1
        entry["standard_pass_count"] += 1 if str(row.get("construction_standard_pass", "")).strip() in {"1", "1.0"} else 0
        entry["leaching_flag_count"] += 1 if str(row.get("leaching_risk_flag", "")).strip() in {"1", "1.0"} else 0
        entry["best_uptake"] = max(entry["best_uptake"], f(row.get("co2_uptake_kg_per_t_feedstock")))
        entry["feedstock_required"] = max(entry["feedstock_required"], f(row.get("mineral_feedstock_required_t_per_tco2")))
    return [
        {
            "year": year,
            "destination_region": region,
            "candidate_count": int(values["candidate_count"]),
            "construction_standard_pass_fraction": values["standard_pass_count"] / values["candidate_count"] if values["candidate_count"] > EPS else 0.0,
            "leaching_risk_flag_fraction": values["leaching_flag_count"] / values["candidate_count"] if values["candidate_count"] > EPS else 0.0,
            "best_co2_uptake_kg_per_t_feedstock": values["best_uptake"],
            "screened_feedstock_required_t_per_tco2": values["feedstock_required"],
            "constraint_report": "mineral_feedstock_constraint_report.csv; mineral_material_market_constraint_report.csv",
            "evidence_grade": "B/C",
        }
        for (year, region), values in sorted(grouped.items())
    ]


def storage_wellfield_constraint_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ctype, report in [
        ("storage_basin_annual_injection", "storage_constraint_binding_report.csv"),
        ("storage_well_drilling_capacity", "storage_well_drilling_constraint_report.csv"),
        ("storage_pressure_risk_budget", "storage_pressure_constraint_report.csv"),
    ]:
        for row in constraint_rows(ctype):
            rows.append(
                {
                    "year": row.get("year", ""),
                    "scenario": row.get("scenario", ""),
                    "objective": row.get("objective", ""),
                    "climate_constraint": row.get("climate_constraint", ""),
                    "durable_target_mtco2_per_year": row.get("durable_target_mtco2_per_year", ""),
                    "constraint_type": ctype,
                    "constraint_key": row.get("constraint_key", ""),
                    "resource_used": row.get("resource_used", ""),
                    "resource_limit": row.get("resource_limit", ""),
                    "utilization_fraction": row.get("utilization_fraction", ""),
                    "binding_or_not": row.get("binding_or_not", ""),
                    "source_report": report,
                    "evidence_grade": "B",
                }
            )
    return rows


def eor_oilfield_audit_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in read_csv(STRESS / "eor_oil_price_sensitivity.csv"):
        rows.append(
            {
                "scenario": row.get("scenario", ""),
                "oil_price_usd_per_bbl": row.get("oil_price_usd_per_bbl", ""),
                "eor_profit_without_climate_credit_busd": row.get("profit_busd_per_year", row.get("eor_profit_without_climate_credit_busd", "")),
                "gross_co2_injected_mt": row.get("allocated_mtco2_per_year", row.get("gross_co2_injected_mt", "")),
                "oil_combustion_debit_mtco2e": row.get("oil_combustion_debit_mtco2e", ""),
                "net_durable_after_oil_debit_tco2e_per_tco2": row.get("net_durable_storage_after_oil_debit_tco2e_per_tco2", ""),
                "outlet_type": "transition_revenue_overlay",
                "neutrality_treatment": "excluded_from_durable_neutrality_unless_field_specific_net_positive",
                "evidence_grade": "C",
            }
        )
    return rows


def price_decay_rows(audit_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for row in audit_rows:
        product = row["product"]
        elasticity = PRODUCT_ELASTICITY.get(product, 0.35)
        base = f(row["base_price_usd_per_kg"])
        for share_i in range(0, 11):
            share = share_i / 10.0
            rows.append(
                {
                    "year": row["year"],
                    "pathway": row["pathway"],
                    "product": product,
                    "supply_share_of_addressable_market": share,
                    "price_usd_per_kg_after_premium_decay": base * max(0.2, 1.0 - elasticity * share**1.35),
                    "elasticity_assumption": elasticity,
                    "evidence_grade": row["evidence_grade"],
                }
            )
    return rows


def constraint_rows(constraint_type: str) -> list[dict[str, str]]:
    return [row for row in read_csv(OPT / "lp_constraint_binding_report.csv") if row.get("constraint_type") == constraint_type]


def portfolio_resource_summary(constraint_type: str, unit: str) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, str], float] = defaultdict(float)
    limits: dict[tuple[str, str, str, str], float] = defaultdict(float)
    for row in constraint_rows(constraint_type):
        if row.get("climate_constraint") != "positive_net_avoided" or row.get("durable_target_mtco2_per_year"):
            continue
        key = (row["year"], row["scenario"], row["constraint_type"], unit)
        grouped[key] += f(row.get("resource_used"))
        limits[key] += f(row.get("resource_limit"))
    return [
        {
            "year": year,
            "scenario": scenario,
            "resource": ctype,
            "resource_used": used,
            "resource_limit": limits[(year, scenario, ctype, unit)],
            "unit": unit,
            "utilization_fraction": used / limits[(year, scenario, ctype, unit)] if limits[(year, scenario, ctype, unit)] > EPS else 0.0,
        }
        for (year, scenario, ctype, unit), used in sorted(grouped.items())
    ]


def policy_rows(profit_lookup: dict[tuple[str, str, str, str, str], dict[str, str]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    breakdown = []
    stack = []
    eligibility = []
    best: dict[tuple[int, str], dict[str, str]] = {}
    for row in profit_lookup.values():
        key = (int(row["year"]), row["pathway"])
        if key not in best or f(row.get("margin_usd_per_tco2"), -math.inf) > f(best[key].get("margin_usd_per_tco2"), -math.inf):
            best[key] = row
    for row in best.values():
        breakdown.append(
            {
                "year": row["year"],
                "pathway": row["pathway"],
                "product": row["product"],
                "avoided_emissions_credit_usd_per_tco2": row.get("avoided_credit_revenue_usd_per_tco2", ""),
                "durable_removal_credit_usd_per_tco2": row.get("durable_credit_revenue_usd_per_tco2", ""),
                "product_policy_revenue_usd_per_tco2": row.get("product_policy_revenue_usd_per_tco2", ""),
                "carbon_tax_avoided_usd_per_tco2": row.get("carbon_tax_usd_per_tco2", ""),
                "mrv_cost_usd_per_tco2": row.get("mrv_cost_usd_per_tco2", ""),
                "policy_revenue_usd_per_tco2": row.get("policy_revenue_usd_per_tco2", ""),
                "policy_accounting_mode": row.get("policy_accounting_mode", ""),
            }
        )
        non_stack = f(row.get("non_stackable_policy_revenue_before_mrv_usd_per_tco2"))
        stackable = f(row.get("stackable_policy_revenue_before_mrv_usd_per_tco2"))
        stack.append(
            {
                "year": row["year"],
                "pathway": row["pathway"],
                "non_stackable_conservative_usd_per_tco2": non_stack,
                "stackable_upper_bound_usd_per_tco2": stackable,
                "stacking_delta_usd_per_tco2": stackable - non_stack,
                "evidence_grade": "B" if row.get("mrv_eligible_flag") == "1" else "C",
            }
        )
        eligibility.append(
            {
                "year": row["year"],
                "pathway": row["pathway"],
                "policy_ids": row.get("policy_ids", ""),
                "mrv_schemes": row.get("mrv_schemes", ""),
                "mrv_eligible_flag": row.get("mrv_eligible_flag", ""),
                "durable_climate_service_flag": row.get("durable_climate_service_flag", ""),
                "policy_accounting_mode": row.get("policy_accounting_mode", ""),
            }
        )
    return breakdown, stack, eligibility


def source_dynamic_rows() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    source_rows = read_csv(CHINA / "source_availability_by_year.csv")
    national = {
        int(row["year"]): f(row["multiplier"])
        for row in read_csv(DATA / "china2060_temporal_dynamics.csv")
        if row.get("kind") == "national_gross_emissions_reference"
    }
    pool = []
    by_year: dict[int, dict[str, float]] = defaultdict(lambda: {"base": 0.0, "scaled": 0.0})
    for row in source_rows:
        year = int(row["year"])
        by_year[year]["base"] += f(row.get("base_mtco2_per_year"))
        by_year[year]["scaled"] += f(row.get("scaled_mtco2_per_year"))
    for year, vals in sorted(by_year.items()):
        pool.append(
            {
                "year": year,
                "screened_base_source_pool_mtco2_per_year": vals["base"],
                "dynamic_capturable_source_pool_mtco2_per_year": vals["scaled"],
                "screened_pool_multiplier": vals["scaled"] / vals["base"] if vals["base"] > EPS else 0.0,
                "national_reference_emissions_multiplier": national.get(year, ""),
            }
        )
    retirement = [
        {
            "year": row["year"],
            "source_type": row["source_type"],
            "source_count": row["source_count"],
            "base_mtco2_per_year": row["base_mtco2_per_year"],
            "temporal_multiplier": row["temporal_multiplier"],
            "scaled_mtco2_per_year": row["scaled_mtco2_per_year"],
            "interpretation": "declining residual source" if f(row.get("temporal_multiplier")) < 0.8 else "persistent or growing source",
        }
        for row in source_rows
    ]
    return pool, retirement


def uncertainty_case_rows() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    lp = read_csv(OPT / "lp_deployment_summary.csv")
    cases = []
    for row in lp:
        if row.get("climate_constraint") != "positive_net_avoided" or row.get("durable_target_mtco2_per_year"):
            continue
        cases.append(
            {
                "year": row["year"],
                "scenario": row["scenario"],
                "allocated_mtco2_per_year": row.get("allocated_mtco2_per_year", ""),
                "durable_allocated_mtco2_per_year": row.get("durable_allocated_mtco2_per_year", ""),
                "profit_busd_per_year": row.get("profit_busd_per_year", ""),
                "binding_resource_constraint_count": row.get("binding_resource_constraint_count", ""),
                "correlated_block": scenario_to_block(row["scenario"]),
            }
        )
    tail = []
    for year in YEARS:
        year_rows = [row for row in cases if int(row["year"]) == year and f(row.get("allocated_mtco2_per_year"), math.nan) >= 0]
        profits = sorted(f(row.get("profit_busd_per_year")) for row in year_rows)
        if profits:
            tail.append(
                {
                    "year": year,
                    "scenario_count": len(year_rows),
                    "profit_min_busd_per_year": min(profits),
                    "profit_p25_busd_per_year": profits[len(profits) // 4],
                    "profit_median_busd_per_year": profits[len(profits) // 2],
                    "profit_max_busd_per_year": max(profits),
                    "positive_profit_scenario_fraction": sum(1 for value in profits if value > 0) / len(profits),
                }
            )
    failures = []
    for row in read_csv(OPT / "uncertainty_driver_rank.csv"):
        failures.append(
            {
                "pathway": row.get("pathway", ""),
                "driver": row.get("driver", ""),
                "relative_importance": row.get("relative_importance", ""),
                "failure_mode": driver_to_failure(row.get("driver", "")),
            }
        )
    return cases, tail, failures


def scenario_to_block(name: str) -> str:
    if "war" in name:
        return "energy_shock"
    if "policy_exit" in name:
        return "policy_retreat"
    if "earthquake" in name:
        return "storage_delay"
    if "pandemic" in name:
        return "market_saturation"
    if "compound" in name:
        return "compound_tail_risk"
    if "commodity" in name:
        return "market_only"
    return "policy_supported"


def driver_to_failure(driver: str) -> str:
    if "product" in driver:
        return "market_saturation_or_price_loss"
    if "policy" in driver:
        return "policy_retreat_or_ineligibility"
    if "h2" in driver:
        return "hydrogen_cost_or_supply_constraint"
    if "transport" in driver:
        return "corridor_cost_or_permitting_delay"
    if "capture" in driver:
        return "capture_energy_or_source_quality"
    if "reliability" in driver:
        return "technology_lifetime_degradation"
    return "general_disruption"


def confidence_rows(profit_lookup: dict[tuple[str, str, str, str, str], dict[str, str]]) -> list[dict[str, Any]]:
    by_key: dict[tuple[int, str], dict[str, str]] = {}
    for row in profit_lookup.values():
        family = row.get("technology_family") or "other"
        key = (int(row["year"]), row["pathway"])
        if key not in by_key or f(row.get("margin_usd_per_tco2"), -math.inf) > f(by_key[key].get("margin_usd_per_tco2"), -math.inf):
            by_key[key] = row
    rows = []
    for row in by_key.values():
        family = row.get("technology_family") or "other"
        grade, reason = GRADE_BY_FAMILY.get(family, GRADE_BY_FAMILY["other"])
        if row.get("result_evidence_grade"):
            grade = row.get("result_evidence_grade", grade)
        if row["pathway"] in {"co2_h2_ft_saf", "co2_methanol_to_jet_saf"}:
            grade = "C"
            reason = "SAF is literature-calibrated reduced-order process with premium/offtake assumptions."
        if row.get("city_evidence_grade") == "A" and grade == "B":
            grade = "A/B"
        rows.append(
            {
                "year": row["year"],
                "technology_family": family,
                "pathway": row["pathway"],
                "product": row["product"],
                "best_city": row["city_name"],
                "result_confidence_grade": grade,
                "source_spatial_evidence_grade": row.get("city_evidence_grade", ""),
                "process_evidence_grade": "C" if family in {"synthetic_fuels", "chemicals", "dac"} else "B",
                "market_evidence_grade": "B" if row["product"] in {"methanol", "sustainable_aviation_fuel", "none"} else "C",
                "constraint_evidence_grade": "B",
                "reason": reason,
            }
        )
    return rows


def file_hash(path: Path) -> str:
    return hash_file(path)


def run_identity_rows() -> list[dict[str, Any]]:
    meta = source_metadata()
    return [
        {
            **meta,
            "source_file": str(path.relative_to(ROOT)),
            "source_exists": int(path.exists()),
            "source_mtime": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds") if path.exists() else "",
            "source_size_bytes": path.stat().st_size if path.exists() else "",
        }
        for path in [SOURCE_LP_SUMMARY, SOURCE_LP_ALLOCATIONS, SOURCE_FINAL_MATRIX]
    ]


def figure_manifest_rows() -> list[dict[str, Any]]:
    entries = [
        ("Fig. 1", "Allocation grammar and evidence ladder", CHINA / "china2060_system_summary.csv", "scripts/make_dynamic_main_figures.py", "candidate counts, positive routes, evidence grades"),
        ("Fig. 2", "City geography and readiness", ROOT / "docs" / "interactive_map" / "data" / "city_metrics.json", "scripts/make_dynamic_main_figures.py", "city archetype, missing chain, DAC fallback, evidence grade"),
        ("Fig. 3", "Time-dependent profitability", CHINA / "china2060_pathway_summary.csv", "scripts/make_dynamic_main_figures.py", "route margin by year and confidence grade"),
        ("Fig. 4", "Mechanisms and market ceilings", OUT / "product_market_capacity_audit.csv", "scripts/make_dynamic_main_figures.py", "market capacity, saturation, break-even, cost stack"),
        ("Fig. 5", "Policy and stress robustness", OPT / "lp_deployment_summary.csv", "scripts/make_dynamic_main_figures.py", "policy exit, stress, EOR overlay, policy stackability"),
        ("Fig. 6", "Constrained neutrality frontier", OPT / "lp_constraint_binding_report.csv", "scripts/make_dynamic_main_figures.py", "LP target feasibility, binding constraints, source dynamics"),
    ]
    rows = []
    for panel_id, claim, data_file, script, columns in entries:
        rows.append(
            {
                "panel_id": panel_id,
                "claim_supported": claim,
                "source_data_file": str(data_file.relative_to(ROOT)) if data_file.exists() else str(data_file),
                "generating_script": script,
                "key_columns": columns,
                "file_hash": file_hash(data_file),
                "confidence_visibility": "Main figure includes A/B/C/proxy markers",
                "limitation": "National screening; C/proxy cells are demoted in text and sensitivity cases.",
            }
        )
    return rows


def traceability_markdown(ledger_count: int) -> str:
    rows = [
        ("Current baseline is not broadly profitable", "Fig. 1, Fig. 3", "china2060_system_summary.csv; china2060_pathway_summary.csv"),
        ("Profit windows open after 2040 but remain resource-constrained", "Fig. 3, Fig. 6", "lp_deployment_summary.csv; lp_constraint_binding_report.csv"),
        ("Durable neutrality service is smaller than private product profit", "Fig. 5, Fig. 6", "carbon_fate_ledger.csv; buildout_frontier.csv"),
        ("Product markets cap CCU scale", "Fig. 4", "product_market_capacity_audit.csv; product_price_decay_sensitivity.csv"),
        ("Storage is not an unlimited sink", "Fig. 6", "storage_constraint_binding_report.csv; storage_wellfield_pressure_proxy.csv"),
        ("Evidence grade changes how claims are framed", "Fig. 1, Fig. 3, Fig. 6", "result_confidence_grade.csv; figure_data_manifest.csv"),
    ]
    lines = [
        "# Claim-to-evidence traceability",
        "",
        f"Carbon fate ledger rows generated: {ledger_count:,}.",
        "",
        "| Manuscript claim | Main figure support | Data support |",
        "|---|---|---|",
    ]
    for claim, figure, data in rows:
        lines.append(f"| {claim} | {figure} | {data} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    profit_lookup = build_profit_lookup()

    ledger_fields = [
        "year",
        "scenario",
        "source_id",
        "destination_id",
        "city_id",
        "city_name",
        "pathway",
        "product",
        "outlet_type",
        "result_evidence_grade",
        "deployable_mtco2_per_year",
        "captured_co2_t",
        "managed_co2_t",
        "product_embodied_co2_t",
        "end_of_life_released_co2_t",
        "durable_retained_co2_t",
        "recycled_carbon_t",
        "gross_avoided_co2e_t",
        "induced_emissions_co2e_t",
        "net_avoided_co2e_t",
        "removal_creditable_co2_t",
        "profit_usd_per_tco2",
        "product_revenue_usd_per_tco2",
        "policy_revenue_usd_per_tco2",
        "carbon_residence_years",
        "release_timing_class",
    ]
    ledger_count = write_stream_csv(OUT / "carbon_fate_ledger.csv", carbon_fate_rows(), ledger_fields)

    audit_rows = product_market_audit_rows(profit_lookup)
    write_csv(OUT / "product_market_capacity_audit.csv", audit_rows)
    write_csv(OUT / "product_capacity_unit_handcheck.csv", product_capacity_unit_handcheck_rows(audit_rows))
    write_csv(OUT / "route_market_saturation_by_year.csv", audit_rows)
    write_csv(OUT / "product_price_decay_sensitivity.csv", price_decay_rows(audit_rows))
    write_csv(OUT / "outlet_type_ledger.csv", outlet_type_ledger_rows())
    write_csv(OUT / "saf_offtake_certification_audit.csv", saf_certification_audit_rows())
    write_csv(OUT / "mineralization_feedstock_balance.csv", mineralization_audit_rows())

    write_csv(OUT / "portfolio_h2_demand_by_year.csv", portfolio_resource_summary("regional_green_h2_supply", "MtH2 yr-1"))
    write_csv(OUT / "portfolio_power_demand_twh_by_year.csv", portfolio_resource_summary("regional_low_carbon_power", "TWh yr-1"))
    write_csv(OUT / "portfolio_water_demand_by_year.csv", portfolio_resource_summary("regional_water", "million m3 yr-1"))
    write_csv(OUT / "h2_binding_constraint_report.csv", constraint_rows("regional_green_h2_supply"))
    write_csv(OUT / "regional_h2_balance.csv", constraint_rows("regional_green_h2_supply"))
    write_csv(OUT / "storage_constraint_binding_report.csv", constraint_rows("storage_basin_annual_injection"))
    write_csv(OUT / "storage_wellfield_constraint_audit.csv", storage_wellfield_constraint_rows())
    write_csv(OUT / "storage_pressure_filtered_capacity.csv", read_csv(FRONTIER / "storage_wellfield_pressure_proxy.csv"))
    write_csv(OUT / "storage_ramp_up_by_basin.csv", read_csv(FRONTIER / "storage_wellfield_pressure_proxy.csv"))
    write_csv(OUT / "eor_oilfield_constraint_audit.csv", eor_oilfield_audit_rows())

    breakdown, stack, eligibility = policy_rows(profit_lookup)
    write_csv(OUT / "policy_revenue_breakdown.csv", breakdown)
    write_csv(OUT / "policy_stackability_sensitivity.csv", stack)
    write_csv(OUT / "policy_eligibility_audit.csv", eligibility)

    source_pool, retirement = source_dynamic_rows()
    write_csv(OUT / "source_availability_by_year.csv", read_csv(CHINA / "source_availability_by_year.csv"))
    write_csv(OUT / "capturable_source_pool_audit.csv", source_pool)
    write_csv(OUT / "retirement_sensitivity_summary.csv", retirement)

    cases, tail, failures = uncertainty_case_rows()
    write_csv(OUT / "correlated_uncertainty_cases.csv", cases)
    write_csv(OUT / "tail_risk_profitability_summary.csv", tail)
    write_csv(OUT / "route_failure_modes.csv", failures)

    write_csv(OUT / "lp_objective_comparison.csv", read_csv(OPT / "lp_deployment_summary.csv"))
    write_csv(OUT / "profit_vs_durable_frontier.csv", read_csv(FRONTIER / "buildout_frontier.csv"))
    negative_rows = [
        row for row in read_csv(OPT / "lp_top_allocations.csv")
        if f(row.get("net_avoided_tco2e_per_tco2")) < 0
    ]
    if not negative_rows:
        negative_rows = [
            {
                "year": "",
                "scenario": "",
                "objective": "",
                "climate_constraint": "",
                "durable_target_mtco2_per_year": "",
                "source_id": "",
                "destination_id": "",
                "category": "",
                "pathway": "",
                "product": "",
                "allocated_mtco2_per_year": 0.0,
                "net_avoided_tco2e_per_tco2": "",
                "no_allocated_negative_abatement_routes": 1,
                "reason": "Final LP allocations contain no selected negative-net-avoided routes.",
            }
        ]
    write_csv(OUT / "negative_abatement_allocated_routes.csv", negative_rows)

    write_csv(OUT / "result_confidence_grade.csv", confidence_rows(profit_lookup))
    write_csv(OUT / "figure_data_manifest.csv", figure_manifest_rows())
    write_csv(OUT / "run_identity_manifest.csv", run_identity_rows())
    (OUT / "claim_to_evidence_traceability.md").write_text(traceability_markdown(ledger_count), encoding="utf-8")
    (DOCS / "claim_to_evidence_traceability.md").write_text(traceability_markdown(ledger_count), encoding="utf-8")

    print(f"Wrote model credibility outputs to {OUT}")
    print(f"Carbon fate ledger rows: {ledger_count:,}")


if __name__ == "__main__":
    main()
