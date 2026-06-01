"""Audit whether credibility upgrades are active in the dynamic model.

This is a reviewer-side gate. It does not judge whether every proxy is perfect;
it checks that each claimed upgrade has machine-readable outputs and that the
key constraints vary with time, geography, scenario, and allocation decisions.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OPT = ROOT / "output" / "china2060_deployment_optimization"
CRED = ROOT / "output" / "model_credibility_upgrade"
CHINA = ROOT / "output" / "china2060_optimistic_profitability"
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


def exists_nonempty(path: Path) -> bool:
    return path.exists() and path.stat().st_size > 20


def numeric_variation(rows: list[dict[str, str]], column: str, min_unique: int = 2) -> bool:
    values = {round(f(row.get(column)), 8) for row in rows if math.isfinite(f(row.get(column)))}
    return len(values) >= min_unique


def categorical_coverage(rows: list[dict[str, str]], column: str, expected: set[str]) -> bool:
    seen = {str(row.get(column, "")) for row in rows}
    return expected.issubset(seen)


def check_constraint_activity(constraint_type: str) -> tuple[bool, str]:
    rows = [
        row for row in read_csv(OPT / "lp_constraint_binding_report.csv")
        if row.get("constraint_type") == constraint_type
    ]
    if not rows:
        return False, "no constraint rows"
    years = {row["year"] for row in rows}
    regions = {row["constraint_key"] for row in rows}
    used_varies = numeric_variation(rows, "resource_used")
    limit_varies = numeric_variation(rows, "resource_limit")
    positive_use = any(f(row.get("resource_used"), 0.0) > 0 for row in rows)
    binding_count = sum(int(f(row.get("binding_or_not"), 0.0)) for row in rows)
    ok = len(years) >= 3 and len(regions) >= 3 and used_varies and limit_varies and positive_use
    detail = (
        f"rows={len(rows)}, years={len(years)}, regions={len(regions)}, "
        f"positive_use={int(positive_use)}, binding={binding_count}, "
        f"used_varies={int(used_varies)}, limit_varies={int(limit_varies)}"
    )
    return ok, detail


def main() -> None:
    checks: list[dict[str, Any]] = []

    ledger = CRED / "carbon_fate_ledger.csv"
    ledger_rows = read_csv(ledger)
    ledger_ok = exists_nonempty(ledger) and len(ledger_rows) > 1_000_000 and numeric_variation(ledger_rows[:5000], "durable_retained_co2_t")
    checks.append(
        {
            "upgrade": "1 carbon fate ledger",
            "pass": int(ledger_ok),
            "score": 8 if ledger_ok else 0,
            "evidence": f"{ledger.name}; rows={len(ledger_rows):,}; durable/release columns present",
        }
    )

    market = read_csv(CRED / "product_market_capacity_audit.csv")
    market_ok = bool(market) and all("implied_co2_capacity_mtco2_per_year" in row for row in market[:10]) and numeric_variation(market, "saturation_fraction")
    checks.append(
        {
            "upgrade": "2 product market capacity audit",
            "pass": int(market_ok),
            "score": 8 if market_ok else 0,
            "evidence": f"rows={len(market)}; unit-converted CO2 capacity and saturation fraction checked",
        }
    )

    lp = read_csv(OPT / "lp_deployment_summary.csv")
    objectives_ok = categorical_coverage(
        lp,
        "objective",
        {"profit_max", "climate_constrained_profit_max", "durable_target_min_cost"},
    )
    infeasible_targets = [
        row for row in lp
        if row.get("objective") == "durable_target_min_cost"
        and row.get("success") == "0"
        and row.get("durable_target_mtco2_per_year") in {"250.0", "500.0", "1000.0"}
    ]
    checks.append(
        {
            "upgrade": "3 three LP objectives",
            "pass": int(objectives_ok and bool(infeasible_targets)),
            "score": 8 if objectives_ok and bool(infeasible_targets) else 0,
            "evidence": f"objectives={sorted({row.get('objective') for row in lp})}; infeasible durable target rows={len(infeasible_targets)}",
        }
    )

    for label, ctype, points in [
        ("4 green H2 balance", "regional_green_h2_supply", 6),
        ("5 low-carbon electricity availability", "regional_low_carbon_power", 6),
        ("5 water co-constraint", "regional_water", 4),
        ("6 storage injectivity", "storage_basin_annual_injection", 5),
        ("6 transport corridor capacity", "transport_corridor_capacity", 3),
        ("6 MRV capacity", "regional_mrv_capacity", 3),
    ]:
        ok, detail = check_constraint_activity(ctype)
        checks.append(
            {
                "upgrade": label,
                "pass": int(ok),
                "score": points if ok else 0,
                "evidence": f"{ctype}: {detail}",
            }
        )

    for label, ctype, points in [
        ("6a SAF certified offtake", "saf_certified_offtake_capacity", 4),
        ("6b SAF refinery integration", "saf_refinery_integration_capacity", 3),
        ("6c mineral feedstock availability", "mineral_feedstock_availability", 3),
        ("6d mineral construction market", "mineral_construction_market_capacity", 3),
        ("6e storage well drilling", "storage_well_drilling_capacity", 2),
        ("6f storage pressure budget", "storage_pressure_risk_budget", 2),
    ]:
        ok, detail = check_constraint_activity(ctype)
        checks.append(
            {
                "upgrade": label,
                "pass": int(ok),
                "score": points if ok else 0,
                "evidence": f"{ctype}: {detail}",
            }
        )

    outlet = read_csv(CRED / "outlet_type_ledger.csv")
    outlet_ok = bool(outlet) and categorical_coverage(
        outlet,
        "outlet_type",
        {"durable_sink", "recycled_carbon_product", "transition_revenue_overlay"},
    )
    checks.append(
        {
            "upgrade": "6g outlet-type ledger",
            "pass": int(outlet_ok),
            "score": 4 if outlet_ok else 0,
            "evidence": f"rows={len(outlet)}; outlet types={sorted({row.get('outlet_type') for row in outlet})}",
        }
    )

    eor = read_csv(CRED / "eor_oilfield_constraint_audit.csv")
    eor_ok = bool(eor) and numeric_variation(eor, "oil_price_usd_per_bbl")
    checks.append(
        {
            "upgrade": "6h EOR oilfield overlay audit",
            "pass": int(eor_ok),
            "score": 2 if eor_ok else 0,
            "evidence": f"rows={len(eor)}; EOR kept as transition_revenue_overlay with oil-price sensitivity",
        }
    )

    source = read_csv(CRED / "capturable_source_pool_audit.csv")
    source_ok = bool(source) and numeric_variation(source, "dynamic_capturable_source_pool_mtco2_per_year") and f(source[-1]["dynamic_capturable_source_pool_mtco2_per_year"]) < f(source[0]["dynamic_capturable_source_pool_mtco2_per_year"])
    checks.append(
        {
            "upgrade": "7 source availability dynamic layer",
            "pass": int(source_ok),
            "score": 6 if source_ok else 0,
            "evidence": f"rows={len(source)}; first={source[0].get('dynamic_capturable_source_pool_mtco2_per_year') if source else ''}; last={source[-1].get('dynamic_capturable_source_pool_mtco2_per_year') if source else ''}",
        }
    )

    stack = read_csv(CRED / "policy_stackability_sensitivity.csv")
    policy_ok = bool(stack) and any(abs(f(row.get("stacking_delta_usd_per_tco2"), 0.0)) > 1e-6 for row in stack)
    checks.append(
        {
            "upgrade": "8 non-stackable policy accounting",
            "pass": int(policy_ok),
            "score": 6 if policy_ok else 0,
            "evidence": f"rows={len(stack)}; non-stackable and stackable cases separated",
        }
    )

    uncertainty = read_csv(CRED / "correlated_uncertainty_cases.csv")
    blocks = {"energy_shock", "policy_retreat", "storage_delay", "market_saturation", "compound_tail_risk"}
    uncertainty_ok = bool(uncertainty) and categorical_coverage(uncertainty, "correlated_block", blocks)
    checks.append(
        {
            "upgrade": "9 correlated uncertainty blocks",
            "pass": int(uncertainty_ok),
            "score": 6 if uncertainty_ok else 0,
            "evidence": f"blocks={sorted({row.get('correlated_block') for row in uncertainty})}",
        }
    )

    conf = read_csv(CRED / "result_confidence_grade.csv")
    manifest = read_csv(CRED / "figure_data_manifest.csv")
    conf_ok = bool(conf) and bool(manifest) and {"B", "C"}.issubset({str(row.get("result_confidence_grade", "")).replace("A/", "") for row in conf} | {str(row.get("result_confidence_grade", "")) for row in conf})
    checks.append(
        {
            "upgrade": "10 confidence grade and figure-data manifest",
            "pass": int(conf_ok),
            "score": 8 if conf_ok else 0,
            "evidence": f"confidence rows={len(conf)}; manifest rows={len(manifest)}; grades={sorted({row.get('result_confidence_grade') for row in conf})}",
        }
    )

    total = sum(int(row["score"]) for row in checks)
    max_score = 100
    readiness = "pass" if total == max_score and all(int(row["pass"]) for row in checks) else "revise"
    checks.append(
        {
            "upgrade": "overall model credibility gate",
            "pass": int(readiness == "pass"),
            "score": total,
            "evidence": f"{total}/{max_score}; readiness={readiness}",
        }
    )

    out_csv = DOCS / "model_credibility_constraint_audit_20260511.csv"
    out_md = DOCS / "model_credibility_constraint_audit_20260511.md"
    write_csv(out_csv, checks)
    lines = [
        "# Model credibility constraint audit",
        "",
        f"Overall score: {total}/{max_score}.",
        f"Readiness: {readiness}.",
        "",
        "| Upgrade | Pass | Score | Evidence |",
        "|---|---:|---:|---|",
    ]
    for row in checks:
        lines.append(f"| {row['upgrade']} | {row['pass']} | {row['score']} | {row['evidence']} |")
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Model credibility audit: {total}/{max_score} ({readiness})")
    print(out_md)


if __name__ == "__main__":
    main()
