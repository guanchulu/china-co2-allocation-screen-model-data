"""Run annual optimistic-proxy profitability, LP, QA and map-summary outputs.

This is the annual layer requested by the 2026-05-12 credibility TODO. It does
not replace the measured/current-data screening layer; it provides a transparent
upper-bound sensitivity with annual inputs and outputs from 2030 through 2060.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "scripts"
SRC = ROOT / "src"
for path in (SCRIPT_DIR, SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import optimize_and_uncertainty_screen as opt  # noqa: E402
from analyze_market_stress_scenarios import (  # noqa: E402
    STRESS_SCENARIOS,
    f,
    load_capacities,
)
from co2alloc.cli import _apply_policy_source  # noqa: E402
from co2alloc.hourly import load_hourly_profiles  # noqa: E402
from co2alloc.learning import load_learning_rows  # noqa: E402
from co2alloc.profitability import (  # noqa: E402
    city_profit_recommendations,
    load_profitability_assumptions,
    profit_scan,
)
from co2alloc.spatial import (  # noqa: E402
    generate_spatial_candidates,
    load_destinations,
    load_hubs,
    load_sources,
    load_transport_modes,
)
from run_china2060_optimistic_profitability import (  # noqa: E402
    INPUT_DIR,
    SOURCE_JOIN,
    optimistic_destinations,
    scenario_for_effort,
    summarize_pathways,
    summarize_year,
)
from temporal_scenario import (  # noqa: E402
    destination_capacity_summary_rows,
    scale_destinations_for_year,
    scale_sources_for_year,
    scale_transport_modes_for_year,
    source_capacity_summary_rows,
)


DATA = ROOT / "data"
OUT = ROOT / "output" / "optimistic_proxy"
MAP_DATA = ROOT / "docs" / "interactive_map" / "data"

YEARS = list(range(2030, 2061))
SCENARIO_NAME = "optimistic_proxy"
SCENARIO_TYPE = "upper_bound_sensitivity"
ASSUMPTION_LEVEL = "proxy_not_observed"
INCLUDE_ALL_LCA = -1_000_000.0

PRODUCT_PRICES = DATA / "product_prices_optimistic_proxy.csv"
POLICY_RULES = DATA / "policy_eligibility_rules_optimistic_proxy.csv"
LEARNING = DATA / "technology_scenarios_optimistic_proxy.csv"
RELIABILITY = DATA / "technology_reliability_optimistic_proxy.csv"
FINANCE = DATA / "finance_assumptions_optimistic_proxy.csv"
EFFORT = DATA / "optimistic_proxy_effort_scenario_annual_2030_2060.csv"

REQUIRED_DETAIL_FIELDS = [
    "run_year",
    "pathway",
    "technology_family",
    "product",
    "source_id",
    "destination_id",
    "deployable_mtco2_per_year",
    "margin_usd_per_tco2",
    "annual_margin_musd_per_year",
    "risk_adjusted_gross_cost_usd_per_tco2",
    "product_revenue_usd_per_tco2",
    "policy_revenue_usd_per_tco2",
    "adjusted_net_avoided_tco2e_per_tco2",
    "net_durable_retained_kgco2e_per_tco2",
    "co2_end_of_life_release_kg_per_tco2",
    "negative_net_avoided_flag",
    "profitable_but_climate_negative_flag",
    "policy_ids",
    "mrv_schemes",
    "policy_accounting_mode",
    "hourly_profile_method",
]

TARGETS = [80.0, 100.0, 250.0, 500.0, 1000.0]
SCENARIO_MAP = {
    "baseline": "commodity_only_no_support",
    "reviewer_enhanced_conservative": "slow_clean_energy_high_h2",
    "optimistic_proxy": "policy_supported_effort",
    "policy_exit": "policy_exit_green_premium",
    "accelerated_clean_energy": "accelerated_clean_energy_low_h2",
    "weak_product_markets": "weak_product_markets",
    "strong_product_markets_hub_scale": "strong_product_markets_hub_scale",
    "strict_storage_pressure": "strict_storage_pressure_slow_wells",
    "war_energy_shock": "war_energy_security_shock",
    "earthquake_pipeline_disruption": "earthquake_pipeline_disruption",
    "pandemic_demand_slump": "pandemic_demand_slump",
    "compound_stress": "compound_stress_no_support",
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


def effort_rows() -> dict[int, dict[str, Any]]:
    rows = {}
    for row in read_csv(EFFORT):
        parsed = {key: (float(value) if value not in {"", None} and key not in {"scenario_name", "scenario_type", "assumption_level", "evidence_basis", "source_url"} else value) for key, value in row.items()}
        rows[int(row["year"])] = parsed
    return rows


def price_table() -> dict[tuple[int, str], dict[str, float]]:
    table: dict[tuple[int, str], dict[str, float]] = {}
    for row in read_csv(PRODUCT_PRICES):
        table[(int(row["year"]), row["product"])] = {
            "low": f(row.get("price_low_usd_per_kg")),
            "base": f(row.get("price_base_usd_per_kg")),
            "high": f(row.get("price_high_usd_per_kg")),
            "volume_limit_mt_product": f(row.get("volume_limit_t_per_year")) / 1_000_000.0,
        }
    return table


def sigmoid_probability(value: float, width: float) -> float:
    width = max(1e-6, width)
    x = max(-60.0, min(60.0, value / width))
    return 1.0 / (1.0 + math.exp(-x))


def evidence_grade_for(row: dict[str, Any]) -> tuple[str, str]:
    pathway = str(row.get("pathway", ""))
    family = str(row.get("technology_family", ""))
    if pathway == "geological_storage":
        return "B/C", "storage_proxy_requires_reservoir_simulation"
    if pathway == "mineralization":
        return "B/C", "mineral_market_and_material_standard_proxy"
    if pathway.endswith("_saf") or row.get("product") == "sustainable_aviation_fuel":
        return "C/D", "saf_premium_and_process_package_proxy"
    if family == "electrochemical":
        return "C/D", "electrochemical_lifetime_scaleup_proxy"
    if family == "photochemical":
        return "D", "photochemical_lifetime_nonbankable_proxy"
    if row.get("source_type") == "dac":
        return "C/D", "dac_cost_and_energy_proxy"
    return "C", "screening_model_proxy"


def uncertainty_envelope(row: dict[str, Any]) -> dict[str, Any]:
    margin = f(row.get("margin_usd_per_tco2"))
    product = abs(f(row.get("product_revenue_usd_per_tco2"))) * 0.22
    policy = abs(f(row.get("policy_revenue_usd_per_tco2"))) * 0.30
    h2 = abs(f(row.get("h2_kg_per_tco2")) * f(row.get("h2_price_usd_per_kg"))) * 0.25
    transport = abs(f(row.get("transport_cost_usd_per_tco2"))) * 0.25
    capture = abs(f(row.get("capture_cost_usd_per_tco2"))) * 0.16
    reliability = abs(f(row.get("reliability_cost_usd_per_tco2"))) * 0.35
    grade, _ = evidence_grade_for(row)
    evidence_extra = 12.0 if grade == "B/C" else 24.0 if grade == "C" else 42.0
    sigma = max(5.0, math.sqrt(product**2 + policy**2 + h2**2 + transport**2 + capture**2 + reliability**2) + evidence_extra)
    net = f(row.get("adjusted_net_avoided_tco2e_per_tco2"))
    net_width = 0.18 if grade in {"B/C", "C"} else 0.35
    return {
        "p05_margin_usd_per_tco2": round(margin - 1.645 * sigma, 4),
        "p50_margin_usd_per_tco2": round(margin, 4),
        "p95_margin_usd_per_tco2": round(margin + 1.645 * sigma, 4),
        "p_positive_margin": round(sigmoid_probability(margin, sigma), 5),
        "p_positive_net_avoided": round(sigmoid_probability(net, net_width), 5),
    }


def augment_record(row: dict[str, Any], year: int) -> dict[str, Any]:
    out = dict(row)
    grade, limitation = evidence_grade_for(out)
    net_durable_kg = f(out.get("net_durable_retained_kgco2e_per_tco2"))
    eol_kg = f(out.get("co2_end_of_life_release_kg_per_tco2"))
    utilized_kg = f(out.get("co2_utilized_kg_per_tco2"))
    out.update(
        {
            "run_year": year,
            "scenario_name": SCENARIO_NAME,
            "scenario_type": SCENARIO_TYPE,
            "assumption_level": ASSUMPTION_LEVEL,
            "input_evidence_grade": grade,
            "result_evidence_grade": out.get("result_evidence_grade") or grade,
            "limitation_tag": limitation,
            "managed_co2_kg_per_tco2": 1000.0,
            "durable_retained_co2_kg_per_tco2": max(0.0, net_durable_kg),
            "net_avoided_co2e_kg_per_tco2": f(out.get("adjusted_net_avoided_tco2e_per_tco2")) * 1000.0,
            "end_of_life_release_kg_per_tco2": eol_kg,
            "recycled_carbon_kg_per_tco2": max(0.0, utilized_kg - max(0.0, net_durable_kg)),
            "removal_kg_per_tco2": max(0.0, net_durable_kg) if str(out.get("source_type")) == "dac" else 0.0,
        }
    )
    out.update(uncertainty_envelope(out))
    return out


def add_meta(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    out.setdefault("run_year", out.get("year"))
    out.setdefault("scenario_name", SCENARIO_NAME)
    out.setdefault("scenario_type", SCENARIO_TYPE)
    out.setdefault("assumption_level", ASSUMPTION_LEVEL)
    return out


def load_assumptions() -> Any:
    kwargs: dict[str, Path] = {
        "product_prices": PRODUCT_PRICES,
        "policy_rules": POLICY_RULES,
        "finance": FINANCE,
        "reliability": RELIABILITY,
    }
    if SOURCE_JOIN.exists():
        kwargs["source_prefecture_joins"] = SOURCE_JOIN
    return load_profitability_assumptions(**kwargs)


def annual_profit_scans() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    efforts = effort_rows()
    sources = load_sources(INPUT_DIR / "spatial_sources_real.csv")
    base_destinations = load_destinations(INPUT_DIR / "spatial_destinations_real.csv")
    modes = load_transport_modes(DATA / "transport_modes.csv")
    hubs = load_hubs(INPUT_DIR / "hubs_real.csv")
    learning = load_learning_rows(LEARNING)
    assumptions = load_assumptions()

    all_combined: list[dict[str, Any]] = []
    net_positive_combined: list[dict[str, Any]] = []
    pathway_rows: list[dict[str, Any]] = []
    run_metrics: list[dict[str, Any]] = []
    source_capacity_rows: list[dict[str, Any]] = []
    destination_capacity_rows: list[dict[str, Any]] = []

    for year in YEARS:
        effort = efforts[year]
        base = scenario_for_effort(effort).with_updates(
            min_net_avoided_kgco2e_per_tco2=INCLUDE_ALL_LCA
        )
        year_sources = scale_sources_for_year(sources, year)
        destinations_path = DATA / f"spatial_destinations_optimistic_proxy_{year}.csv"
        hourly_path = DATA / f"hourly_energy_profiles_optimistic_proxy_{year}.csv"
        if destinations_path.exists():
            destinations = load_destinations(destinations_path)
        else:
            destinations = optimistic_destinations(base_destinations, effort)
            destinations = scale_destinations_for_year(destinations, year)
        destinations = _apply_policy_source(destinations, base, "cli")
        year_modes = scale_transport_modes_for_year(modes, year)
        hourly = load_hourly_profiles(hourly_path if hourly_path.exists() else INPUT_DIR / "hourly_energy_profiles_real.csv")
        source_capacity_rows.extend(add_meta(row) for row in source_capacity_summary_rows(sources, year))
        destination_capacity_rows.extend(add_meta(row) for row in destination_capacity_summary_rows(base_destinations, year))

        candidates = generate_spatial_candidates(
            year_sources,
            destinations,
            year_modes,
            base=base,
            max_distance_km=1500.0,
            hubs=hubs,
            hourly_profiles=hourly,
            learning_rows=learning,
            technology_year=year,
        )
        records = [
            augment_record(row, year)
            for row in profit_scan(candidates, assumptions=assumptions, year=year, target_market="china", price_case="high")
        ]
        net_positive = [row for row in records if f(row.get("adjusted_net_avoided_tco2e_per_tco2")) > 0.0]
        write_csv(OUT / f"profit_detail_optimistic_proxy_{year}_all_climate.csv", records)
        write_csv(OUT / f"profit_detail_optimistic_proxy_{year}_net_positive.csv", net_positive)
        write_csv(ROOT / "output" / "china2060_optimistic_profitability" / f"china2060_{year}_profit_detail.csv", records)
        city_rows = [add_meta({"year": year, **row}) for row in city_profit_recommendations(records)]
        write_csv(ROOT / "output" / "china2060_optimistic_profitability" / f"china2060_{year}_city_recommendations.csv", city_rows)
        all_combined.extend(records)
        net_positive_combined.extend(net_positive)
        pathway_rows.extend(add_meta(row) for row in summarize_pathways(year, records))
        metric = add_meta(summarize_year(year, records))
        metric.update(
            {
                "net_positive_candidate_count": len(net_positive),
                "source_pool_mtco2_per_year": round(sum(float(src.co2_available_mtpa) for src in year_sources), 6),
                "destination_capacity_mtco2_per_year": round(sum(float(dst.capacity_mtco2_per_year) for dst in destinations), 6),
                "available_green_h2_mt_per_year": effort.get("available_green_h2_mt_per_year", ""),
                "available_low_carbon_power_twh_per_year": effort.get("available_low_carbon_power_twh_per_year", ""),
                "storage_injection_capacity_mtco2_per_year": effort.get("storage_injection_capacity_mtco2_per_year", ""),
                "storage_wellfield_ramp_limit_mtco2_per_year": effort.get("storage_wellfield_ramp_limit_mtco2_per_year", ""),
            }
        )
        run_metrics.append(metric)
        print(f"annual optimistic proxy {year}: {len(records)} candidates; {len(net_positive)} net-positive")

    write_csv(OUT / "profit_detail_optimistic_proxy_2030_2060_all_climate.csv", all_combined)
    write_csv(OUT / "profit_detail_optimistic_proxy_2030_2060_net_positive.csv", net_positive_combined)
    write_csv(OUT / "optimistic_proxy_pathway_summary_annual_2030_2060.csv", pathway_rows)
    write_csv(OUT / "optimistic_proxy_run_metrics_annual_2030_2060.csv", run_metrics)
    write_csv(OUT / "optimistic_proxy_source_capacity_annual_2030_2060.csv", source_capacity_rows)
    write_csv(OUT / "optimistic_proxy_destination_capacity_annual_2030_2060.csv", destination_capacity_rows)
    write_csv(ROOT / "output" / "china2060_optimistic_profitability" / "china2060_system_summary.csv", run_metrics)
    write_csv(ROOT / "output" / "china2060_optimistic_profitability" / "china2060_pathway_summary.csv", pathway_rows)
    return all_combined, net_positive_combined, pathway_rows, run_metrics


def summarize_lp_economics(rows: list[dict[str, Any]]) -> dict[str, float]:
    totals = {
        "product_revenue_busd_per_year": 0.0,
        "policy_revenue_busd_per_year": 0.0,
        "capture_cost_busd_per_year": 0.0,
        "transport_cost_busd_per_year": 0.0,
        "h2_electricity_cost_busd_per_year": 0.0,
    }
    for row in rows:
        flow = f(row.get("allocated_mtco2_per_year"))
        totals["product_revenue_busd_per_year"] += f(row.get("product_revenue_usd_per_tco2")) * flow / 1000.0
        totals["policy_revenue_busd_per_year"] += f(row.get("policy_revenue_usd_per_tco2")) * flow / 1000.0
        totals["capture_cost_busd_per_year"] += f(row.get("capture_cost_usd_per_tco2")) * flow / 1000.0
        totals["transport_cost_busd_per_year"] += f(row.get("transport_cost_usd_per_tco2")) * flow / 1000.0
        totals["h2_electricity_cost_busd_per_year"] += (
            f(row.get("h2_cost_usd_per_tco2")) + f(row.get("low_carbon_electricity_cost_usd_per_tco2"))
        ) * flow / 1000.0
    return {key: round(value, 6) for key, value in totals.items()}


def run_lp_and_frontier() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    prices = price_table()
    scenarios_by_name = {scenario.name: scenario for scenario in STRESS_SCENARIOS}
    opt.CONSTRAINT_REPORTS.clear()
    lp_summaries: list[dict[str, Any]] = []
    lp_allocations: list[dict[str, Any]] = []
    frontier: list[dict[str, Any]] = []

    def append_lp_case(
        *,
        summary: dict[str, Any],
        rows: list[dict[str, Any]],
        alias: str,
        summary_sink: list[dict[str, Any]],
        allocation_sink: list[dict[str, Any]],
        frontier_label: str | None = None,
    ) -> dict[str, Any]:
        summary = add_meta(summary)
        summary["scenario_alias"] = alias
        if frontier_label is not None:
            summary["frontier_target_label"] = frontier_label
        summary.update(summarize_lp_economics(rows))
        summary_sink.append(summary)
        allocation_sink.extend(add_meta({"scenario_alias": alias, **row}) for row in rows)
        return summary

    for year in YEARS:
        records = read_csv(OUT / f"profit_detail_optimistic_proxy_{year}_all_climate.csv")
        source_caps, dest_caps = load_capacities(year)
        for alias, scenario_name in SCENARIO_MAP.items():
            scenario = scenarios_by_name[scenario_name]
            for climate_constraint in ("none", "positive_net_avoided"):
                summary, rows = opt.solve_lp(
                    year,
                    scenario,
                    records,
                    source_caps,
                    dest_caps,
                    prices,
                    climate_constraint=climate_constraint,
                )
                append_lp_case(
                    summary=summary,
                    rows=rows,
                    alias=alias,
                    summary_sink=lp_summaries,
                    allocation_sink=lp_allocations,
                )

        scenario = scenarios_by_name["policy_supported_effort"]
        for climate_constraint in ("none", "positive_net_avoided"):
            for target in TARGETS:
                summary, rows = opt.solve_lp(
                    year,
                    scenario,
                    records,
                    source_caps,
                    dest_caps,
                    prices,
                    durable_target_mtco2=target,
                    climate_constraint=climate_constraint,
                )
                label = f"durable_{target:.0f}_mt__{climate_constraint}"
                saved = append_lp_case(
                    summary=summary,
                    rows=rows,
                    alias="optimistic_proxy",
                    summary_sink=lp_summaries,
                    allocation_sink=lp_allocations,
                    frontier_label=label,
                )
                frontier.append(dict(saved))
        print(f"annual LP/frontier {year}: {len([r for r in lp_summaries if int(r['year']) == year])} scenario rows")

    write_csv(OUT / "optimistic_proxy_lp_summary_annual_2030_2060.csv", lp_summaries)
    write_csv(OUT / "optimistic_proxy_lp_allocations_annual_2030_2060.csv", lp_allocations)
    write_csv(OUT / "optimistic_proxy_route_frontier_annual_2030_2060.csv", frontier)
    write_csv(OUT / "optimistic_proxy_lp_constraint_usage_annual_2030_2060.csv", [add_meta(row) for row in opt.CONSTRAINT_REPORTS])
    return lp_summaries, lp_allocations, frontier


def carbon_accounting_qa(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(int(row["run_year"]), row["pathway"])].append(row)
    out = []
    for (year, pathway), group in sorted(grouped.items()):
        deployable = sum(f(row.get("deployable_mtco2_per_year")) for row in group)
        managed = deployable
        durable = sum(f(row.get("deployable_mtco2_per_year")) * max(0.0, f(row.get("net_durable_retained_kgco2e_per_tco2"))) / 1000.0 for row in group)
        net_avoided = sum(f(row.get("deployable_mtco2_per_year")) * f(row.get("adjusted_net_avoided_tco2e_per_tco2")) for row in group)
        eol = sum(f(row.get("deployable_mtco2_per_year")) * f(row.get("co2_end_of_life_release_kg_per_tco2")) / 1000.0 for row in group)
        recycled = sum(f(row.get("deployable_mtco2_per_year")) * f(row.get("recycled_carbon_kg_per_tco2")) / 1000.0 for row in group)
        removal = sum(f(row.get("deployable_mtco2_per_year")) * f(row.get("removal_kg_per_tco2")) / 1000.0 for row in group)
        durable_route = pathway in {"geological_storage", "mineralization"}
        out.append(
            add_meta(
                {
                    "year": year,
                    "pathway": pathway,
                    "candidate_count": len(group),
                    "managed_co2_mt_screening_sum": round(managed, 6),
                    "durable_retained_co2_mt_screening_sum": round(durable, 6),
                    "net_avoided_co2e_mt_screening_sum": round(net_avoided, 6),
                    "end_of_life_release_mt_screening_sum": round(eol, 6),
                    "recycled_carbon_mt_screening_sum": round(recycled, 6),
                    "removal_mt_screening_sum": round(removal, 6),
                    "carbon_accounting_pass": int((durable_route or durable <= 1e-6) and not (pathway.endswith("_saf") and durable > 1e-6)),
                    "accounting_note": "durable only for storage/mineralization or DAC-backed durable routes; fuels/chemicals remain recycled or short-cycle",
                }
            )
        )
    return out


def scenario_comparison(lp_summaries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    keep = {"baseline", "reviewer_enhanced_conservative", "optimistic_proxy"}
    for row in lp_summaries:
        if row.get("scenario_alias") not in keep:
            continue
        out.append(
            add_meta(
                {
                    "year": row["year"],
                    "scenario": row["scenario_alias"],
                    "objective": row.get("objective", ""),
                    "climate_constraint": row.get("climate_constraint", ""),
                    "durable_target_mtco2_per_year": row.get("durable_target_mtco2_per_year", ""),
                    "total_allocated_mtco2_per_year": row.get("allocated_mtco2_per_year", ""),
                    "durable_retained_mtco2_per_year": row.get("durable_allocated_mtco2_per_year", ""),
                    "net_avoided_mtco2e_per_year": row.get("net_avoided_allocated_mtco2e_per_year", ""),
                    "annual_profit_or_support_need_busd_per_year": row.get("profit_busd_per_year", ""),
                    "profitable_but_climate_negative_mtco2_per_year": row.get("profitable_but_climate_negative_mtco2_per_year", ""),
                    "policy_revenue_busd_per_year": row.get("policy_revenue_busd_per_year", ""),
                    "product_revenue_busd_per_year": row.get("product_revenue_busd_per_year", ""),
                    "binding_resource_constraint_count": row.get("binding_resource_constraint_count", ""),
                    "success": row.get("success", ""),
                    "status": row.get("status", ""),
                }
            )
        )
    return out


def resource_summary(constraint_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    wanted = {
        "regional_green_h2_supply": "available_green_h2_mt_per_year",
        "regional_low_carbon_power": "available_low_carbon_power_twh_per_year",
        "storage_basin_annual_injection": "storage_injection_capacity_mtco2_per_year",
        "storage_well_drilling_capacity": "storage_wellfield_ramp_limit_mtco2_per_year",
        "transport_corridor_capacity": "transport_capacity_mtco2_per_year",
        "product_market_capacity": "product_capacity_mt_product_per_year",
    }
    out = []
    for row in constraint_rows:
        if row.get("scenario") != "policy_supported_effort" or row.get("objective") != "profit_max":
            continue
        ctype = row.get("constraint_type")
        if ctype not in wanted:
            continue
        out.append(
            add_meta(
                {
                    "year": row["year"],
                    "constraint_type": ctype,
                    "constraint_key": row["constraint_key"],
                    "available_field": wanted[ctype],
                    "resource_used": row.get("resource_used", ""),
                    "resource_limit": row.get("resource_limit", ""),
                    "utilization_fraction": row.get("utilization_fraction", ""),
                    "binding_or_not": row.get("binding_or_not", ""),
                    "unit": row.get("unit", ""),
                }
            )
        )
    return out


def figure_data_manifest() -> list[dict[str, Any]]:
    today = datetime.now().strftime("%Y-%m-%d")
    panels = [
        ("Fig. 1", "all", "output/optimistic_proxy/optimistic_proxy_run_metrics_annual_2030_2060.csv", "annual model grammar and source/destination time variation"),
        ("Fig. 2", "all", "docs/interactive_map/data/city_metrics.json", "city-level diagnostic map from annual LP summary"),
        ("Fig. 3", "all", "output/optimistic_proxy/optimistic_proxy_pathway_summary_annual_2030_2060.csv", "annual route-profitability windows"),
        ("Fig. 4", "all", "output/optimistic_proxy/optimistic_proxy_lp_summary_annual_2030_2060.csv", "profit-only, climate-constrained and durable-target LP chains"),
        ("Fig. 5", "all", "output/optimistic_proxy/optimistic_proxy_scenario_comparison_annual_2030_2060.csv", "policy, market, energy and shock dependence"),
        ("Fig. 6", "all", "output/optimistic_proxy/optimistic_proxy_route_frontier_annual_2030_2060.csv", "durable target feasibility frontier"),
        ("SI", "annual QA", "output/optimistic_proxy/optimistic_proxy_carbon_accounting_qa_annual_2030_2060.csv", "carbon fate separation QA"),
        ("SI", "constraints", "output/optimistic_proxy/optimistic_proxy_lp_constraint_usage_annual_2030_2060.csv", "resource and binding-constraint audit"),
    ]
    rows = []
    for fig, panel, source, claim in panels:
        path = ROOT / source
        row_count = len(read_csv(path)) if path.suffix.lower() == ".csv" and path.exists() else ""
        digest = ""
        if path.exists():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        rows.append(
            {
                "figure_id": fig,
                "panel_id": panel,
                "source_csv": source,
                "script": "scripts/run_annual_optimistic_proxy_pipeline.py",
                "scenario": SCENARIO_NAME,
                "date_generated": today,
                "hash_or_row_count": f"rows={row_count}; sha256={digest}",
                "key_fields": "run_year, scenario_name, pathway, margin, durable, profit, evidence grade",
                "claim_supported": claim,
            }
        )
    return rows


def audit_outputs(
    all_rows: list[dict[str, Any]],
    net_positive_rows: list[dict[str, Any]],
    run_metrics: list[dict[str, Any]],
    lp_summaries: list[dict[str, Any]],
    frontier: list[dict[str, Any]],
    constraint_rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    checks: list[tuple[str, bool, str]] = []
    years = {int(row["run_year"]) for row in all_rows}
    checks.append(("annual_year_count", years == set(YEARS), f"years={min(years) if years else ''}-{max(years) if years else ''}; count={len(years)}"))
    missing = [field for field in REQUIRED_DETAIL_FIELDS if all_rows and field not in all_rows[0]]
    checks.append(("required_detail_fields", not missing, f"missing={missing}"))
    checks.append(("all_climate_and_net_positive_exist", len(all_rows) > len(net_positive_rows) > 0, f"all={len(all_rows)}; net_positive={len(net_positive_rows)}"))
    source_values = [round(f(row.get("source_pool_mtco2_per_year")), 6) for row in run_metrics]
    dest_values = [round(f(row.get("destination_capacity_mtco2_per_year")), 6) for row in run_metrics]
    checks.append(("source_pool_changes_annually", len(set(source_values)) >= 20, f"unique={len(set(source_values))}"))
    checks.append(("destination_capacity_changes_annually", len(set(dest_values)) >= 20, f"unique={len(set(dest_values))}"))
    checks.append(("lp_material_nonnegative", all(f(row.get("allocated_mtco2_per_year")) >= -1e-9 for row in lp_summaries if row.get("allocated_mtco2_per_year") != ""), f"lp_rows={len(lp_summaries)}"))
    checks.append(("eor_not_in_durable", all("eor" not in str(row.get("pathway", "")).lower() for row in net_positive_rows if f(row.get("net_durable_retained_kgco2e_per_tco2")) > 0), "durable positive rows checked"))
    expected_scenario_rows = len(YEARS) * len(SCENARIO_MAP)
    expected_target_rows = len(YEARS) * len(TARGETS)
    profit_rows = [
        row for row in lp_summaries
        if row.get("objective") == "profit_max"
        and row.get("climate_constraint") == "none"
        and str(row.get("durable_target_mtco2_per_year", "")) in {"", "nan"}
    ]
    climate_rows = [
        row for row in lp_summaries
        if row.get("objective") == "climate_constrained_profit_max"
        and row.get("climate_constraint") == "positive_net_avoided"
        and str(row.get("durable_target_mtco2_per_year", "")) in {"", "nan"}
    ]
    target_rows = [
        row for row in lp_summaries
        if row.get("objective") == "durable_target_min_cost"
        and math.isfinite(f(row.get("durable_target_mtco2_per_year")))
    ]
    target_frontier_rows = [row for row in frontier if row.get("frontier_target_label", "").startswith("durable_")]
    positive_target_rows = [row for row in target_rows if row.get("climate_constraint") == "positive_net_avoided"]
    none_target_rows = [row for row in target_rows if row.get("climate_constraint") == "none"]
    checks.append(("profit_max_chain_present", len(profit_rows) == expected_scenario_rows, f"profit_max_none_rows={len(profit_rows)}/{expected_scenario_rows}"))
    checks.append(("climate_constrained_chain_present", len(climate_rows) == expected_scenario_rows, f"climate_positive_rows={len(climate_rows)}/{expected_scenario_rows}"))
    checks.append(("durable_target_rows_present", len(positive_target_rows) == expected_target_rows and len(none_target_rows) == expected_target_rows and len(target_frontier_rows) == expected_target_rows * 2, f"positive_targets={len(positive_target_rows)}; none_targets={len(none_target_rows)}; frontier_targets={len(target_frontier_rows)}"))
    checks.append(("constraint_reports_present", len(constraint_rows) > 1000, f"constraint_rows={len(constraint_rows)}"))
    checks.append(("continuous_values_not_integerized", any(abs(f(row.get("margin_usd_per_tco2")) - round(f(row.get("margin_usd_per_tco2")))) > 1e-4 for row in all_rows[:5000]), "checked first 5000 detail rows"))

    rows = []
    pass_count = 0
    for name, ok, detail in checks:
        pass_count += int(ok)
        rows.append({"check": name, "status": "pass" if ok else "fail", "detail": detail})
    score = round(100 * pass_count / len(checks))
    rows.append({"check": "final_spatiotemporal_model_audit", "status": "pass" if score == 100 else "fail", "detail": f"score={score}/100"})
    return rows, score


def update_interactive_map_summary(lp_summaries: list[dict[str, Any]]) -> None:
    MAP_DATA.mkdir(parents=True, exist_ok=True)
    summary_path = MAP_DATA / "summary.json"
    summary = {}
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    final = next(
        (
            row
            for row in lp_summaries
            if int(row.get("year", 0)) == 2060
            and row.get("scenario_alias") == "optimistic_proxy"
            and row.get("objective") == "climate_constrained_profit_max"
        ),
        None,
    )
    if final is None:
        final = next((row for row in lp_summaries if int(row.get("year", 0)) == 2060 and row.get("scenario_alias") == "optimistic_proxy"), {})
    summary.update(
        {
            "model_version": "annual_optimistic_proxy_2030_2060",
            "years": YEARS,
            "annual_proxy_output": "output/optimistic_proxy",
            "managed_mtco2_2060": f(final.get("allocated_mtco2_per_year")),
            "durable_mtco2_2060": f(final.get("durable_allocated_mtco2_per_year")),
            "profit_busd_2060": f(final.get("profit_busd_per_year")),
            "annual_proxy_caveat": (
                "The optimistic proxy case is annual from 2030 to 2060 and is an upper-bound sensitivity, "
                "not a validation of future economics."
            ),
        }
    )
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (MAP_DATA / "annual_optimistic_proxy_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    all_rows, net_positive_rows, pathway_rows, run_metrics = annual_profit_scans()
    lp_summaries, lp_allocations, frontier = run_lp_and_frontier()
    constraint_rows = read_csv(OUT / "optimistic_proxy_lp_constraint_usage_annual_2030_2060.csv")
    write_csv(OUT / "optimistic_proxy_carbon_accounting_qa_annual_2030_2060.csv", carbon_accounting_qa(all_rows))
    write_csv(OUT / "optimistic_proxy_scenario_comparison_annual_2030_2060.csv", scenario_comparison(lp_summaries))
    write_csv(OUT / "optimistic_proxy_resource_constraints_annual_2030_2060.csv", resource_summary(constraint_rows))
    write_csv(OUT / "optimistic_proxy_figure_data_manifest_annual_2030_2060.csv", figure_data_manifest())
    audit_rows, score = audit_outputs(all_rows, net_positive_rows, run_metrics, lp_summaries, frontier, constraint_rows)
    write_csv(OUT / "final_spatiotemporal_model_audit.csv", audit_rows)
    update_interactive_map_summary(lp_summaries)
    report = [
        "# Annual Optimistic Proxy Audit",
        "",
        f"Score: {score}/100",
        "",
        "The optimistic proxy case is reported annually from 2030 to 2060 and represents an upper-bound sensitivity for uncertain future inputs. It does not replace measured market prices, project-specific CAPEX/OPEX, dispatch-modeled marginal electricity, or numerical reservoir simulations.",
        "",
        "| Check | Status | Detail |",
        "|---|---:|---|",
    ]
    for row in audit_rows:
        report.append(f"| {row['check']} | {row['status']} | {row['detail']} |")
    (OUT / "final_spatiotemporal_model_audit.md").write_text("\n".join(report), encoding="utf-8")
    print(f"Annual optimistic proxy pipeline complete. Audit score={score}/100")


if __name__ == "__main__":
    main()
