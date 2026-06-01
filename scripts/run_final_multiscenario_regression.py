"""Final multi-scenario regression gate for the dynamic CO2 model.

The goal is not to prove one favorable case. This script checks that the final
model is internally consistent across policy, market, energy, source, transport,
storage, product-market, DAC, EOR, and shock scenarios. It also writes compact
tables that can be cited from the manuscript/SI without re-reading every raw
output file.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CHINA = ROOT / "output" / "china2060_optimistic_profitability"
OPT = ROOT / "output" / "china2060_deployment_optimization"
STRESS = ROOT / "output" / "china2060_market_stress"
CRED = ROOT / "output" / "model_credibility_upgrade"
MAP = ROOT / "docs" / "interactive_map" / "data"
DOCS = ROOT / "docs" / "release_20260530" / "model_generated_docs"
OUT = ROOT / "output" / "final_multiscenario_regression"
AI = ROOT / "output" / "ai_enhancement_layer_optimistic_proxy_v2"
REAL_SUPPLEMENTS = ROOT / "data" / "processed" / "real_data_supplements"
SUPPORT_SCRIPTS = ROOT / "scripts" / "support_layer_20260512"
OPTIMISTIC_PROXY = ROOT / "output" / "optimistic_proxy"

YEARS = [2030, 2035, 2040, 2045, 2050, 2055, 2060]
ANNUAL_YEARS = list(range(2030, 2061))
REQUIRED_SCENARIOS = {
    "policy_supported_effort",
    "policy_exit_green_premium",
    "commodity_only_no_support",
    "accelerated_clean_energy_low_h2",
    "slow_clean_energy_high_h2",
    "weak_product_markets",
    "strong_product_markets_hub_scale",
    "strict_storage_pressure_slow_wells",
    "war_energy_security_shock",
    "earthquake_pipeline_disruption",
    "pandemic_demand_slump",
    "compound_stress_no_support",
}
REQUIRED_TARGETS = {80.0, 100.0, 250.0, 500.0, 1000.0}
EPS = 1e-8


def f(value: Any, default: float = math.nan) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    number = f(value)
    return int(number) if math.isfinite(number) else default


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def file_hash(path: Path) -> str:
    if not path.exists():
        return ""
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", newline="", encoding="utf-8") as handle:
        if not fields:
            handle.write("")
            return
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def unique_numeric(rows: list[dict[str, str]], column: str, digits: int = 6) -> set[float]:
    return {round(f(row.get(column)), digits) for row in rows if math.isfinite(f(row.get(column)))}


def sum_by_year(rows: list[dict[str, str]], column: str) -> dict[int, float]:
    out: dict[int, float] = {}
    for row in rows:
        year = safe_int(row.get("year"))
        if year:
            out[year] = out.get(year, 0.0) + f(row.get(column), 0.0)
    return out


def pass_row(check: str, points: int, ok: bool, evidence: str, severity: str = "gate") -> dict[str, Any]:
    return {
        "check": check,
        "severity": severity,
        "pass": int(ok),
        "score": points if ok else 0,
        "points": points,
        "evidence": evidence,
    }


def round_cont(value: Any, digits: int = 3) -> float | str:
    number = f(value)
    if math.isfinite(number):
        return round(number, digits)
    return value if value not in (None, "") else ""


def lp_case_key(row: dict[str, str]) -> tuple[str, str, str, str, str]:
    return (
        str(row.get("year", "")),
        row.get("scenario", ""),
        row.get("objective", ""),
        row.get("climate_constraint", ""),
        row.get("durable_target_mtco2_per_year", ""),
    )


def allocation_route_key(row: dict[str, str]) -> tuple[str, str, str, str, str]:
    return (
        str(row.get("year", "")),
        str(row.get("source_id", "")),
        str(row.get("destination_id", "")),
        str(row.get("pathway", "")),
        str(row.get("product", "")),
    )


def summarize_binding_constraints(constraints: list[dict[str, str]]) -> dict[tuple[str, str, str, str, str], dict[str, Any]]:
    grouped: dict[tuple[str, str, str, str, str], list[dict[str, str]]] = defaultdict(list)
    for row in constraints:
        grouped[lp_case_key(row)].append(row)
    summaries: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    for key, rows in grouped.items():
        positive = [row for row in rows if f(row.get("resource_used"), 0.0) > EPS]
        binding = [row for row in rows if safe_int(row.get("binding_or_not")) == 1]
        by_type: dict[str, int] = defaultdict(int)
        for row in binding:
            by_type[row.get("constraint_type", "")] += 1
        top_types = sorted(by_type.items(), key=lambda item: (-item[1], item[0]))[:5]
        summaries[key] = {
            "positive_constraint_count": len(positive),
            "binding_constraint_count": len(binding),
            "binding_constraint_types": "; ".join(f"{name}:{count}" for name, count in top_types),
        }
    return summaries


def binding_constraint_rows(constraints: list[dict[str, str]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key, summary in sorted(summarize_binding_constraints(constraints).items()):
        year, scenario, objective, climate, target = key
        rows.append(
            {
                "year": year,
                "scenario": scenario,
                "objective": objective,
                "climate_constraint": climate,
                "durable_target_mtco2_per_year": target,
                **summary,
            }
        )
    return rows


def load_city_lookup() -> dict[str, str]:
    lookup: dict[str, str] = {}
    json_lookup = read_json(MAP / "city_names_en.json", {})
    if isinstance(json_lookup, dict):
        lookup.update({str(key): str(value) for key, value in json_lookup.items()})
    for row in read_csv(ROOT / "data" / "processed" / "admin" / "city_names_en_standard.csv"):
        city_id = str(row.get("city_id", ""))
        name = str(row.get("city_name_en", ""))
        if city_id and name:
            lookup[city_id] = name
    return lookup


def allocation_detail_rows(allocations: list[dict[str, str]], city_lookup: dict[str, str]) -> list[dict[str, Any]]:
    fields = [
        "year",
        "scenario",
        "scenario_label",
        "objective",
        "climate_constraint",
        "durable_target_mtco2_per_year",
        "source_id",
        "destination_id",
        "city_id",
        "city_name",
        "category",
        "pathway",
        "pathway_label",
        "product",
        "outlet_type",
        "result_evidence_grade",
        "allocated_mtco2_per_year",
        "durable_flag",
        "net_avoided_tco2e_per_tco2",
        "profit_musd_per_year",
        "product_revenue_usd_per_tco2",
        "policy_revenue_usd_per_tco2",
        "capture_cost_usd_per_tco2",
        "transport_cost_usd_per_tco2",
        "h2_cost_usd_per_tco2",
        "low_carbon_electricity_cost_usd_per_tco2",
        "distance_km",
    ]
    out: list[dict[str, Any]] = []
    for row in allocations:
        out_row: dict[str, Any] = {}
        for field in fields:
            value = row.get(field, "")
            if field == "city_name":
                value = city_lookup.get(str(row.get("city_id", "")), value)
            if field.endswith("_per_year") or field.endswith("_per_tco2") or field.endswith("_usd_per_tco2") or field == "distance_km":
                out_row[field] = round_cont(value)
            else:
                out_row[field] = value
        out_row["city_name_en"] = city_lookup.get(str(row.get("city_id", "")), out_row.get("city_name", ""))
        out.append(out_row)
    return out


def load_profit_detail_matches(allocations: list[dict[str, str]]) -> dict[tuple[str, str, str, str, str], dict[str, str]]:
    needed_by_year: dict[int, set[tuple[str, str, str, str, str]]] = defaultdict(set)
    for row in allocations:
        year = safe_int(row.get("year"))
        if year:
            needed_by_year[year].add(allocation_route_key(row))

    matches: dict[tuple[str, str, str, str, str], dict[str, str]] = {}
    for year, needed in sorted(needed_by_year.items()):
        remaining = set(needed)
        candidates = [
            OPTIMISTIC_PROXY / f"profit_detail_optimistic_proxy_{year}_all_climate.csv",
            CHINA / f"china2060_{year}_profit_detail.csv",
        ]
        for path in candidates:
            if not path.exists() or not remaining:
                continue
            with path.open(newline="", encoding="utf-8-sig") as handle:
                for detail in csv.DictReader(handle):
                    key = allocation_route_key(detail)
                    if key in remaining:
                        matches[key] = detail
                        remaining.remove(key)
                        if not remaining:
                            break
            if not remaining:
                break
    return matches


def build_carbon_ledger(allocations: list[dict[str, str]]) -> dict[tuple[str, str, str, str, str], dict[str, float]]:
    detail_lookup = load_profit_detail_matches(allocations)
    grouped: dict[tuple[str, str, str, str, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for row in allocations:
        key = lp_case_key(row)
        allocated = f(row.get("allocated_mtco2_per_year"), 0.0)
        if allocated <= EPS:
            continue
        detail = detail_lookup.get(allocation_route_key(row), {})
        matched = 1.0 if detail else 0.0
        durable_flag = f(row.get("durable_flag"), 0.0)
        outlet = row.get("outlet_type", "")
        category = row.get("category", "")
        pathway = row.get("pathway", "")

        end_of_life_kg = f(
            detail.get("end_of_life_release_kg_per_tco2")
            or detail.get("co2_end_of_life_release_kg_per_tco2"),
            1000.0 if outlet == "recycled_carbon_product" else 0.0,
        )
        recycled_kg = f(
            detail.get("recycled_carbon_kg_per_tco2"),
            1000.0 if outlet == "recycled_carbon_product" else 0.0,
        )
        removal_kg = f(
            detail.get("removal_kg_per_tco2"),
            1000.0 if str(row.get("source_id", "")).startswith("DAC") and durable_flag > 0 else 0.0,
        )
        durable_kg = f(
            detail.get("durable_retained_co2_kg_per_tco2")
            or detail.get("net_durable_retained_kgco2e_per_tco2")
            or detail.get("gross_durable_retained_kgco2_per_tco2"),
            1000.0 * durable_flag,
        )
        h2_kg = f(row.get("h2_kg_per_tco2"), f(detail.get("h2_kg_per_tco2"), 0.0))
        power_kwh = f(
            row.get("total_low_carbon_electricity_kwh_per_tco2"),
            f(detail.get("total_low_carbon_electricity_kwh_per_tco2"), 0.0),
        )
        h2_power_kwh = f(detail.get("h2_electricity_kwh_per_tco2"), h2_kg * 50.0)

        grouped[key]["managed_mtco2_per_year"] += allocated
        grouped[key]["end_of_life_release_mtco2_per_year"] += allocated * max(end_of_life_kg, 0.0) / 1000.0
        grouped[key]["recycled_carbon_mtco2_per_year"] += allocated * max(recycled_kg, 0.0) / 1000.0
        grouped[key]["removal_mtco2_per_year"] += allocated * max(removal_kg, 0.0) / 1000.0
        grouped[key]["durable_ledger_mtco2_per_year"] += allocated * max(durable_kg, 0.0) / 1000.0
        grouped[key]["product_revenue_busd_per_year"] += allocated * f(row.get("product_revenue_usd_per_tco2"), 0.0) / 1000.0
        grouped[key]["policy_revenue_busd_per_year"] += allocated * f(row.get("policy_revenue_usd_per_tco2"), 0.0) / 1000.0
        grouped[key]["capture_cost_busd_per_year"] += allocated * f(row.get("capture_cost_usd_per_tco2"), 0.0) / 1000.0
        grouped[key]["transport_cost_busd_per_year"] += allocated * f(row.get("transport_cost_usd_per_tco2"), 0.0) / 1000.0
        grouped[key]["h2_demand_mt_per_year"] += allocated * h2_kg / 1000.0
        grouped[key]["low_carbon_power_demand_twh_per_year"] += allocated * power_kwh / 1000.0
        grouped[key]["h2_embodied_power_twh_per_year"] += allocated * h2_power_kwh / 1000.0
        if category == "geological_storage" or pathway == "geological_storage":
            grouped[key]["storage_injection_mtco2_per_year"] += allocated
        grouped[key]["matched_allocation_mtco2_per_year"] += allocated * matched

    for key, vals in grouped.items():
        managed = vals.get("managed_mtco2_per_year", 0.0)
        unique_fate = 0.0
        # Durable/removal and recycled/end-of-life can overlap within a route; use max pairs
        # to expose accounting coverage without double-counting the same captured tonne.
        unique_fate += max(vals.get("durable_ledger_mtco2_per_year", 0.0), vals.get("removal_mtco2_per_year", 0.0))
        unique_fate += max(vals.get("recycled_carbon_mtco2_per_year", 0.0), vals.get("end_of_life_release_mtco2_per_year", 0.0))
        vals["ledger_unique_fate_mtco2_per_year"] = unique_fate
        vals["ledger_unclassified_or_overlap_mtco2_per_year"] = managed - min(managed, unique_fate)
        vals["matched_allocation_fraction"] = vals.get("matched_allocation_mtco2_per_year", 0.0) / managed if managed > EPS else 1.0
    return grouped


def build_core_metrics(
    lp_rows: list[dict[str, str]],
    constraints: list[dict[str, str]],
    ledger: dict[tuple[str, str, str, str, str], dict[str, float]],
) -> list[dict[str, Any]]:
    binding = summarize_binding_constraints(constraints)
    out = []
    for row in lp_rows:
        key = lp_case_key(row)
        bind = binding.get(key, {})
        led = ledger.get(key, {})
        out.append(
            {
                "year": row.get("year"),
                "scenario": row.get("scenario"),
                "scenario_label": row.get("scenario_label"),
                "objective": row.get("objective"),
                "climate_constraint": row.get("climate_constraint"),
                "durable_target_mtco2_per_year": row.get("durable_target_mtco2_per_year"),
                "success": row.get("success"),
                "status": row.get("status"),
                "managed_mtco2_per_year": round_cont(row.get("allocated_mtco2_per_year")),
                "durable_mtco2_per_year": round_cont(row.get("durable_allocated_mtco2_per_year")),
                "net_avoided_mtco2e_per_year": round_cont(row.get("net_avoided_allocated_mtco2e_per_year")),
                "negative_net_avoided_mtco2_per_year": round_cont(row.get("negative_net_avoided_allocated_mtco2_per_year")),
                "profit_busd_per_year": round_cont(row.get("profit_busd_per_year")),
                "end_of_life_release_mtco2_per_year": round(led.get("end_of_life_release_mtco2_per_year", 0.0), 3),
                "recycled_carbon_mtco2_per_year": round(led.get("recycled_carbon_mtco2_per_year", 0.0), 3),
                "removal_mtco2_per_year": round(led.get("removal_mtco2_per_year", 0.0), 3),
                "product_revenue_busd_per_year": round(led.get("product_revenue_busd_per_year", f(row.get("product_revenue_busd_per_year"), 0.0)), 3),
                "policy_revenue_busd_per_year": round(led.get("policy_revenue_busd_per_year", f(row.get("policy_revenue_busd_per_year"), 0.0)), 3),
                "capture_cost_busd_per_year": round(led.get("capture_cost_busd_per_year", f(row.get("capture_cost_busd_per_year"), 0.0)), 3),
                "transport_cost_busd_per_year": round(led.get("transport_cost_busd_per_year", f(row.get("transport_cost_busd_per_year"), 0.0)), 3),
                "h2_demand_mt_per_year": round(led.get("h2_demand_mt_per_year", 0.0), 3),
                "low_carbon_power_demand_twh_per_year": round(led.get("low_carbon_power_demand_twh_per_year", 0.0), 3),
                "h2_embodied_power_twh_per_year": round(led.get("h2_embodied_power_twh_per_year", 0.0), 3),
                "storage_injection_mtco2_per_year": round(led.get("storage_injection_mtco2_per_year", 0.0), 3),
                "ledger_unique_fate_mtco2_per_year": round(led.get("ledger_unique_fate_mtco2_per_year", 0.0), 3),
                "ledger_unclassified_or_overlap_mtco2_per_year": round(led.get("ledger_unclassified_or_overlap_mtco2_per_year", 0.0), 3),
                "carbon_ledger_matched_allocation_fraction": round(led.get("matched_allocation_fraction", 1.0), 4),
                "average_margin_usd_per_tco2": round_cont(row.get("average_margin_usd_per_tco2")),
                "factory_count": row.get("factory_count"),
                "required_support_busd_per_year_if_negative": round_cont(row.get("required_support_busd_per_year_if_negative")),
                "constraint_count": row.get("constraint_count"),
                "resource_constraint_count": row.get("resource_constraint_count"),
                "binding_resource_constraint_count": row.get("binding_resource_constraint_count"),
                "positive_constraint_count": bind.get("positive_constraint_count", 0),
                "binding_constraint_types": bind.get("binding_constraint_types", ""),
            }
        )
    return out


def group_allocations(allocations: list[dict[str, str]], group_column: str) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, str, str, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
    labels: dict[tuple[str, str, str, str, str, str], str] = {}
    for row in allocations:
        key = (
            row.get("year", ""),
            row.get("scenario", ""),
            row.get("objective", ""),
            row.get("climate_constraint", ""),
            row.get("durable_target_mtco2_per_year", ""),
            row.get(group_column, "") or "missing",
        )
        labels[key] = row.get(f"{group_column}_label", "") or row.get(group_column, "") or "missing"
        grouped[key]["allocated_mtco2_per_year"] += f(row.get("allocated_mtco2_per_year"), 0.0)
        grouped[key]["durable_mtco2_per_year"] += f(row.get("allocated_mtco2_per_year"), 0.0) * f(row.get("durable_flag"), 0.0)
        grouped[key]["net_avoided_mtco2e_per_year"] += f(row.get("net_avoided_mtco2e_per_year"), 0.0)
        grouped[key]["profit_musd_per_year"] += f(row.get("profit_musd_per_year"), 0.0)
        grouped[key]["policy_revenue_musd_per_year"] += f(row.get("policy_revenue_usd_per_tco2"), 0.0) * f(row.get("allocated_mtco2_per_year"), 0.0)
        grouped[key]["product_revenue_musd_per_year"] += f(row.get("product_revenue_usd_per_tco2"), 0.0) * f(row.get("allocated_mtco2_per_year"), 0.0)
        grouped[key]["capture_cost_musd_per_year"] += f(row.get("capture_cost_usd_per_tco2"), 0.0) * f(row.get("allocated_mtco2_per_year"), 0.0)
        grouped[key]["transport_cost_musd_per_year"] += f(row.get("transport_cost_usd_per_tco2"), 0.0) * f(row.get("allocated_mtco2_per_year"), 0.0)
        grouped[key]["h2_cost_musd_per_year"] += f(row.get("h2_cost_usd_per_tco2"), 0.0) * f(row.get("allocated_mtco2_per_year"), 0.0)
        grouped[key]["electricity_cost_musd_per_year"] += f(row.get("low_carbon_electricity_cost_usd_per_tco2"), 0.0) * f(row.get("allocated_mtco2_per_year"), 0.0)
    out: list[dict[str, Any]] = []
    for key, vals in sorted(grouped.items()):
        year, scenario, objective, climate, target, value = key
        out.append(
            {
                "year": year,
                "scenario": scenario,
                "objective": objective,
                "climate_constraint": climate,
                "durable_target_mtco2_per_year": target,
                group_column: value,
                "label": labels[key],
                "allocated_mtco2_per_year": round(vals["allocated_mtco2_per_year"], 3),
                "durable_mtco2_per_year": round(vals["durable_mtco2_per_year"], 3),
                "net_avoided_mtco2e_per_year": round(vals["net_avoided_mtco2e_per_year"], 3),
                "profit_busd_per_year": round(vals["profit_musd_per_year"] / 1000.0, 3),
                "policy_revenue_busd_per_year": round(vals["policy_revenue_musd_per_year"] / 1000.0, 3),
                "product_revenue_busd_per_year": round(vals["product_revenue_musd_per_year"] / 1000.0, 3),
                "capture_cost_busd_per_year": round(vals["capture_cost_musd_per_year"] / 1000.0, 3),
                "transport_cost_busd_per_year": round(vals["transport_cost_musd_per_year"] / 1000.0, 3),
                "h2_cost_busd_per_year": round(vals["h2_cost_musd_per_year"] / 1000.0, 3),
                "electricity_cost_busd_per_year": round(vals["electricity_cost_musd_per_year"] / 1000.0, 3),
            }
        )
    return out


def build_dynamic_parameter_checks() -> tuple[list[dict[str, Any]], dict[str, bool]]:
    annual_metrics = read_csv(ROOT / "output" / "optimistic_proxy" / "optimistic_proxy_run_metrics_annual_2030_2060.csv")
    source = read_csv(CHINA / "source_availability_by_year.csv")
    dest = read_csv(CHINA / "destination_availability_by_year.csv")
    effort = read_csv(ROOT / "data" / "optimistic_proxy_effort_scenario_annual_2030_2060.csv")
    temporal = read_csv(ROOT / "data" / "china2060_temporal_dynamics.csv")

    if annual_metrics:
        dynamic_years = ANNUAL_YEARS
        source_by_year = {
            safe_int(row.get("year")): f(row.get("source_pool_mtco2_per_year"))
            for row in annual_metrics
            if safe_int(row.get("year"))
        }
        dest_by_year = {
            safe_int(row.get("year")): f(row.get("destination_capacity_mtco2_per_year"))
            for row in annual_metrics
            if safe_int(row.get("year"))
        }
    else:
        dynamic_years = YEARS
        source_by_year = sum_by_year(source, "scaled_mtco2_per_year")
        dest_by_year = sum_by_year(dest, "scaled_mtco2_per_year")
    checks: list[dict[str, Any]] = []

    source_varies = sorted(source_by_year) == dynamic_years and len({round(v, 3) for v in source_by_year.values()}) >= min(20, len(dynamic_years))
    source_declines = source_by_year.get(2060, math.inf) < source_by_year.get(2030, -math.inf)
    dest_varies = sorted(dest_by_year) == dynamic_years and len({round(v, 3) for v in dest_by_year.values()}) >= min(20, len(dynamic_years))

    checks.append(
        {
            "parameter": "capturable_source_pool",
            "pass": int(source_varies and source_declines),
            "2030": round(source_by_year.get(2030, math.nan), 3),
            "2060": round(source_by_year.get(2060, math.nan), 3),
            "unique_values": len({round(v, 3) for v in source_by_year.values()}),
            "interpretation": "source pool varies by year and declines under industrial decarbonization",
        }
    )
    checks.append(
        {
            "parameter": "destination_capacity_pool",
            "pass": int(dest_varies),
            "2030": round(dest_by_year.get(2030, math.nan), 3),
            "2060": round(dest_by_year.get(2060, math.nan), 3),
            "unique_values": len({round(v, 3) for v in dest_by_year.values()}),
            "interpretation": "destination/storage/product capacity varies by year",
        }
    )

    effort_fields = [
        ("electricity_price_usd_per_mwh", "declines"),
        ("grid_emissions_kgco2e_per_mwh", "declines"),
        ("h2_price_usd_per_kg", "declines"),
        ("carbon_price_usd_per_tco2", "increases"),
        ("durable_removal_credit_usd_per_tco2", "increases"),
    ]
    effort_by_year = {safe_int(row.get("year")): row for row in effort}
    for column, direction in effort_fields:
        values = [f(effort_by_year.get(year, {}).get(column)) for year in dynamic_years]
        finite = [value for value in values if math.isfinite(value)]
        if direction == "declines":
            ok = len(finite) == len(dynamic_years) and finite[-1] < finite[0] and len({round(v, 5) for v in finite}) >= min(20, len(dynamic_years))
        else:
            ok = len(finite) == len(dynamic_years) and finite[-1] > finite[0] and len({round(v, 5) for v in finite}) >= min(20, len(dynamic_years))
        checks.append(
            {
                "parameter": column,
                "pass": int(ok),
                "2030": round(finite[0], 5) if finite else "",
                "2060": round(finite[-1], 5) if finite else "",
                "unique_values": len({round(v, 5) for v in finite}),
                "interpretation": f"{column} {direction} across the 2030-2060 effort case",
            }
        )

    temporal_kinds = [
        ("source_type", "source availability by source type"),
        ("destination_sink_type", "destination/storage/product capacity by sink type"),
        ("capture_cost", "capture cost by source type"),
        ("capture_energy", "capture energy by source type"),
        ("capture_process_emissions", "capture process emissions by source type"),
        ("transport_cost", "transport cost and hub routing proxy"),
        ("city_non_dac_cap", "city capture/capacity eligibility"),
    ]
    for kind, label in temporal_kinds:
        rows = [row for row in temporal if row.get("kind") == kind]
        values = [f(row.get("multiplier")) for row in rows if math.isfinite(f(row.get("multiplier")))]
        years = {safe_int(row.get("year")) for row in rows}
        ok = len(years) == len(YEARS) and len(values) >= len(YEARS) and len({round(value, 5) for value in values}) >= 4
        checks.append(
            {
                "parameter": kind,
                "pass": int(ok),
                "2030": round(values[0], 5) if values else "",
                "2060": round(values[-1], 5) if values else "",
                "unique_values": len({round(value, 5) for value in values}),
                "interpretation": f"{label} is time-dependent",
            }
        )

    flags = {
        "source_dynamic": source_varies and source_declines,
        "destination_dynamic": dest_varies,
        "energy_policy_dynamic": all(row["pass"] for row in checks if row["parameter"] in {field for field, _ in effort_fields}),
        "temporal_controls_dynamic": all(row["pass"] for row in checks if row["parameter"] in {kind for kind, _ in temporal_kinds}),
    }
    return checks, flags


def continuous_not_overrounded(rows: list[dict[str, str]]) -> tuple[bool, str]:
    columns = [
        "allocated_mtco2_per_year",
        "durable_allocated_mtco2_per_year",
        "net_avoided_allocated_mtco2e_per_year",
        "profit_busd_per_year",
        "average_margin_usd_per_tco2",
    ]
    total = 0
    non_integer = 0
    for row in rows:
        if row.get("success") != "1":
            continue
        for column in columns:
            value = f(row.get(column))
            if not math.isfinite(value) or abs(value) <= EPS:
                continue
            total += 1
            if abs(value - round(value)) > 1e-4:
                non_integer += 1
    fraction = non_integer / total if total else 0.0
    return total > 0 and fraction >= 0.40, f"continuous non-zero values={total}; non-integer fraction={fraction:.2%}"


def plateau_check(lp_rows: list[dict[str, str]], constraints: list[dict[str, str]]) -> tuple[bool, str]:
    series = [
        (safe_int(row.get("year")), f(row.get("allocated_mtco2_per_year")))
        for row in lp_rows
        if row.get("scenario") == "policy_supported_effort"
        and row.get("objective") == "climate_constrained_profit_max"
        and row.get("climate_constraint") == "positive_net_avoided"
        and row.get("durable_target_mtco2_per_year") == ""
        and row.get("success") == "1"
    ]
    series = sorted((year, value) for year, value in series if math.isfinite(value))
    repeats = []
    for (year_a, value_a), (year_b, value_b) in zip(series, series[1:]):
        if abs(value_b - value_a) <= 1e-4 and abs(value_b) > EPS:
            repeats.append((year_a, year_b, value_b))
    if not repeats:
        return True, f"no unexplained plateau; series={[(y, round(v, 3)) for y, v in series]}"
    by_key = summarize_binding_constraints(constraints)
    explained = True
    details = []
    for _, year_b, value in repeats:
        key = (
            str(year_b),
            "policy_supported_effort",
            "climate_constrained_profit_max",
            "positive_net_avoided",
            "",
        )
        bind = by_key.get(key, {})
        has_binding = bind.get("binding_constraint_count", 0) > 0 or bind.get("positive_constraint_count", 0) > 0
        explained = explained and has_binding
        details.append(f"{year_b}:{round(value, 3)} Mt; {bind.get('binding_constraint_types', 'no binding record')}")
    return explained, "; ".join(details)


def profit_vs_climate_objective_diagnostic(lp_rows: list[dict[str, str]]) -> tuple[bool, str]:
    metrics = [
        "allocated_mtco2_per_year",
        "durable_allocated_mtco2_per_year",
        "net_avoided_allocated_mtco2e_per_year",
        "profit_busd_per_year",
    ]
    profit: dict[tuple[str, str], dict[str, str]] = {}
    climate: dict[tuple[str, str], dict[str, str]] = {}
    for row in lp_rows:
        if row.get("durable_target_mtco2_per_year"):
            continue
        key = (row.get("year", ""), row.get("scenario", ""))
        if row.get("objective") == "profit_max" and row.get("climate_constraint") == "none":
            profit[key] = row
        if row.get("objective") == "climate_constrained_profit_max" and row.get("climate_constraint") == "positive_net_avoided":
            climate[key] = row
    common = sorted(set(profit) & set(climate))
    identical = 0
    max_delta = 0.0
    for key in common:
        deltas = [abs(f(profit[key].get(metric), 0.0) - f(climate[key].get(metric), 0.0)) for metric in metrics]
        max_delta = max(max_delta, max(deltas, default=0.0))
        if all(delta <= 1e-6 for delta in deltas):
            identical += 1
    expected = len(ANNUAL_YEARS) * len(REQUIRED_SCENARIOS)
    ok = len(common) == expected and identical == expected
    return ok, (
        f"common year-scenario pairs={len(common)}/{expected}; identical pairs={identical}; "
        f"max metric delta={max_delta:.8f}; interpretation=positive-net-avoided constraint is non-binding"
    )


def carbon_ledger_check(core: list[dict[str, Any]]) -> tuple[bool, str]:
    required = {
        "end_of_life_release_mtco2_per_year",
        "recycled_carbon_mtco2_per_year",
        "removal_mtco2_per_year",
        "product_revenue_busd_per_year",
        "policy_revenue_busd_per_year",
        "h2_demand_mt_per_year",
        "low_carbon_power_demand_twh_per_year",
        "h2_embodied_power_twh_per_year",
        "storage_injection_mtco2_per_year",
        "ledger_unique_fate_mtco2_per_year",
        "ledger_unclassified_or_overlap_mtco2_per_year",
        "carbon_ledger_matched_allocation_fraction",
    }
    columns = set(core[0]) if core else set()
    missing = sorted(required - columns)
    bad = []
    matched_values = []
    for row in core:
        if str(row.get("success")) != "1":
            continue
        managed = f(row.get("managed_mtco2_per_year"), 0.0)
        durable = f(row.get("durable_mtco2_per_year"), 0.0)
        values = {field: f(row.get(field), 0.0) for field in required if field != "carbon_ledger_matched_allocation_fraction"}
        nonnegative_fields = {
            "end_of_life_release_mtco2_per_year",
            "recycled_carbon_mtco2_per_year",
            "removal_mtco2_per_year",
            "product_revenue_busd_per_year",
            "h2_demand_mt_per_year",
            "low_carbon_power_demand_twh_per_year",
            "h2_embodied_power_twh_per_year",
            "storage_injection_mtco2_per_year",
            "ledger_unique_fate_mtco2_per_year",
            "ledger_unclassified_or_overlap_mtco2_per_year",
        }
        matched = f(row.get("carbon_ledger_matched_allocation_fraction"), 1.0)
        matched_values.append(matched)
        if durable > managed + 1e-4 or any(values.get(field, 0.0) < -1e-6 for field in nonnegative_fields):
            bad.append(lp_case_key({key: str(value) for key, value in row.items()}))
        if values.get("storage_injection_mtco2_per_year", 0.0) > managed + 1e-4:
            bad.append(lp_case_key({key: str(value) for key, value in row.items()}) + ("storage>managed",))
    min_matched = min(matched_values) if matched_values else 1.0
    ok = not missing and not bad and min_matched >= 0.95
    return ok, f"missing={missing}; bad rows={len(bad)}; min matched allocation fraction={min_matched:.3f}"


def support_layer_source_hash_check() -> tuple[bool, str]:
    manifest = read_csv(CRED / "run_identity_manifest.csv")
    handcheck = read_csv(CRED / "product_capacity_unit_handcheck.csv")
    if not manifest:
        return False, "missing run_identity_manifest.csv"
    actual = {
        "source_lp_summary_hash": file_hash(OPT / "lp_deployment_summary.csv"),
        "source_lp_allocations_hash": file_hash(OPT / "lp_top_allocations.csv"),
        "source_final_matrix_hash": file_hash(OUT / "final_scenario_matrix.csv"),
    }
    first = manifest[0]
    mismatched = [key for key, value in actual.items() if first.get(key) != value]
    handcheck_ok = bool(handcheck) and all(str(row.get("pass")) == "1" for row in handcheck)
    support_mtime = min((CRED / name).stat().st_mtime for name in [
        "product_market_capacity_audit.csv",
        "lp_objective_comparison.csv",
        "policy_revenue_breakdown.csv",
        "run_identity_manifest.csv",
    ] if (CRED / name).exists())
    lp_mtime = max((OPT / "lp_deployment_summary.csv").stat().st_mtime, (OPT / "lp_top_allocations.csv").stat().st_mtime)
    timestamp_ok = support_mtime >= lp_mtime
    ok = not mismatched and handcheck_ok and timestamp_ok
    return ok, (
        f"hash mismatches={mismatched}; handcheck_ok={int(handcheck_ok)}; "
        f"timestamp_ok={int(timestamp_ok)}"
    )


def target_check(lp_rows: list[dict[str, str]], constraints: list[dict[str, str]]) -> tuple[bool, str]:
    rows = [
        row for row in lp_rows
        if row.get("year") == "2060"
        and row.get("scenario") == "policy_supported_effort"
        and row.get("objective") == "durable_target_min_cost"
        and row.get("climate_constraint") == "positive_net_avoided"
    ]
    targets = {f(row.get("durable_target_mtco2_per_year")) for row in rows if math.isfinite(f(row.get("durable_target_mtco2_per_year")))}
    by_key = summarize_binding_constraints(constraints)
    explainable = True
    details = []
    for target in sorted(REQUIRED_TARGETS):
        row = next((item for item in rows if abs(f(item.get("durable_target_mtco2_per_year")) - target) < EPS), None)
        if row is None:
            explainable = False
            details.append(f"{target:g}: missing")
            continue
        success = row.get("success") == "1"
        achieved = f(row.get("durable_allocated_mtco2_per_year"), 0.0)
        if success:
            ok = achieved + 1e-4 >= target
            detail = f"{target:g}: feasible achieved={achieved:.3f}"
        else:
            status = row.get("status", "").lower()
            key = lp_case_key(row)
            bind = by_key.get(key, {})
            ok = "infeasible" in status or bind.get("positive_constraint_count", 0) > 0
            detail = f"{target:g}: infeasible/explained; {bind.get('binding_constraint_types', 'constraint screen recorded')}"
        explainable = explainable and ok
        details.append(detail)
    return targets.issuperset(REQUIRED_TARGETS) and explainable, "; ".join(details)


def eor_dac_check() -> tuple[bool, str]:
    eor = read_csv(STRESS / "eor_oil_price_sensitivity.csv")
    eor_alloc = [f(row.get("allocated_mtco2_per_year"), 0.0) for row in eor]
    eor_durable = [f(row.get("durable_allocated_mtco2_per_year"), 0.0) for row in eor]
    eor_ok = bool(eor) and all(abs(value) <= EPS for value in eor_durable) and all(value >= -EPS for value in eor_alloc)

    expanded = read_json(MAP / "expanded_chain_summary.json", {})
    dac_margin = f(expanded.get("dac_margin_2060_usd_t"))
    dac_cost = f(expanded.get("dac_cost_2060_usd_t"))
    dac_credit = f(expanded.get("dac_policy_credit_2060_usd_t"))
    dac_ok = math.isfinite(dac_margin) and dac_margin < 0 and math.isfinite(dac_cost) and math.isfinite(dac_credit) and dac_cost > dac_credit
    return eor_ok and dac_ok, (
        f"EOR rows={len(eor)}, max durable={max(eor_durable) if eor_durable else math.nan:.4f}; "
        f"DAC margin={dac_margin:.1f}, cost={dac_cost:.1f}, policy credit={dac_credit:.1f}"
    )


def map_consistency_check(lp_rows: list[dict[str, str]]) -> tuple[bool, str]:
    summary = read_json(MAP / "summary.json", {})
    metrics = read_json(MAP / "city_metrics.json", {})
    html_path = ROOT / "docs" / "interactive_map_public" / "standalone_html" / "co2_interactive_map_standalone.html"
    html = html_path.read_text(encoding="utf-8", errors="replace") if html_path.exists() else ""
    lp_row = next(
        (
            row for row in lp_rows
            if row.get("year") == "2060"
            and row.get("scenario") == "policy_supported_effort"
            and row.get("objective") == "climate_constrained_profit_max"
            and row.get("climate_constraint") == "positive_net_avoided"
            and row.get("durable_target_mtco2_per_year") == ""
        ),
        None,
    )
    lp_managed = f(lp_row.get("allocated_mtco2_per_year")) if lp_row else math.nan
    map_managed = f(summary.get("managed_mtco2_2060"))
    no_unnamed = "unnamed city" not in json.dumps(metrics, ensure_ascii=False).lower() and "unnamed city" not in html.lower()
    stale_timeline = [
        city_id for city_id, city in metrics.items()
        if f(city.get("allocation_summary", {}).get("allocated_mtco2_per_year"), 0.0) <= 0
        and bool((city.get("timeline") or {}).get("2060"))
    ]
    boundaries = read_json(MAP / "city_boundaries.geojson", {"features": []})
    stale_boundary_margin = [
        feat.get("properties", {}).get("city_id")
        for feat in boundaries.get("features", [])
        if f(feat.get("properties", {}).get("allocated_mtco2_per_year_2060"), 0.0) <= 0
        and math.isfinite(f(feat.get("properties", {}).get("best_margin_2060")))
    ]
    positive_2060 = int(f(summary.get("positive_2060"), -1))
    allocated_cities_2060 = int(f(summary.get("allocated_cities_2060"), -2))
    ok = (
        math.isfinite(lp_managed)
        and math.isfinite(map_managed)
        and abs(lp_managed - map_managed) <= 1e-6
        and summary.get("city_count", 0) >= 150
        and no_unnamed
        and not stale_timeline
        and not stale_boundary_margin
        and positive_2060 == allocated_cities_2060
    )
    return ok, (
        f"LP managed 2060={lp_managed:.6f}; map managed={map_managed:.6f}; "
        f"map cities={summary.get('city_count')}; positive_2060={positive_2060}; "
        f"allocated_cities_2060={allocated_cities_2060}; stale unallocated timelines={len(stale_timeline)}; "
        f"stale boundary margins={len(stale_boundary_margin)}; "
        f"unnamed={not no_unnamed}; html exists={html_path.exists()}"
    )


def scenario_coverage_check(lp_rows: list[dict[str, str]], stress_defs: list[dict[str, str]]) -> tuple[bool, str]:
    lp_scenarios = {row.get("scenario") for row in lp_rows}
    stress_scenarios = {row.get("scenario") for row in stress_defs}
    missing_lp = sorted(REQUIRED_SCENARIOS - lp_scenarios)
    missing_stress = sorted(REQUIRED_SCENARIOS - stress_scenarios)
    expected_pairs = {(str(year), scenario) for year in ANNUAL_YEARS for scenario in REQUIRED_SCENARIOS}
    profit_pairs = {
        (row.get("year"), row.get("scenario"))
        for row in lp_rows
        if row.get("objective") == "profit_max"
        and row.get("climate_constraint") == "none"
        and row.get("durable_target_mtco2_per_year") == ""
    }
    climate_pairs = {
        (row.get("year"), row.get("scenario"))
        for row in lp_rows
        if row.get("objective") == "climate_constrained_profit_max"
        and row.get("climate_constraint") == "positive_net_avoided"
        and row.get("durable_target_mtco2_per_year") == ""
    }
    target_rows_positive = [
        row for row in lp_rows
        if row.get("scenario") == "policy_supported_effort"
        and row.get("objective") == "durable_target_min_cost"
        and row.get("climate_constraint") == "positive_net_avoided"
        and math.isfinite(f(row.get("durable_target_mtco2_per_year")))
    ]
    target_rows_none = [
        row for row in lp_rows
        if row.get("scenario") == "policy_supported_effort"
        and row.get("objective") == "durable_target_min_cost"
        and row.get("climate_constraint") == "none"
        and math.isfinite(f(row.get("durable_target_mtco2_per_year")))
    ]
    target_pairs_positive = {
        (row.get("year"), round(f(row.get("durable_target_mtco2_per_year")), 6))
        for row in target_rows_positive
    }
    target_pairs_none = {
        (row.get("year"), round(f(row.get("durable_target_mtco2_per_year")), 6))
        for row in target_rows_none
    }
    expected_targets = {(str(year), target) for year in ANNUAL_YEARS for target in REQUIRED_TARGETS}
    missing_profit_pairs = sorted(expected_pairs - profit_pairs)[:8]
    missing_climate_pairs = sorted(expected_pairs - climate_pairs)[:8]
    missing_positive_targets = sorted(expected_targets - target_pairs_positive)[:8]
    missing_none_targets = sorted(expected_targets - target_pairs_none)[:8]
    baseline = any(
        row.get("year") == "2030"
        and row.get("scenario") == "commodity_only_no_support"
        and row.get("objective") == "climate_constrained_profit_max"
        and row.get("climate_constraint") == "positive_net_avoided"
        for row in lp_rows
    )
    ok = (
        not missing_lp
        and not missing_stress
        and baseline
        and not missing_profit_pairs
        and not missing_climate_pairs
        and not missing_positive_targets
        and not missing_none_targets
    )
    return ok, (
        f"LP scenarios={len(lp_scenarios)}; stress scenarios={len(stress_scenarios)}; "
        f"missing LP={missing_lp}; missing stress={missing_stress}; current-baseline proxy row={int(baseline)}; "
        f"profit_max/none pairs={len(profit_pairs)}/{len(expected_pairs)} missing_sample={missing_profit_pairs}; "
        f"climate_positive pairs={len(climate_pairs)}/{len(expected_pairs)} missing_sample={missing_climate_pairs}; "
        f"durable targets positive={len(target_pairs_positive)}/{len(expected_targets)} missing_sample={missing_positive_targets}; "
        f"durable targets none={len(target_pairs_none)}/{len(expected_targets)} missing_sample={missing_none_targets}"
    )


def physical_sanity_check(lp_rows: list[dict[str, str]], allocations: list[dict[str, str]]) -> tuple[bool, str]:
    bad_summary = []
    for row in lp_rows:
        if row.get("success") != "1":
            continue
        managed = f(row.get("allocated_mtco2_per_year"), 0.0)
        durable = f(row.get("durable_allocated_mtco2_per_year"), 0.0)
        negative_net = f(row.get("negative_net_avoided_allocated_mtco2_per_year"), 0.0)
        if managed < -EPS or durable < -EPS or negative_net < -EPS or durable > managed + 1e-4:
            bad_summary.append(lp_case_key(row))
    bad_alloc = [
        lp_case_key(row) + (row.get("source_id", ""), row.get("destination_id", ""))
        for row in allocations
        if f(row.get("allocated_mtco2_per_year"), 0.0) < -EPS
    ]
    expected_allocation_pairs: dict[tuple[str, str], set[tuple[str, str]]] = {}
    observed_allocation_pairs: dict[tuple[str, str], set[tuple[str, str]]] = {}
    for objective, climate in (
        ("profit_max", "none"),
        ("climate_constrained_profit_max", "positive_net_avoided"),
    ):
        key = (objective, climate)
        expected_allocation_pairs[key] = {
            (row.get("year", ""), row.get("scenario", ""))
            for row in lp_rows
            if row.get("objective") == objective
            and row.get("climate_constraint") == climate
            and row.get("durable_target_mtco2_per_year") == ""
            and row.get("success") == "1"
            and f(row.get("allocated_mtco2_per_year"), 0.0) > EPS
        }
        observed_allocation_pairs[key] = {
            (row.get("year", ""), row.get("scenario", ""))
            for row in allocations
            if row.get("objective") == objective
            and row.get("climate_constraint") == climate
            and f(row.get("allocated_mtco2_per_year"), 0.0) > EPS
        }
    allocation_missing = {
        key: sorted(expected_allocation_pairs[key] - observed_allocation_pairs[key])[:8]
        for key in expected_allocation_pairs
    }
    target_success = [
        row for row in lp_rows
        if row.get("objective") == "durable_target_min_cost"
        and row.get("success") == "1"
        and f(row.get("allocated_mtco2_per_year"), 0.0) > EPS
    ]
    rounded_ok, rounded_detail = continuous_not_overrounded(lp_rows)
    allocation_ok = all(not missing for missing in allocation_missing.values()) and not target_success
    ok = not bad_summary and not bad_alloc and rounded_ok and allocation_ok
    allocation_detail = "; ".join(
        f"{key[0]}/{key[1]} allocation pairs={len(observed_allocation_pairs[key])}/{len(expected_allocation_pairs[key])}"
        for key in expected_allocation_pairs
    )
    return ok, (
        f"bad summaries={len(bad_summary)}; bad allocation rows={len(bad_alloc)}; {rounded_detail}; "
        f"{allocation_detail}; durable-target positive allocation rows expected={len(target_success)}; "
        f"missing allocation samples={allocation_missing}"
    )


def constraint_family_check(constraints: list[dict[str, str]]) -> tuple[bool, str]:
    required = {
        "source_availability",
        "destination_capacity",
        "product_market_capacity",
        "regional_green_h2_supply",
        "regional_low_carbon_power",
        "regional_water",
        "storage_basin_annual_injection",
        "transport_corridor_capacity",
        "saf_certified_offtake_capacity",
        "saf_refinery_integration_capacity",
        "mineral_feedstock_availability",
        "mineral_construction_market_capacity",
        "storage_well_drilling_capacity",
        "storage_pressure_risk_budget",
    }
    present = {row.get("constraint_type") for row in constraints}
    missing = sorted(required - present)
    detail_parts = []
    ok = not missing
    for ctype in sorted(required):
        rows = [row for row in constraints if row.get("constraint_type") == ctype]
        positive = sum(1 for row in rows if f(row.get("resource_used"), 0.0) > EPS)
        limit_unique = len(unique_numeric(rows, "resource_limit"))
        years = {row.get("year") for row in rows}
        active = bool(rows) and len(years) >= 3 and limit_unique >= 2 and positive > 0
        if ctype not in {"source_availability", "destination_capacity"}:
            ok = ok and active
        detail_parts.append(f"{ctype}: rows={len(rows)}, positive={positive}, unique limits={limit_unique}")
    return ok, "; ".join(detail_parts)


def evidence_mix_check(allocations: list[dict[str, str]]) -> tuple[bool, str]:
    grades = {row.get("result_evidence_grade", "") for row in allocations if f(row.get("allocated_mtco2_per_year"), 0.0) > EPS}
    outlets = {row.get("outlet_type", "") for row in allocations if f(row.get("allocated_mtco2_per_year"), 0.0) > EPS}
    required_columns = {
        "outlet_type",
        "result_evidence_grade",
        "product_revenue_usd_per_tco2",
        "policy_revenue_usd_per_tco2",
        "capture_cost_usd_per_tco2",
        "transport_cost_usd_per_tco2",
        "h2_cost_usd_per_tco2",
        "low_carbon_electricity_cost_usd_per_tco2",
    }
    columns = set(allocations[0]) if allocations else set()
    ok = bool(allocations) and required_columns.issubset(columns) and len(grades) >= 2 and len(outlets) >= 2
    return ok, f"columns missing={sorted(required_columns - columns)}; grades={sorted(grades)}; outlets={sorted(outlets)}"


def figure_data_freshness_check() -> tuple[bool, str]:
    manifest = read_csv(CRED / "figure_data_manifest.csv")
    if not manifest:
        return False, "missing figure data manifest"
    missing = []
    stale = []
    for row in manifest:
        rel = row.get("source_data_file") or row.get("source_file") or row.get("file") or ""
        if not rel:
            continue
        path = ROOT / rel
        if not path.exists():
            missing.append(rel)
        elif row.get("file_hash") and row.get("file_hash") != file_hash(path):
            stale.append(rel)
    return not missing and not stale, f"manifest rows={len(manifest)}; missing={missing[:5]}; stale={stale[:5]}"


def year_set(rows: list[dict[str, str]], column: str = "year") -> set[int]:
    return {safe_int(row.get(column)) for row in rows if safe_int(row.get(column))}


def annual_optimistic_proxy_check() -> tuple[bool, str]:
    """Check the stricter handoff requirement: model inputs and outputs are annual.

    The older final regression is allowed to remain a milestone-year gate, but
    it no longer earns full readiness unless the optimistic-proxy annual layer
    exists for every year from 2030 through 2060.
    """

    expected = set(ANNUAL_YEARS)
    input_missing: list[str] = []
    for year in ANNUAL_YEARS:
        for rel in (
            f"data/spatial_destinations_optimistic_proxy_{year}.csv",
            f"data/hourly_energy_profiles_optimistic_proxy_{year}.csv",
        ):
            if not (ROOT / rel).exists():
                input_missing.append(rel)

    annual_tables = {
        "product_prices": ROOT / "data" / "product_prices_optimistic_proxy.csv",
        "policy_rules": ROOT / "data" / "policy_eligibility_rules_optimistic_proxy.csv",
        "technology": ROOT / "data" / "technology_scenarios_optimistic_proxy.csv",
        "finance": ROOT / "data" / "finance_assumptions_optimistic_proxy.csv",
        "reliability": ROOT / "data" / "technology_reliability_optimistic_proxy.csv",
        "effort": ROOT / "data" / "optimistic_proxy_effort_scenario_annual_2030_2060.csv",
    }
    table_year_coverage: dict[str, int] = {}
    table_missing_years: dict[str, list[int]] = {}
    for name, path in annual_tables.items():
        rows = read_csv(path)
        years = year_set(rows, "year") | year_set(rows, "run_year") | year_set(rows, "start_year")
        table_year_coverage[name] = len(years)
        missing = sorted(expected - years)
        if missing:
            table_missing_years[name] = missing[:6]

    output_missing: list[str] = []
    output_small: list[str] = []
    annual_output_dir = ROOT / "output" / "optimistic_proxy"
    for year in ANNUAL_YEARS:
        for suffix in ("all_climate", "net_positive"):
            path = annual_output_dir / f"profit_detail_optimistic_proxy_{year}_{suffix}.csv"
            if not path.exists():
                output_missing.append(path.name)
            elif path.stat().st_size < 1024:
                output_small.append(path.name)

    combined_required = [
        "profit_detail_optimistic_proxy_2030_2060_all_climate.csv",
        "profit_detail_optimistic_proxy_2030_2060_net_positive.csv",
        "optimistic_proxy_pathway_summary_annual_2030_2060.csv",
        "optimistic_proxy_run_metrics_annual_2030_2060.csv",
        "optimistic_proxy_route_frontier_annual_2030_2060.csv",
    ]
    combined_missing = [
        name for name in combined_required if not (annual_output_dir / name).exists()
    ]

    per_year_ok = not input_missing and not output_missing and not output_small
    annual_tables_ok = not table_missing_years and all(
        count == len(ANNUAL_YEARS) for count in table_year_coverage.values()
    )
    combined_ok = not combined_missing
    ok = per_year_ok and annual_tables_ok and combined_ok
    detail = (
        f"annual inputs missing={len(input_missing)}; annual table coverage={table_year_coverage}; "
        f"table missing years={table_missing_years}; output missing={output_missing[:8]}; "
        f"small outputs={output_small[:8]}; combined missing={combined_missing}"
    )
    return ok, detail


def colleague_support_layer_check() -> tuple[bool, str]:
    """Check that the colleague handoff was integrated without changing truth hierarchy.

    The copied AI layer is allowed to support QA, imputation, and surrogate
    checks. It must not become the source of LP truth, so this gate verifies
    that the layer is registered with explicit label-quality caveats and that
    final annual outputs remain the active model source.
    """

    required_docs = [
        "FULL_HANDOFF_TO_NEXT_MODELER_20260512.md",
        "annual_2030_2060_integration_and_credibility_todo_20260512.md",
        "optimistic_proxy_main_model_integration_guide_20260512.md",
        "model_optimization_and_storyline_from_thread_019d7abf_20260512.md",
        "joule_manuscript_figure_si_guide_20260511.md",
    ]
    missing_docs = [name for name in required_docs if not (DOCS / name).exists()]

    required_real = [
        "real_data_supplements_manifest.csv",
        "annual_real_market_stress_features.csv",
        "eia_energy_price_series.csv",
        "worldbank_commodity_prices_monthly_long.csv",
        "worldbank_carbon_pricing_prices_long.csv",
    ]
    missing_real = [name for name in required_real if not (REAL_SUPPLEMENTS / name).exists()]
    real_manifest_rows = read_csv(REAL_SUPPLEMENTS / "real_data_supplements_manifest.csv")

    required_support_scripts = [
        "download_real_data_supplements.py",
        "build_reviewer_enhanced_model_inputs.py",
        "build_optimistic_proxy_model_inputs.py",
        "train_ai_enhancement_layer.py",
    ]
    missing_scripts = [name for name in required_support_scripts if not (SUPPORT_SCRIPTS / name).exists()]

    ai_inventory = read_csv(AI / "ai_enhancement_model_inventory.csv")
    ai_model_files = list((AI / "models").glob("*")) if (AI / "models").exists() else []
    ai_prediction_files = list((AI / "predictions").glob("*")) if (AI / "predictions").exists() else []
    caveated = [
        row for row in ai_inventory
        if any(
            token in (row.get("label_quality", "") + " " + row.get("notes", "")).lower()
            for token in (
                "proxy",
                "not external",
                "internal",
                "not measured",
                "not reservoir",
                "not project",
                "emulator",
                "not a legal",
            )
        )
    ]
    ai_ok = (
        len(ai_inventory) >= 15
        and len(ai_model_files) >= 10
        and len(ai_prediction_files) >= 10
        and len(caveated) == len(ai_inventory)
    )

    final_annual_exists = (
        (ROOT / "output" / "optimistic_proxy" / "optimistic_proxy_run_metrics_annual_2030_2060.csv").exists()
        and (ROOT / "output" / "optimistic_proxy" / "optimistic_proxy_pathway_summary_annual_2030_2060.csv").exists()
    )

    ok = (
        not missing_docs
        and not missing_real
        and len(real_manifest_rows) >= 5
        and not missing_scripts
        and ai_ok
        and final_annual_exists
    )
    detail = (
        f"missing_docs={missing_docs}; real_manifest_rows={len(real_manifest_rows)}; "
        f"missing_real={missing_real}; missing_support_scripts={missing_scripts}; "
        f"ai_inventory_rows={len(ai_inventory)}; ai_models={len(ai_model_files)}; "
        f"ai_predictions={len(ai_prediction_files)}; caveated_ai_rows={len(caveated)}; "
        f"final_annual_outputs_present={final_annual_exists}; "
        "AI registered as QA/surrogate support, not LP truth source"
    )
    return ok, detail


def write_report(score_rows: list[dict[str, Any]], core: list[dict[str, Any]], dynamic: list[dict[str, Any]]) -> None:
    total = sum(int(row["score"]) for row in score_rows)
    max_score = sum(int(row["points"]) for row in score_rows)
    status = "pass" if total == max_score and all(int(row["pass"]) for row in score_rows) else "revise"
    robust = [
        row for row in core
        if row.get("year") == "2060"
        and row.get("objective") == "climate_constrained_profit_max"
        and row.get("climate_constraint") == "positive_net_avoided"
        and row.get("durable_target_mtco2_per_year") == ""
        and str(row.get("success")) == "1"
    ]
    robust_sorted = sorted(robust, key=lambda row: f(row.get("managed_mtco2_per_year")), reverse=True)
    optimistic = next((row for row in robust if row.get("scenario") == "policy_supported_effort"), {})
    commodity = next((row for row in robust if row.get("scenario") == "commodity_only_no_support"), {})
    exit_case = next((row for row in robust if row.get("scenario") == "policy_exit_green_premium"), {})

    lines = [
        "# Final multi-scenario regression report",
        "",
        f"Overall score: {total}/{max_score}.",
        f"Readiness: {status}.",
        "",
        "## Gate Scorecard",
        "",
        "| Check | Pass | Score | Evidence |",
        "|---|---:|---:|---|",
    ]
    for row in score_rows:
        lines.append(f"| {row['check']} | {row['pass']} | {row['score']}/{row['points']} | {row['evidence']} |")

    lines.extend(
        [
            "",
            "## Core 2060 Interpretation",
            "",
            (
                "The policy-supported positive-net-avoided case manages "
                f"{optimistic.get('managed_mtco2_per_year', 'NA')} MtCO2 yr-1, retains "
                f"{optimistic.get('durable_mtco2_per_year', 'NA')} MtCO2 yr-1 durably, and yields "
                f"{optimistic.get('profit_busd_per_year', 'NA')} BUSD yr-1 in the final LP output."
            ),
            (
                "Policy exit and commodity-only cases are retained as stress checks rather than optimistic conclusions. "
                f"Policy exit manages {exit_case.get('managed_mtco2_per_year', 'NA')} MtCO2 yr-1; commodity-only manages "
                f"{commodity.get('managed_mtco2_per_year', 'NA')} MtCO2 yr-1 under the same climate-constrained objective."
            ),
            (
                "The final annual matrix contains three parallel chains: profit_max/none and "
                "climate_constrained_profit_max/positive_net_avoided for every year-scenario pair, plus "
                "durable_target_min_cost rows for 80, 100, 250, 500 and 1000 MtCO2 yr-1 targets under both "
                "none and positive-net-avoided climate constraints."
            ),
            "",
            "## Robust Versus Conditional Conclusions",
            "",
            "Robust: EOR is an oil-price overlay and is not counted as durable CO2 service; DAC remains a fallback/removal route rather than cheap feedstock; source pools, destination capacities, electricity, grid intensity, hydrogen, carbon value, and capture controls are time-dependent.",
            "Conditional: profitable utilization windows depend on policy-supported product prices, hydrogen and electricity learning, product offtake, hub scale, and storage/wellfield constraints. The model therefore supports selected city-route windows, not indiscriminate national CO2 utilization.",
            "",
            "## Dynamic Parameters Checked",
            "",
            "| Parameter | Pass | 2030 | 2060 | Unique values | Interpretation |",
            "|---|---:|---:|---:|---:|---|",
        ]
    )
    for row in dynamic:
        lines.append(
            f"| {row['parameter']} | {row['pass']} | {row['2030']} | {row['2060']} | {row['unique_values']} | {row['interpretation']} |"
        )
    lines.extend(
        [
            "",
            "## 2060 Scenario Ranking",
            "",
            "| Scenario | Managed MtCO2 yr-1 | Durable MtCO2 yr-1 | Profit BUSD yr-1 | Binding constraint types |",
            "|---|---:|---:|---:|---|",
        ]
    )
    for row in robust_sorted:
        lines.append(
            f"| {row.get('scenario')} | {row.get('managed_mtco2_per_year')} | {row.get('durable_mtco2_per_year')} | {row.get('profit_busd_per_year')} | {row.get('binding_constraint_types')} |"
        )
    (DOCS / "final_multiscenario_regression_report_20260512.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    lp_rows = read_csv(OPT / "lp_deployment_summary.csv")
    allocations = read_csv(OPT / "lp_top_allocations.csv")
    constraints = read_csv(OPT / "lp_constraint_binding_report.csv")
    stress_defs = read_csv(STRESS / "shock_definitions.csv")

    ledger = build_carbon_ledger(allocations)
    core = build_core_metrics(lp_rows, constraints, ledger)
    dynamic_rows, dynamic_flags = build_dynamic_parameter_checks()
    route_mix = group_allocations(allocations, "category")
    outlet_mix = group_allocations(allocations, "outlet_type")
    evidence_mix = group_allocations(allocations, "result_evidence_grade")

    scenario_ok, scenario_ev = scenario_coverage_check(lp_rows, stress_defs)
    physical_ok, physical_ev = physical_sanity_check(lp_rows, allocations)
    constraint_ok, constraint_ev = constraint_family_check(constraints)
    target_ok, target_ev = target_check(lp_rows, constraints)
    plateau_ok, plateau_ev = plateau_check(lp_rows, constraints)
    map_ok, map_ev = map_consistency_check(lp_rows)
    eor_dac_ok, eor_dac_ev = eor_dac_check()
    evidence_ok, evidence_ev = evidence_mix_check(allocations)
    figure_ok, figure_ev = figure_data_freshness_check()
    annual_ok, annual_ev = annual_optimistic_proxy_check()
    support_ok, support_ev = colleague_support_layer_check()
    objective_ok, objective_ev = profit_vs_climate_objective_diagnostic(lp_rows)
    ledger_ok, ledger_ev = carbon_ledger_check(core)
    support_hash_ok, support_hash_ev = support_layer_source_hash_check()

    score_rows = [
        pass_row("annual optimistic-proxy 2030-2060 completeness", 12, annual_ok, annual_ev),
        pass_row("colleague handoff, real-data and AI support layer integrated", 8, support_ok, support_ev),
        pass_row("profit-vs-climate objective diagnostic is explicit", 8, objective_ok, objective_ev),
        pass_row("scenario matrix coverage", 12, scenario_ok, scenario_ev),
        pass_row("scenario-level carbon accounting ledger", 12, ledger_ok, ledger_ev),
        pass_row(
            "time-varying source, destination, energy and policy controls",
            12,
            all(dynamic_flags.values()),
            "; ".join(f"{key}={int(value)}" for key, value in dynamic_flags.items()),
        ),
        pass_row("LP physical sanity and decimal precision", 12, physical_ok, physical_ev),
        pass_row("spatial/resource constraint families active", 12, constraint_ok, constraint_ev),
        pass_row("durable target feasibility is explained", 10, target_ok, target_ev),
        pass_row("managed CO2 plateau is either absent or constraint-bound", 8, plateau_ok, plateau_ev),
        pass_row("interactive map matches final LP", 10, map_ok, map_ev),
        pass_row("EOR and DAC accounting discipline", 8, eor_dac_ok, eor_dac_ev),
        pass_row("allocation evidence and outlet mix present", 8, evidence_ok, evidence_ev),
        pass_row("figure-data manifest points to current outputs", 8, figure_ok, figure_ev),
        pass_row("support layer source hashes and product unit handcheck", 8, support_hash_ok, support_hash_ev),
    ]

    OUT.mkdir(parents=True, exist_ok=True)
    write_csv(OUT / "scenario_core_metrics.csv", core)
    write_csv(OUT / "scenario_route_outlet_mix.csv", outlet_mix)
    write_csv(OUT / "scenario_route_category_mix.csv", route_mix)
    write_csv(OUT / "scenario_evidence_mix.csv", evidence_mix)
    write_csv(OUT / "scenario_binding_constraints.csv", binding_constraint_rows(constraints))
    write_csv(OUT / "scenario_city_route_allocations.csv", allocation_detail_rows(allocations, load_city_lookup()))
    write_csv(OUT / "dynamic_parameter_checks.csv", dynamic_rows)
    write_csv(OUT / "anomaly_checks.csv", score_rows)
    write_csv(OUT / "final_scenario_matrix.csv", core)
    write_csv(DOCS / "final_multiscenario_regression_scorecard_20260512.csv", score_rows)
    write_report(score_rows, core, dynamic_rows)

    total = sum(int(row["score"]) for row in score_rows)
    max_score = sum(int(row["points"]) for row in score_rows)
    print(f"final_multiscenario_regression: {total}/{max_score}")
    for row in score_rows:
        print(f"- {row['check']}: {'PASS' if row['pass'] else 'FAIL'} ({row['score']}/{row['points']})")
    if total != max_score or any(not int(row["pass"]) for row in score_rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
