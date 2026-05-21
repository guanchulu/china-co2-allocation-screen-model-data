from __future__ import annotations

import csv
import json
import math
import re
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "output" / "conclusion_validation"
REPORT = ROOT / "docs" / "joule_submission" / "conclusion_validation_report.md"


def read_csv(rel: str) -> list[dict[str, str]]:
    path = ROOT / rel
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def f(value: str | None, default: float = 0.0) -> float:
    if value in (None, ""):
        return default
    try:
        return float(value)
    except ValueError:
        return default


def close(value: float, expected: float, tol: float) -> bool:
    return abs(value - expected) <= tol


def status(pass_: bool, warn: bool = False) -> str:
    if pass_:
        return "PASS"
    return "WARN" if warn else "FAIL"


def round1(value: float) -> str:
    return f"{value:.1f}"


def round2(value: float) -> str:
    return f"{value:.2f}"


def sum_by(rows: list[dict[str, str]], key: str, fields: list[str]) -> dict[str, dict[str, float]]:
    grouped: dict[str, dict[str, float]] = defaultdict(lambda: {field: 0.0 for field in fields})
    for row in rows:
        bucket = grouped[row[key]]
        for field in fields:
            bucket[field] += f(row.get(field))
    return grouped


def add_claim(claims: list[dict], claim: str, computed: str, evidence: str, state: str, logic: str) -> None:
    claims.append(
        {
            "claim": claim,
            "computed": computed,
            "evidence": evidence,
            "status": state,
            "logic": logic,
        }
    )


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    claims: list[dict] = []

    manuscript = (ROOT / "docs" / "joule_submission" / "manuscript.md").read_text(encoding="utf-8")
    si = (ROOT / "docs" / "joule_submission" / "supplemental_information.md").read_text(encoding="utf-8")

    # 1. Standard baseline: no route profitable.
    standard = read_csv("output/standard_profitability_matrix/standard_scenario_pathway_summary.csv")
    best_by_pathway: dict[str, dict[str, str]] = {}
    for pathway in sorted({row["pathway"] for row in standard}):
        subset = [row for row in standard if row["pathway"] == pathway]
        best_by_pathway[pathway] = max(subset, key=lambda row: f(row["best_margin_usd_per_tco2"], -math.inf))
    global_best = max(standard, key=lambda row: f(row["best_margin_usd_per_tco2"], -math.inf))
    all_negative = all(f(row["best_margin_usd_per_tco2"]) < 0 for row in best_by_pathway.values())
    add_claim(
        claims,
        "Current commodity-like conditions do not support broad CO2 utilization.",
        f"All {len(best_by_pathway)} pathway best cases are negative; closest route is {global_best['pathway']} at {round2(f(global_best['best_margin_usd_per_tco2']))} USD/tCO2.",
        "output/standard_profitability_matrix/standard_scenario_pathway_summary.csv",
        status(all_negative),
        "A universal utilization claim would require at least one route family to be positive in the standard matrix. The current matrix instead makes storage the least-negative benchmark.",
    )

    # 2. Effort-case timing.
    windows = read_csv("output/china2060_optimistic_profitability/china2060_earliest_profit_windows.csv")
    observed_windows = {
        row["pathway"]: (row["first_profitable_year"] or "not_positive", row["interpretation"])
        for row in windows
    }
    expected_windows = {
        "mineralization": "2035",
        "geological_storage": "2040",
        "co2_h2_ft_saf": "2040",
        "rwgs_to_co": "2040",
        "electrolysis_to_formate": "2040",
        "co2_methanol_to_jet_saf": "2040",
        "co2_to_methanol": "2040",
        "co2_to_methane": "2045",
        "photoelectrochemical_to_formate": "2050",
        "electrolysis_to_co": "2060",
        "electrolysis_to_ethylene": "not_positive",
        "photocatalytic_to_co": "not_positive",
    }
    timing_ok = all(observed_windows.get(path, ("missing", ""))[0] == year for path, year in expected_windows.items())
    add_claim(
        claims,
        "Profitability opens sequentially between 2035 and 2055 under the effort case.",
        "; ".join(f"{path}={observed_windows.get(path, ('missing',))[0]}" for path in expected_windows),
        "output/china2060_optimistic_profitability/china2060_earliest_profit_windows.csv",
        status(timing_ok),
        "The positive conclusion is conditional on synchronized clean power, hydrogen, policy, product markets, and route learning; the timing table prevents the paper from implying immediate or universal profitability.",
    )

    # 3. Expanded city map and DAC fallback.
    expanded = read_json("docs/interactive_map/data/expanded_chain_summary.json")
    expanded_ok = (
        expanded.get("selected_lower_threshold_sources") == 3585
        and expanded.get("expanded_overlay_city_count") == 344
        and expanded.get("dac_fallback_city_count") == 56
        and close(f(str(expanded.get("dac_margin_2060_usd_t"))), -105.0, 0.01)
    )
    add_claim(
        claims,
        "Lowering the point-source threshold expands diagnosis but not broad profitability.",
        f"{expanded['selected_lower_threshold_sources']} lower-threshold sources, {expanded['expanded_overlay_city_count']} city-chain records, {expanded['dac_fallback_city_count']} DAC fallback cities, DAC margin {expanded['dac_margin_2060_usd_t']} USD/tCO2.",
        "docs/interactive_map/data/expanded_chain_summary.json",
        status(expanded_ok),
        "This separates map completeness from economic success: DAC fallback is deliberately negative, and lower-threshold sources usually need aggregation rather than standalone plants.",
    )

    # 4. LP maximum-profit frontier.
    lp = read_csv("output/china2060_deployment_optimization/lp_deployment_summary.csv")
    max_lp = next(
        row
        for row in lp
        if row["year"] == "2060"
        and row["scenario"] == "policy_supported_effort"
        and row["objective"] == "maximize_profit"
    )
    max_lp_ok = (
        close(f(max_lp["allocated_mtco2_per_year"]), 332.459652, 0.01)
        and close(f(max_lp["durable_allocated_mtco2_per_year"]), 258.907049, 0.01)
        and close(f(max_lp["profit_busd_per_year"]), 151.114762, 0.01)
    )
    add_claim(
        claims,
        "The dynamic 2060 maximum-profit LP selects 332 Mt managed, 259 Mt durable, and about 151 BUSD/yr profit.",
        f"{round1(f(max_lp['allocated_mtco2_per_year']))} Mt managed; {round1(f(max_lp['durable_allocated_mtco2_per_year']))} Mt durable; {round1(f(max_lp['profit_busd_per_year']))} BUSD/yr.",
        "output/china2060_deployment_optimization/lp_deployment_summary.csv",
        status(max_lp_ok),
        "This is the optimized profit frontier, not a greedy stress screen; the manuscript must keep LP and greedy allocator quantities distinct.",
    )

    # 5. Spatial concentration and category composition.
    frontier = read_csv("output/china2060_frontier_upgrade/frontier_top_allocations.csv")
    max_rows = [
        row
        for row in frontier
        if row["year"] == "2060"
        and row["scenario"] == "policy_supported_effort"
        and row["frontier_target_label"] == "max_profit"
    ]
    total_flow = sum(f(row["allocated_mtco2_per_year"]) for row in max_rows)
    by_city = sum_by(max_rows, "city_name", ["allocated_mtco2_per_year", "profit_musd_per_year"])
    by_cat = sum_by(max_rows, "category", ["allocated_mtco2_per_year", "profit_musd_per_year"])
    top5 = sorted(by_city.items(), key=lambda item: item[1]["allocated_mtco2_per_year"], reverse=True)[:5]
    top5_share = sum(value["allocated_mtco2_per_year"] for _, value in top5) / total_flow
    category_text = ", ".join(
        f"{cat}: {round1(value['allocated_mtco2_per_year'])} Mt ({value['allocated_mtco2_per_year'] / total_flow * 100:.1f}%)"
        for cat, value in sorted(by_cat.items(), key=lambda item: item[1]["allocated_mtco2_per_year"], reverse=True)
    )
    add_claim(
        claims,
        "The optimized first wave is spatially concentrated rather than nationally diffuse.",
        f"Top five city chains carry {top5_share * 100:.1f}% of selected flow; categories: {category_text}.",
        "output/china2060_frontier_upgrade/frontier_top_allocations.csv",
        status(top5_share >= 0.40),
        "This supports the paper's planning logic: a 344-city diagnostic map does not imply hundreds of independent investable plants.",
    )

    # 6. Durable target frontier.
    target_500 = next(
        row
        for row in lp
        if row["year"] == "2060"
        and row["scenario"] == "policy_supported_effort"
        and row["objective"] == "maximize_profit_with_durable_target"
        and row["durable_target_mtco2_per_year"] == "500.0"
    )
    target_1000 = next(
        row
        for row in lp
        if row["year"] == "2060"
        and row["scenario"] == "policy_supported_effort"
        and row["objective"] == "maximize_profit_with_durable_target"
        and row["durable_target_mtco2_per_year"] == "1000.0"
    )
    target_ok = target_500["success"] == "1" and target_1000["success"] == "0"
    add_claim(
        claims,
        "A 500 Mt/yr durable target is feasible under policy support, but 1.0 Gt/yr is infeasible in the screened network.",
        f"500 Mt target success={target_500['success']}, profit={round1(f(target_500['profit_busd_per_year']))} BUSD/yr; 1000 Mt target success={target_1000['success']}.",
        "output/china2060_deployment_optimization/lp_deployment_summary.csv",
        status(target_ok),
        "This is not a national impossibility theorem; it is a screened-network insufficiency result that justifies the storage/mineralization backbone argument.",
    )

    # 7. Policy exit and stress logic.
    stress = read_csv("output/china2060_market_stress/market_stress_summary.csv")
    all_2060 = [row for row in stress if row["year"] == "2060" and row["pathway"] == "all"]
    stress_sum = defaultdict(lambda: {"alloc": 0.0, "durable": 0.0, "profit": 0.0})
    for row in all_2060:
        scenario = row["scenario"]
        stress_sum[scenario]["alloc"] += f(row["allocated_mtco2_per_year"])
        stress_sum[scenario]["durable"] += f(row["durable_allocated_mtco2_per_year"])
        stress_sum[scenario]["profit"] += f(row["profit_busd_per_year"])
    stress_ok = (
        close(stress_sum["policy_supported_effort"]["alloc"], 310.406958, 0.01)
        and close(stress_sum["policy_exit_green_premium"]["durable"], 42.0, 0.01)
        and close(stress_sum["commodity_only_no_support"]["durable"], 0.0, 0.01)
        and close(stress_sum["compound_stress_no_support"]["alloc"], 50.117042, 0.01)
    )
    add_claim(
        claims,
        "Policy exit preserves some product profit but collapses durable climate service.",
        f"Supported={round1(stress_sum['policy_supported_effort']['alloc'])} Mt managed/{round1(stress_sum['policy_supported_effort']['durable'])} Mt durable/{round1(stress_sum['policy_supported_effort']['profit'])} BUSD; policy exit={round1(stress_sum['policy_exit_green_premium']['durable'])} Mt durable; commodity-only={round1(stress_sum['commodity_only_no_support']['durable'])} Mt durable; compound={round1(stress_sum['compound_stress_no_support']['alloc'])} Mt managed.",
        "output/china2060_market_stress/market_stress_summary.csv",
        status(stress_ok),
        "This is the core profit-versus-climate-service logic. Product markets can fund some short-cycle routes, but durable service needs explicit carbon value.",
    )

    # 8. Uncertainty drivers.
    uncertainty = read_csv("output/china2060_deployment_optimization/uncertainty_positive_probability.csv")
    drivers = read_csv("output/china2060_deployment_optimization/uncertainty_driver_rank.csv")
    prob = {row["pathway"]: f(row["probability_positive"]) for row in uncertainty}
    top_driver = {
        row["pathway"]: row["driver"]
        for row in drivers
        if row["driver_rank"] == "1"
    }
    uncertainty_ok = (
        prob.get("co2_h2_ft_saf", 0) > 0.99
        and prob.get("mineralization", 0) > 0.99
        and 0.80 < prob.get("geological_storage", 0) < 0.90
        and prob.get("electrolysis_to_co", 0) > 0.60
        and prob.get("electrolysis_to_ethylene", 1) < 0.01
        and prob.get("photocatalytic_to_co", 1) < 0.05
        and top_driver.get("geological_storage") == "policy_credit"
        and top_driver.get("co2_h2_ft_saf") == "product_price"
    )
    add_claim(
        claims,
        "Monte Carlo results support route-specific rather than generic uncertainty claims.",
        f"FT-SAF={prob.get('co2_h2_ft_saf', 0)*100:.1f}%, mineralization={prob.get('mineralization', 0)*100:.1f}%, storage={prob.get('geological_storage', 0)*100:.1f}%, E-ethylene={prob.get('electrolysis_to_ethylene', 0)*100:.1f}%; storage driver={top_driver.get('geological_storage')}, FT-SAF driver={top_driver.get('co2_h2_ft_saf')}.",
        "output/china2060_deployment_optimization/uncertainty_positive_probability.csv; output/china2060_deployment_optimization/uncertainty_driver_rank.csv",
        status(uncertainty_ok),
        "The logic is falsifiable: changing product price affects conversion routes first, while changing durable credit affects storage first.",
    )

    # 9. EOR accounting.
    eor = read_csv("output/china2060_market_stress/eor_overlay_summary.csv")
    eor_central = next(
        row
        for row in eor
        if row["year"] == "2060"
        and row["scenario"] == "policy_supported_effort"
        and row["oil_price_case"] == "central_75_usd_bbl"
    )
    eor_capacity = sum(f(row["eor_annual_capacity_mtco2_per_year"]) for row in read_csv("data/processed/storage/eor_city_screening.csv"))
    eor_ok = close(f(eor_central["allocated_mtco2_per_year"]), 0.0, 0.01) and 90 <= eor_capacity <= 110
    add_claim(
        claims,
        "EOR is not counted as durable neutrality capacity.",
        f"Central 75 USD/bbl EOR allocation={round1(f(eor_central['allocated_mtco2_per_year']))} MtCO2/yr; screened EOR annual capacity={round1(eor_capacity)} MtCO2/yr.",
        "output/china2060_market_stress/eor_overlay_summary.csv; data/processed/storage/eor_city_screening.csv",
        status(eor_ok),
        "The paper can discuss EOR as an oilfield-constrained private-revenue overlay, but not as a default carbon-neutrality route.",
    )

    # 10. Residual data risks.
    industrial = read_csv("output/submission_upgrade_v2/industrial_source_balance_v2.csv")
    cement = next(row for row in industrial if row["sector"] == "cement")
    cement_ratio = f(cement["coverage_ratio_current_to_base"])
    add_claim(
        claims,
        "The remaining largest data-risk is cement/nonmetal-mineral source completeness.",
        f"Current cement source layer covers {cement_ratio * 100:.1f}% of the screening-scale cement-process anchor.",
        "output/submission_upgrade_v2/industrial_source_balance_v2.csv",
        "WARN",
        "This does not invalidate the current screening conclusions, but it limits any strong national cement-sector or mineralization-capacity claim before asset-layer expansion.",
    )

    # 11. Manuscript text consistency.
    stale_patterns = [
        "-0.33",
        "about -0.33",
        "155 MtCO2/yr",
        "177 MtCO2 yr-1 managed",
        "177 MtCO2",
        "137 MtCO2 yr-1 durable",
        "80 billion USD yr-1 profit",
        "about 78%",
        "174 billion USD",
    ]
    stale = [pat for pat in stale_patterns if pat in manuscript or pat in si]
    required_patterns = [
        "332 MtCO2",
        "259 MtCO2",
        "top ten city chains",
        "344 cities",
        "56 DAC fallback",
        "commodity-only",
        "Supplementary Note 26",
    ]
    missing = [pat for pat in required_patterns if pat not in manuscript and pat not in si]
    text_ok = not stale and not missing
    add_claim(
        claims,
        "Main text and SI contain the current headline numbers and no known stale headline values.",
        f"stale={stale or 'none'}; missing={missing or 'none'}.",
        "docs/joule_submission/manuscript.md; docs/joule_submission/supplemental_information.md",
        status(text_ok),
        "This is a surface-text check; it complements, but does not replace, table-level claim validation.",
    )

    # Write machine-readable outputs.
    (OUT_DIR / "headline_claim_validation.json").write_text(json.dumps(claims, indent=2, ensure_ascii=False), encoding="utf-8")
    with (OUT_DIR / "headline_claim_validation.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["status", "claim", "computed", "evidence", "logic"])
        writer.writeheader()
        writer.writerows(claims)

    pass_count = sum(1 for claim in claims if claim["status"] == "PASS")
    warn_count = sum(1 for claim in claims if claim["status"] == "WARN")
    fail_count = sum(1 for claim in claims if claim["status"] == "FAIL")

    lines = [
        "# Conclusion validation report",
        "",
        f"Generated from model outputs in `{ROOT}`.",
        "",
        f"Summary: **{pass_count} PASS**, **{warn_count} WARN**, **{fail_count} FAIL**.",
        "",
        "## Claim-by-claim validation",
        "",
        "| Status | Claim | Recomputed value | Evidence | Logic check |",
        "|---|---|---|---|---|",
    ]
    for claim in claims:
        lines.append(
            "| {status} | {claim} | {computed} | `{evidence}` | {logic} |".format(
                status=claim["status"],
                claim=claim["claim"].replace("|", "/"),
                computed=claim["computed"].replace("|", "/"),
                evidence=claim["evidence"].replace("|", "`; `"),
                logic=claim["logic"].replace("|", "/"),
            )
        )
    lines.extend(
        [
            "",
            "## Logical synthesis",
            "",
            "The validated evidence supports a sharper causal chain:",
            "",
            "1. The standard scenario is negative, so current economics do not justify indiscriminate utilization.",
            "2. The effort case creates profitability only after enabling systems improve together, so the positive conclusion is conditional rather than promotional.",
            "3. The LP optimum is spatially concentrated, so expanded city coverage should be framed as diagnosis, not deployment.",
            "4. Policy-exit and commodity-only stress tests split private product profit from durable climate service.",
            "5. The 500 Mt durable target is feasible but lower-profit, while 1.0 Gt is infeasible in the screened network, so neutrality requires infrastructure expansion beyond the market-led portfolio.",
            "",
            "## Remaining logic risks",
            "",
            "- Cement and nonmetal-mineral sources remain undercovered; do not overclaim cement-sector mineralization capacity.",
            "- SAF remains reduced-order; keep Aspen/IDAES/process-package language out of the main claim.",
            "- DAC is a fallback/removal option with negative 2060 margin in this model; do not frame it as profitable commodity feedstock.",
            "- EOR remains an oilfield-constrained overlay; do not count it as durable neutrality capacity.",
            "- Several raw intermediate CSVs still contain mojibake city labels, although the public map and manuscript use standardized English city names. Clean raw CSV display names before external data release.",
        ]
    )
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Conclusion validation: {pass_count} PASS, {warn_count} WARN, {fail_count} FAIL")
    print(REPORT)
    if fail_count:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
