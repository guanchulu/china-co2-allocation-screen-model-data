"""Conservative sensitivity for C-grade recycled-carbon product revenue.

The manuscript claim being stress-tested is that private profitability and
durable climate service are separate accounting ledgers. In the current input
tables the effort-case product target price equals the route product price for
selected C-grade recycled-carbon routes, so the explicit price-delta premium is
zero. This script therefore reports that diagnostic and then applies a more
conservative haircut to product revenue already embedded in base route margins.
"""

from __future__ import annotations

import csv
import math
import sys
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "scripts"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import optimize_and_uncertainty_screen as opt  # noqa: E402


OUT = ROOT / "output" / "c_grade_recycled_premium_sensitivity_20260516"
YEARS = list(range(2030, 2061))
SCENARIO_NAME = "policy_supported_effort"
CLIMATE_CONSTRAINT = "positive_net_avoided"


def f(value: Any, default: float = 0.0) -> float:
    return opt.f(value, default)


def read_records(year: int) -> list[dict[str, str]]:
    annual = ROOT / "output" / "optimistic_proxy" / f"profit_detail_optimistic_proxy_{year}_all_climate.csv"
    if annual.exists():
        return opt.read_csv(annual)
    fallback = ROOT / "output" / "china2060_optimistic_profitability" / f"china2060_{year}_profit_detail.csv"
    return opt.read_csv(fallback)


def target_c_recycled(row: dict[str, str]) -> bool:
    return (
        str(row.get("result_evidence_grade", "")).strip() == "C"
        and str(row.get("outlet_type", "")).strip() == "recycled_carbon_product"
    )


def explicit_positive_premium(row: dict[str, str], scenario: Any, prices: dict[tuple[int, str], dict[str, float]]) -> float:
    if not target_c_recycled(row):
        return 0.0
    base_price = f(row.get("product_price_usd_per_kg"))
    target_price = opt.target_product_price(row, scenario, prices)
    marketable = f(row.get("marketable_product_kg_per_tco2"))
    return max(0.0, target_price - base_price) * marketable


def stressed_margin_factory(
    base_adjusted_margin: Callable[[dict[str, str], Any, dict[tuple[int, str], dict[str, float]]], float],
    *,
    explicit_premium_scale: float = 1.0,
    product_revenue_scale: float = 1.0,
) -> Callable[[dict[str, str], Any, dict[tuple[int, str], dict[str, float]]], float]:
    def adjusted_margin(row: dict[str, str], scenario: Any, prices: dict[tuple[int, str], dict[str, float]]) -> float:
        value = base_adjusted_margin(row, scenario, prices)
        if not target_c_recycled(row):
            return value
        value -= explicit_positive_premium(row, scenario, prices) * (1.0 - explicit_premium_scale)
        value -= f(row.get("product_revenue_usd_per_tco2")) * (1.0 - product_revenue_scale)
        return value

    return adjusted_margin


STRESSES = [
    {
        "stress_id": "baseline",
        "stress_label": "Baseline effort case",
        "explicit_premium_scale": 1.0,
        "product_revenue_scale": 1.0,
    },
    {
        "stress_id": "explicit_premium_removed",
        "stress_label": "Remove explicit C-grade recycled price premium only",
        "explicit_premium_scale": 0.0,
        "product_revenue_scale": 1.0,
    },
    {
        "stress_id": "c_recycled_product_revenue_50pct",
        "stress_label": "Halve C-grade recycled product revenue embedded in margin",
        "explicit_premium_scale": 1.0,
        "product_revenue_scale": 0.5,
    },
    {
        "stress_id": "c_recycled_product_revenue_removed",
        "stress_label": "Remove C-grade recycled product revenue embedded in margin",
        "explicit_premium_scale": 1.0,
        "product_revenue_scale": 0.0,
    },
]


def group_selected(rows: list[dict[str, Any]]) -> dict[str, float]:
    metrics = {
        "c_recycled_managed_mtco2_per_year": 0.0,
        "c_recycled_durable_mtco2_per_year": 0.0,
        "c_recycled_net_avoided_mtco2e_per_year": 0.0,
        "c_recycled_profit_busd_per_year": 0.0,
        "durable_route_profit_busd_per_year": 0.0,
        "durable_route_managed_mtco2_per_year": 0.0,
        "b_grade_managed_mtco2_per_year": 0.0,
        "c_grade_managed_mtco2_per_year": 0.0,
        "selected_row_count": float(len(rows)),
    }
    for row in rows:
        allocated = f(row.get("allocated_mtco2_per_year"))
        profit_busd = f(row.get("profit_musd_per_year")) / 1000.0
        durable = allocated * f(row.get("durable_flag"))
        net_avoided = f(row.get("net_avoided_mtco2e_per_year"))
        grade = str(row.get("result_evidence_grade", "")).strip()
        if grade == "B":
            metrics["b_grade_managed_mtco2_per_year"] += allocated
        if grade == "C":
            metrics["c_grade_managed_mtco2_per_year"] += allocated
        if int(f(row.get("durable_flag"))) == 1:
            metrics["durable_route_profit_busd_per_year"] += profit_busd
            metrics["durable_route_managed_mtco2_per_year"] += allocated
        if grade == "C" and str(row.get("outlet_type", "")).strip() == "recycled_carbon_product":
            metrics["c_recycled_managed_mtco2_per_year"] += allocated
            metrics["c_recycled_durable_mtco2_per_year"] += durable
            metrics["c_recycled_net_avoided_mtco2e_per_year"] += net_avoided
            metrics["c_recycled_profit_busd_per_year"] += profit_busd
    return metrics


def diagnostic_price_premium(records: list[dict[str, str]], scenario: Any, prices: dict[tuple[int, str], dict[str, float]]) -> dict[str, float]:
    target_rows = [row for row in records if target_c_recycled(row)]
    positive = [explicit_positive_premium(row, scenario, prices) for row in target_rows]
    return {
        "c_recycled_candidate_count": float(len(target_rows)),
        "max_explicit_price_premium_usd_per_tco2": max(positive) if positive else 0.0,
        "mean_explicit_price_premium_usd_per_tco2": sum(positive) / len(positive) if positive else 0.0,
    }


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


def fmt(value: Any, digits: int = 1) -> str:
    if value == "" or value is None:
        return "NA"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if math.isnan(number):
        return "NA"
    return f"{number:.{digits}f}"


def build_report(core_rows: list[dict[str, Any]]) -> str:
    by_stress_2060 = {row["stress_id"]: row for row in core_rows if int(row["year"]) == 2060}
    baseline = by_stress_2060["baseline"]
    removed = by_stress_2060["c_recycled_product_revenue_removed"]
    half = by_stress_2060["c_recycled_product_revenue_50pct"]
    explicit = by_stress_2060["explicit_premium_removed"]
    post_durable_opening = [
        row
        for row in core_rows
        if str(row["success"]) == "1" and float(row["durable_allocated_mtco2_per_year"]) > 1e-9
    ]
    first_durable_year = min(int(row["year"]) for row in post_durable_opening)
    min_durable = min(float(row["durable_allocated_mtco2_per_year"]) for row in post_durable_opening)
    min_profit = min(float(row["profit_busd_per_year"]) for row in post_durable_opening)
    lines = [
        "# Conservative C-grade Recycled-carbon Product-premium Sensitivity",
        "",
        f"Generated: 2026-05-16",
        "",
        "## Test definition",
        "",
        "- Scenario: `policy_supported_effort`.",
        "- LP constraint: `positive_net_avoided`.",
        "- Years: annual `2030-2060`.",
        "- Targeted rows: `result_evidence_grade == C` and `outlet_type == recycled_carbon_product`.",
        "- Diagnostic case: remove only explicit positive product-price premium, defined as `(target_product_price - product_price) * marketable_product_kg_per_tCO2` when positive.",
        "- Conservative cases: halve or remove `product_revenue_usd_per_tco2` for targeted C-grade recycled-carbon rows, because the selected 2060 rows have zero explicit target-price premium and their revenue is already embedded in base route margins.",
        "",
        "## 2060 headline",
        "",
        "| Stress case | Managed (MtCO2 yr-1) | Durable (MtCO2 yr-1) | Net avoided (MtCO2e yr-1) | Profit (BUSD yr-1) | C-grade recycled flow (MtCO2 yr-1) | C-grade recycled profit (BUSD yr-1) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for key in [
        "baseline",
        "explicit_premium_removed",
        "c_recycled_product_revenue_50pct",
        "c_recycled_product_revenue_removed",
    ]:
        row = by_stress_2060[key]
        lines.append(
            "| "
            + row["stress_label"]
            + " | "
            + " | ".join(
                [
                    fmt(row["allocated_mtco2_per_year"]),
                    fmt(row["durable_allocated_mtco2_per_year"]),
                    fmt(row["net_avoided_allocated_mtco2e_per_year"]),
                    fmt(row["profit_busd_per_year"]),
                    fmt(row["c_recycled_managed_mtco2_per_year"]),
                    fmt(row["c_recycled_profit_busd_per_year"]),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            f"- Removing explicit target-price premium alone does not change the 2060 LP result: profit remains {fmt(explicit['profit_busd_per_year'])} BUSD yr-1 versus {fmt(baseline['profit_busd_per_year'])} BUSD yr-1 in the baseline. This is because the selected C-grade recycled rows have zero explicit target-price premium under the current effort price table.",
            f"- Halving embedded product revenue lowers 2060 profit to {fmt(half['profit_busd_per_year'])} BUSD yr-1 but leaves durable service at {fmt(half['durable_allocated_mtco2_per_year'])} MtCO2 yr-1.",
            f"- Fully removing embedded product revenue from C-grade recycled-carbon rows lowers 2060 profit to {fmt(removed['profit_busd_per_year'])} BUSD yr-1, while durable service remains {fmt(removed['durable_allocated_mtco2_per_year'])} MtCO2 yr-1 and C-grade recycled-carbon flow falls to {fmt(removed['c_recycled_managed_mtco2_per_year'])} MtCO2 yr-1.",
            f"- From the first durable-opening year ({first_durable_year}) through 2060, the minimum durable service remains {fmt(min_durable)} MtCO2 yr-1 and the minimum portfolio profit remains {fmt(min_profit, 2)} BUSD yr-1. The conclusion therefore survives this conservative stress in the narrow sense that durable service is not created by recycled-carbon product revenue and must be reported separately from private profit.",
            "- The zero-output years before durable opening are retained in the CSV for annual traceability, but they should not be used to judge whether the profit-versus-durable-service separation holds after the portfolio begins operating.",
            "",
            "## Reviewer-facing wording",
            "",
            "Use cautious language: the sensitivity does not prove product-market revenues are accurate. It shows that the paper's central accounting claim is not dependent on giving C-grade recycled-carbon products an additional effort-case price premium. Under a harsher revenue-removal stress, profit declines materially but durable climate service is still carried by geological storage and mineral products, not by recycled-carbon products.",
            "",
            "## Output files",
            "",
            "- `output/c_grade_recycled_premium_sensitivity_20260516/c_grade_recycled_premium_sensitivity_core.csv`",
            "- `output/c_grade_recycled_premium_sensitivity_20260516/c_grade_recycled_premium_sensitivity_selected_allocations.csv`",
            "- `output/c_grade_recycled_premium_sensitivity_20260516/c_grade_recycled_premium_sensitivity_2060_allocations.csv`",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    scenario = opt.scenario_by_name()[SCENARIO_NAME]
    prices = opt.load_price_table()
    base_adjusted_margin = opt.adjusted_margin
    core_rows: list[dict[str, Any]] = []
    selected_rows: list[dict[str, Any]] = []
    for stress in STRESSES:
        opt.adjusted_margin = stressed_margin_factory(
            base_adjusted_margin,
            explicit_premium_scale=float(stress["explicit_premium_scale"]),
            product_revenue_scale=float(stress["product_revenue_scale"]),
        )
        opt.CONSTRAINT_REPORTS.clear()
        for year in YEARS:
            records = read_records(year)
            source_caps, dest_caps = opt.load_capacities(year)
            summary, rows = opt.solve_lp(
                year,
                scenario,
                records,
                source_caps,
                dest_caps,
                prices,
                climate_constraint=CLIMATE_CONSTRAINT,
            )
            grouped = group_selected(rows)
            diagnostic = diagnostic_price_premium(records, scenario, prices)
            out_summary = {
                "stress_id": stress["stress_id"],
                "stress_label": stress["stress_label"],
                "explicit_premium_scale": stress["explicit_premium_scale"],
                "product_revenue_scale": stress["product_revenue_scale"],
                **summary,
                **grouped,
                **diagnostic,
            }
            allocated = f(out_summary.get("allocated_mtco2_per_year"))
            durable = f(out_summary.get("durable_allocated_mtco2_per_year"))
            profit = f(out_summary.get("profit_busd_per_year"))
            out_summary["durable_share_of_managed"] = durable / allocated if allocated > 0 else ""
            out_summary["c_recycled_profit_share"] = (
                f(out_summary["c_recycled_profit_busd_per_year"]) / profit if abs(profit) > 1e-12 else ""
            )
            out_summary["c_recycled_durable_share"] = (
                f(out_summary["c_recycled_durable_mtco2_per_year"]) / durable if durable > 0 else ""
            )
            out_summary["profit_durable_separation_holds"] = int(
                bool(summary.get("success"))
                and f(out_summary.get("c_recycled_durable_mtco2_per_year")) <= 1e-9
                and durable > 0
            )
            core_rows.append(out_summary)
            for row in rows:
                selected_rows.append(
                    {
                        "stress_id": stress["stress_id"],
                        "stress_label": stress["stress_label"],
                        **row,
                    }
                )
    opt.adjusted_margin = base_adjusted_margin
    write_csv(OUT / "c_grade_recycled_premium_sensitivity_core.csv", core_rows)
    write_csv(OUT / "c_grade_recycled_premium_sensitivity_selected_allocations.csv", selected_rows)
    write_csv(
        OUT / "c_grade_recycled_premium_sensitivity_2060_allocations.csv",
        [row for row in selected_rows if int(row["year"]) == 2060],
    )
    (OUT / "c_grade_recycled_premium_sensitivity_report.md").write_text(
        build_report(core_rows),
        encoding="utf-8",
    )
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
