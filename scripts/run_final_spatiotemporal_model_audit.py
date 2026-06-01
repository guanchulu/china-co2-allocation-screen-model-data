"""Final model-level audit for the dynamic CO2 allocation package.

This gate is intentionally narrower than the legacy manuscript/figure gate. It
checks whether the final model update is actually time- and space-varying, and
whether the interactive map was regenerated from the upgraded outputs.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CHINA = ROOT / "output" / "china2060_optimistic_profitability"
OPT = ROOT / "output" / "china2060_deployment_optimization"
CRED = ROOT / "output" / "model_credibility_upgrade"
MAP = ROOT / "docs" / "interactive_map" / "data"
DOCS = ROOT / "docs" / "release_20260530" / "model_generated_docs"


def f(value: Any, default: float = math.nan) -> float:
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


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def unique_numeric(rows: list[dict[str, str]], column: str) -> set[float]:
    return {round(f(row.get(column)), 8) for row in rows if math.isfinite(f(row.get(column)))}


def pass_row(name: str, points: int, ok: bool, evidence: str) -> dict[str, Any]:
    return {
        "check": name,
        "pass": int(ok),
        "score": points if ok else 0,
        "points": points,
        "evidence": evidence,
    }


def main() -> None:
    rows: list[dict[str, Any]] = []

    required_profit_columns = {
        "outlet_type",
        "result_evidence_grade",
        "saf_certification_pass",
        "certified_saf_offtake_capacity_t_per_year",
        "mineral_feedstock_required_t_per_tco2",
        "construction_standard_pass",
        "storage_well_count_required_per_mtco2_yr",
        "storage_pressure_proxy",
        "co2_end_of_life_release_kg_per_tco2",
        "net_durable_retained_kgco2e_per_tco2",
        "adjusted_net_avoided_tco2e_per_tco2",
    }
    profit_2060 = read_csv(CHINA / "china2060_2060_profit_detail.csv")
    profit_columns = set(profit_2060[0]) if profit_2060 else set()
    rows.append(
        pass_row(
            "route outlet and carbon-fate fields",
            12,
            bool(profit_2060) and required_profit_columns.issubset(profit_columns),
            f"profit rows={len(profit_2060):,}; missing={sorted(required_profit_columns - profit_columns)}",
        )
    )

    source_years = read_csv(CHINA / "source_availability_by_year.csv")
    by_year: dict[int, float] = {}
    for row in source_years:
        year = int(row["year"])
        by_year[year] = by_year.get(year, 0.0) + f(row.get("scaled_mtco2_per_year"))
    source_ok = len(by_year) == 7 and len({round(value, 4) for value in by_year.values()}) == 7 and by_year[2060] < by_year[2030]
    rows.append(
        pass_row(
            "dynamic source availability",
            10,
            source_ok,
            f"years={sorted(by_year)}; 2030={by_year.get(2030, math.nan):.1f}; 2060={by_year.get(2060, math.nan):.1f} MtCO2 yr-1",
        )
    )

    destination_years = read_csv(CHINA / "destination_availability_by_year.csv")
    dest_unique = unique_numeric(destination_years, "scaled_mtco2_per_year")
    rows.append(
        pass_row(
            "dynamic destination capacity",
            8,
            len(destination_years) > 0 and len(dest_unique) > 20,
            f"rows={len(destination_years):,}; unique scaled capacities={len(dest_unique)}",
        )
    )

    lp = read_csv(OPT / "lp_deployment_summary.csv")
    lp_years = {row.get("year") for row in lp}
    lp_scenarios = {row.get("scenario") for row in lp}
    objectives = {row.get("objective") for row in lp}
    target_rows = [row for row in lp if row.get("objective") == "durable_target_min_cost"]
    managed_values = [
        f(row.get("allocated_mtco2_per_year"))
        for row in lp
        if row.get("scenario") == "policy_supported_effort"
        and row.get("climate_constraint") == "positive_net_avoided"
        and row.get("durable_target_mtco2_per_year") == ""
        and math.isfinite(f(row.get("allocated_mtco2_per_year")))
    ]
    required_lp_years = {str(year) for year in (2030, 2035, 2040, 2045, 2050, 2055, 2060)}
    lp_ok = (
        required_lp_years.issubset(lp_years)
        and len(lp_years) >= 7
        and len(lp_scenarios) >= 7
        and len(objectives) == 3
        and len(target_rows) >= 70
        and len({round(v, 4) for v in managed_values}) >= 4
    )
    final_lp_managed_2060 = managed_values[-1] if managed_values else math.nan
    rows.append(
        pass_row(
            "multi-year multi-scenario LP",
            12,
            lp_ok,
            f"years={len(lp_years)}; scenarios={len(lp_scenarios)}; objectives={sorted(objectives)}; target rows={len(target_rows)}; policy managed series={managed_values}",
        )
    )

    constraints = read_csv(OPT / "lp_constraint_binding_report.csv")
    needed_constraints = {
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
    ctype_rows = {ctype: [row for row in constraints if row.get("constraint_type") == ctype] for ctype in needed_constraints}
    constraints_ok = all(
        ctype_rows[ctype]
        and any(f(row.get("resource_used"), 0.0) > 0 for row in ctype_rows[ctype])
        and len(unique_numeric(ctype_rows[ctype], "resource_limit")) >= 2
        for ctype in needed_constraints
    )
    rows.append(
        pass_row(
            "route-specific spatial resource constraints",
            16,
            constraints_ok,
            "; ".join(
                f"{ctype}: rows={len(ctype_rows[ctype])}, positive={sum(1 for row in ctype_rows[ctype] if f(row.get('resource_used'), 0.0) > 0)}"
                for ctype in sorted(needed_constraints)
            ),
        )
    )

    credibility = (DOCS / "model_credibility_constraint_audit_20260511.md").read_text(encoding="utf-8", errors="replace") if (DOCS / "model_credibility_constraint_audit_20260511.md").exists() else ""
    strict = (DOCS / "strict_reviewer_issue_response_20260511.md").read_text(encoding="utf-8", errors="replace") if (DOCS / "strict_reviewer_issue_response_20260511.md").exists() else ""
    rows.append(
        pass_row(
            "reviewer gates",
            12,
            "Overall score: 100/100" in credibility and "Completeness score: 50.0/50" in strict,
            "model credibility gate and strict reviewer traceability gate checked",
        )
    )

    map_summary = json.loads((MAP / "summary.json").read_text(encoding="utf-8")) if (MAP / "summary.json").exists() else {}
    expanded = json.loads((MAP / "expanded_chain_summary.json").read_text(encoding="utf-8")) if (MAP / "expanded_chain_summary.json").exists() else {}
    boundaries = json.loads((MAP / "city_boundaries.geojson").read_text(encoding="utf-8")) if (MAP / "city_boundaries.geojson").exists() else {"features": []}
    metrics = json.loads((MAP / "city_metrics.json").read_text(encoding="utf-8")) if (MAP / "city_metrics.json").exists() else {}
    html_path = ROOT / "docs" / "interactive_map_public" / "standalone_html" / "co2_interactive_map_standalone.html"
    html_text = html_path.read_text(encoding="utf-8", errors="replace") if html_path.exists() else ""
    no_unnamed = "unnamed city" not in json.dumps(metrics, ensure_ascii=False).lower()
    html_no_unnamed = "unnamed city" not in html_text.lower()
    stale_timeline = [
        city_id for city_id, city in metrics.items()
        if f(city.get("allocation_summary", {}).get("allocated_mtco2_per_year"), 0.0) <= 0
        and bool((city.get("timeline") or {}).get("2060"))
    ]
    stale_boundary_margin = [
        feat.get("properties", {}).get("city_id")
        for feat in boundaries.get("features", [])
        if f(feat.get("properties", {}).get("allocated_mtco2_per_year_2060"), 0.0) <= 0
        and math.isfinite(f(feat.get("properties", {}).get("best_margin_2060")))
    ]
    positive_2060 = int(f(map_summary.get("positive_2060"), -1))
    allocated_cities_2060 = int(f(map_summary.get("allocated_cities_2060"), -2))
    map_ok = (
        map_summary.get("city_count", 0) >= 150
        and len(boundaries.get("features", [])) >= 350
        and expanded.get("expanded_overlay_city_count", 0) >= 300
        and expanded.get("dac_fallback_city_count", 0) >= 50
        and no_unnamed
        and html_no_unnamed
        and not stale_timeline
        and not stale_boundary_margin
        and positive_2060 == allocated_cities_2060
        and math.isfinite(final_lp_managed_2060)
        and abs(f(map_summary.get("managed_mtco2_2060")) - final_lp_managed_2060) <= 1e-2
    )
    rows.append(
        pass_row(
            "interactive map regenerated",
            10,
            map_ok,
            f"model cities={map_summary.get('city_count')}; boundaries={len(boundaries.get('features', []))}; expanded overlay={expanded.get('expanded_overlay_city_count')}; DAC fallback={expanded.get('dac_fallback_city_count')}; map managed={map_summary.get('managed_mtco2_2060')}; LP managed={final_lp_managed_2060}; positive_2060={positive_2060}; allocated_cities_2060={allocated_cities_2060}; stale unallocated timelines={len(stale_timeline)}; stale boundary margins={len(stale_boundary_margin)}; data unnamed={not no_unnamed}; html unnamed={not html_no_unnamed}",
        )
    )

    outlet = read_csv(CRED / "outlet_type_ledger.csv")
    grades = read_csv(CRED / "result_confidence_grade.csv")
    outlet_ok = {"durable_sink", "recycled_carbon_product", "transition_revenue_overlay"}.issubset({row.get("outlet_type") for row in outlet})
    grade_ok = {"B", "C", "D"}.issubset({str(row.get("result_confidence_grade", "")).replace("A/", "") for row in grades} | {row.get("result_confidence_grade") for row in grades})
    rows.append(
        pass_row(
            "evidence-grade and outlet ledger",
            10,
            outlet_ok and grade_ok,
            f"outlet types={sorted({row.get('outlet_type') for row in outlet})}; grades={sorted({row.get('result_confidence_grade') for row in grades})}",
        )
    )

    stress = read_csv(ROOT / "output" / "china2060_market_stress" / "market_stress_summary.csv")
    eor = read_csv(ROOT / "output" / "china2060_market_stress" / "eor_oil_price_sensitivity.csv")
    stress_scenarios = {row.get("scenario") for row in stress}
    oil_prices = unique_numeric(eor, "oil_price_usd_per_bbl")
    stress_ok = len(stress_scenarios) >= 7 and len(oil_prices) >= 4
    rows.append(
        pass_row(
            "stress and EOR sensitivity rerun",
            10,
            stress_ok,
            f"stress scenarios={sorted(stress_scenarios)}; EOR oil prices={sorted(oil_prices)}",
        )
    )

    total = sum(int(row["score"]) for row in rows)
    max_score = sum(int(row["points"]) for row in rows)
    status = "pass" if total == max_score and all(int(row["pass"]) for row in rows) else "revise"
    rows.append({"check": "overall final spatiotemporal model gate", "pass": int(status == "pass"), "score": total, "points": max_score, "evidence": status})

    out_csv = DOCS / "final_spatiotemporal_model_audit_20260511.csv"
    out_md = DOCS / "final_spatiotemporal_model_audit_20260511.md"
    write_csv(out_csv, rows)
    lines = [
        "# Final spatiotemporal model audit",
        "",
        f"Overall score: {total}/{max_score}.",
        f"Readiness: {status}.",
        "",
        "| Check | Pass | Score | Evidence |",
        "|---|---:|---:|---|",
    ]
    for row in rows:
        lines.append(f"| {row['check']} | {row['pass']} | {row['score']}/{row['points']} | {row['evidence']} |")
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Final spatiotemporal audit: {total}/{max_score} ({status})")
    print(out_md)
    raise SystemExit(0 if status == "pass" else 1)


if __name__ == "__main__":
    main()
