"""Finalize annual optimistic-proxy outputs after LP/frontier generation.

This script deliberately avoids reading the multi-GB combined detail CSVs in
full. It uses bounded samples for schema/audit checks and existing small annual
summary/LP outputs for final regression integration.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import shutil
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "scripts"
SRC = ROOT / "src"
for path in (SCRIPT_DIR, SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from run_annual_optimistic_proxy_pipeline import (  # noqa: E402
    OUT,
    REQUIRED_DETAIL_FIELDS,
    YEARS,
    add_meta,
    audit_outputs,
    f,
    read_csv,
    scenario_comparison,
    update_interactive_map_summary,
    write_csv,
)


FINAL_OPT = ROOT / "output" / "china2060_deployment_optimization"
MAP_DATA = ROOT / "docs" / "interactive_map" / "data"


def sample_csv(path: Path, limit: int) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            rows.append(row)
            if len(rows) >= limit:
                break
    return rows


def annual_detail_sample(suffix: str, limit_per_year: int) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for year in YEARS:
        path = OUT / f"profit_detail_optimistic_proxy_{year}_{suffix}.csv"
        if not path.exists() or path.stat().st_size < 1024:
            raise SystemExit(f"Missing or small annual detail file: {path}")
        rows.extend(sample_csv(path, limit_per_year))
    return rows


def file_digest(path: Path, max_bytes: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        remaining = max_bytes
        while remaining > 0:
            chunk = handle.read(min(1024 * 1024, remaining))
            if not chunk:
                break
            h.update(chunk)
            remaining -= len(chunk)
    return h.hexdigest()[:16]


def stream_detail_file_profile(path: Path, suffix: str, year: int) -> dict[str, Any]:
    """Profile one annual detail file without loading it into memory."""
    required = set(REQUIRED_DETAIL_FIELDS)
    continuous_fields = [
        "margin_usd_per_tco2",
        "annual_margin_musd_per_year",
        "deployable_mtco2_per_year",
        "adjusted_net_avoided_tco2e_per_tco2",
        "net_durable_retained_kgco2e_per_tco2",
        "product_revenue_usd_per_tco2",
        "policy_revenue_usd_per_tco2",
        "capture_cost_usd_per_tco2",
        "transport_cost_usd_per_tco2",
    ]
    nonnegative_fields = [
        "deployable_mtco2_per_year",
        "managed_co2_kg_per_tco2",
        "durable_retained_co2_kg_per_tco2",
        "co2_stored_kg_per_tco2",
        "co2_end_of_life_release_kg_per_tco2",
        "product_revenue_usd_per_tco2",
        "capture_cost_usd_per_tco2",
        "transport_cost_usd_per_tco2",
    ]
    row_count = 0
    nonfinite_count = 0
    negative_count = 0
    integer_like_count = 0
    continuous_observations = 0
    eor_durable_violations = 0
    negative_policy_revenue_rows = 0
    min_policy_revenue = math.inf
    durable_positive_rows = 0
    climate_negative_rows = 0
    profitable_climate_negative_rows = 0
    fieldnames: list[str] = []

    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        for row in reader:
            row_count += 1
            pathway = str(row.get("pathway", "")).lower()
            net_durable = f(row.get("net_durable_retained_kgco2e_per_tco2"))
            if math.isfinite(net_durable) and net_durable > 1e-9:
                durable_positive_rows += 1
                if "eor" in pathway:
                    eor_durable_violations += 1
            if f(row.get("adjusted_net_avoided_tco2e_per_tco2"), 0.0) < -1e-9:
                climate_negative_rows += 1
                if f(row.get("margin_usd_per_tco2"), 0.0) > 1e-9:
                    profitable_climate_negative_rows += 1
            policy_revenue = f(row.get("policy_revenue_usd_per_tco2"))
            if math.isfinite(policy_revenue):
                min_policy_revenue = min(min_policy_revenue, policy_revenue)
                if policy_revenue < -1e-9:
                    negative_policy_revenue_rows += 1
            for field in continuous_fields:
                if field not in row:
                    continue
                value = f(row.get(field))
                if not math.isfinite(value):
                    nonfinite_count += 1
                    continue
                continuous_observations += 1
                if abs(value - round(value)) <= 1e-9:
                    integer_like_count += 1
            for field in nonnegative_fields:
                if field in row and f(row.get(field), 0.0) < -1e-9:
                    negative_count += 1

    missing = sorted(required - set(fieldnames))
    integer_like_share = integer_like_count / continuous_observations if continuous_observations else math.nan
    return {
        "year": year,
        "suffix": suffix,
        "file_name": path.name,
        "bytes": path.stat().st_size,
        "row_count": row_count,
        "missing_required_fields": ";".join(missing),
        "nonfinite_continuous_values": nonfinite_count,
        "negative_nonnegative_values": negative_count,
        "integer_like_share_continuous_fields": round(integer_like_share, 6) if math.isfinite(integer_like_share) else "",
        "eor_durable_violations": eor_durable_violations,
        "negative_policy_revenue_rows_allowed": negative_policy_revenue_rows,
        "min_policy_revenue_usd_per_tco2": round(min_policy_revenue, 6) if math.isfinite(min_policy_revenue) else "",
        "durable_positive_rows": durable_positive_rows,
        "climate_negative_rows": climate_negative_rows,
        "profitable_climate_negative_rows": profitable_climate_negative_rows,
        "sha256_first_mb": file_digest(path),
        "full_stream_profile": 1,
    }


def annual_detail_integrity_manifest() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for year in YEARS:
        for suffix in ["all_climate", "net_positive"]:
            path = OUT / f"profit_detail_optimistic_proxy_{year}_{suffix}.csv"
            if not path.exists():
                rows.append(
                    {
                        "year": year,
                        "suffix": suffix,
                        "file_name": path.name,
                        "bytes": 0,
                        "row_count": 0,
                        "missing_required_fields": "missing_file",
                        "nonfinite_continuous_values": "",
                        "negative_nonnegative_values": "",
                        "integer_like_share_continuous_fields": "",
                        "eor_durable_violations": "",
                        "negative_policy_revenue_rows_allowed": "",
                        "min_policy_revenue_usd_per_tco2": "",
                        "durable_positive_rows": "",
                        "climate_negative_rows": "",
                        "profitable_climate_negative_rows": "",
                        "sha256_first_mb": "",
                        "full_stream_profile": 0,
                    }
                )
                continue
            rows.append(stream_detail_file_profile(path, suffix, year))
    return rows


def lightweight_figure_data_manifest() -> list[dict[str, Any]]:
    panels = [
        ("Fig. 1", "all", "output/optimistic_proxy/optimistic_proxy_run_metrics_annual_2030_2060.csv", "annual model grammar and source/destination time variation"),
        ("Fig. 2", "all", "docs/interactive_map/data/city_metrics.json", "city-level diagnostic map from annual LP summary"),
        ("Fig. 3", "all", "output/optimistic_proxy/optimistic_proxy_pathway_summary_annual_2030_2060.csv", "annual route-profitability windows"),
        ("Fig. 4", "all", "output/optimistic_proxy/profit_detail_optimistic_proxy_2030_2060_net_positive.csv", "route-level cost/revenue mechanisms"),
        ("Fig. 5", "all", "output/optimistic_proxy/optimistic_proxy_scenario_comparison_annual_2030_2060.csv", "policy, market, energy and shock dependence"),
        ("Fig. 6", "all", "output/optimistic_proxy/optimistic_proxy_route_frontier_annual_2030_2060.csv", "durable target feasibility frontier"),
        ("SI", "annual QA", "output/optimistic_proxy/optimistic_proxy_carbon_accounting_qa_annual_2030_2060.csv", "carbon fate separation QA"),
        ("SI", "constraints", "output/optimistic_proxy/optimistic_proxy_lp_constraint_usage_annual_2030_2060.csv", "resource and binding-constraint audit"),
    ]
    rows: list[dict[str, Any]] = []
    for fig, panel, rel, claim in panels:
        path = ROOT / rel
        rows.append(
            {
                "figure_id": fig,
                "panel_id": panel,
                "source_csv": rel,
                "script": "scripts/finalize_annual_optimistic_proxy_outputs.py",
                "scenario": "optimistic_proxy",
                "bytes": path.stat().st_size if path.exists() else "",
                "sha256_first_mb": file_digest(path) if path.exists() else "",
                "key_fields": "run_year, scenario_name, pathway, margin, durable, profit, evidence grade",
                "claim_supported": claim,
                "large_file_note": "hash is first 1 MB only for multi-GB detail files",
            }
        )
    return rows


def resource_summary_final(constraint_rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    wanted = {
        "regional_green_h2_supply": "available_green_h2_mt_per_year",
        "regional_low_carbon_power": "available_low_carbon_power_twh_per_year",
        "storage_basin_annual_injection": "storage_injection_capacity_mtco2_per_year",
        "storage_well_drilling_capacity": "storage_wellfield_ramp_limit_mtco2_per_year",
        "transport_corridor_capacity": "transport_capacity_mtco2_per_year",
        "product_market_capacity": "product_capacity_mt_product_per_year",
    }
    rows: list[dict[str, Any]] = []
    for row in constraint_rows:
        if row.get("scenario") != "policy_supported_effort":
            continue
        if row.get("objective") not in {"profit_max", "climate_constrained_profit_max"}:
            continue
        ctype = row.get("constraint_type")
        if ctype not in wanted:
            continue
        rows.append(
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
    return rows


def promote_annual_lp_outputs() -> None:
    FINAL_OPT.mkdir(parents=True, exist_ok=True)
    lp_summary = read_csv(OUT / "optimistic_proxy_lp_summary_annual_2030_2060.csv")
    frontier = read_csv(OUT / "optimistic_proxy_route_frontier_annual_2030_2060.csv")
    if not lp_summary or not frontier:
        raise SystemExit("Cannot promote annual LP summary without frontier rows.")
    target_frontier = [
        row for row in frontier
        if str(row.get("durable_target_mtco2_per_year", "")) not in {"", "nan"}
    ]
    combined: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str, str]] = set()
    for row in [*lp_summary, *target_frontier]:
        key = (
            str(row.get("year", "")),
            str(row.get("scenario", "")),
            str(row.get("objective", "")),
            str(row.get("climate_constraint", "")),
            str(row.get("durable_target_mtco2_per_year", "")),
        )
        if key in seen:
            continue
        seen.add(key)
        combined.append(row)
    write_csv(FINAL_OPT / "lp_deployment_summary.csv", combined)
    copies = {
        OUT / "optimistic_proxy_lp_allocations_annual_2030_2060.csv": FINAL_OPT / "lp_top_allocations.csv",
        OUT / "optimistic_proxy_lp_constraint_usage_annual_2030_2060.csv": FINAL_OPT / "lp_constraint_binding_report.csv",
        OUT / "optimistic_proxy_route_frontier_annual_2030_2060.csv": FINAL_OPT / "profit_vs_durable_frontier.csv",
    }
    for src, dst in copies.items():
        if not src.exists() or src.stat().st_size == 0:
            raise SystemExit(f"Cannot promote missing annual LP output: {src}")
        shutil.copy2(src, dst)


def write_annual_audit() -> None:
    all_sample = annual_detail_sample("all_climate", 200)
    net_sample = annual_detail_sample("net_positive", 100)
    run_metrics = read_csv(OUT / "optimistic_proxy_run_metrics_annual_2030_2060.csv")
    lp_summaries = read_csv(OUT / "optimistic_proxy_lp_summary_annual_2030_2060.csv")
    frontier = read_csv(OUT / "optimistic_proxy_route_frontier_annual_2030_2060.csv")
    constraints = read_csv(OUT / "optimistic_proxy_lp_constraint_usage_annual_2030_2060.csv")
    integrity = annual_detail_integrity_manifest()
    write_csv(OUT / "optimistic_proxy_detail_file_integrity_annual_2030_2060.csv", integrity)

    audit_rows, score = audit_outputs(all_sample, net_sample, run_metrics, lp_summaries, frontier, constraints)
    expected_profiles = len(YEARS) * 2
    profile_ok = (
        len(integrity) == expected_profiles
        and all(int(row.get("full_stream_profile", 0)) == 1 for row in integrity)
        and all(int(row.get("row_count", 0)) > 0 for row in integrity)
        and all(not row.get("missing_required_fields") for row in integrity)
        and all(int(row.get("negative_nonnegative_values", 0)) == 0 for row in integrity)
        and all(int(row.get("eor_durable_violations", 0)) == 0 for row in integrity)
    )
    all_rows_total = sum(int(row.get("row_count", 0)) for row in integrity if row.get("suffix") == "all_climate")
    net_rows_total = sum(int(row.get("row_count", 0)) for row in integrity if row.get("suffix") == "net_positive")
    integer_shares = [
        f(row.get("integer_like_share_continuous_fields"))
        for row in integrity
        if math.isfinite(f(row.get("integer_like_share_continuous_fields")))
    ]
    detail = (
        f"profiles={len(integrity)}/{expected_profiles}; all_rows={all_rows_total:,}; "
        f"net_rows={net_rows_total:,}; max_integer_like_share={max(integer_shares) if integer_shares else math.nan:.3f}; "
        f"eor_durable_violations={sum(int(row.get('eor_durable_violations', 0)) for row in integrity)}"
    )
    audit_rows.append(
        {
            "check": "annual_detail_full_stream_integrity",
            "status": "pass" if profile_ok else "fail",
            "detail": detail,
        }
    )
    if not profile_ok:
        score = min(score, 92)
    all_files = sum((OUT / f"profit_detail_optimistic_proxy_{year}_all_climate.csv").exists() for year in YEARS)
    net_files = sum((OUT / f"profit_detail_optimistic_proxy_{year}_net_positive.csv").exists() for year in YEARS)
    combined_ok = all(
        (OUT / name).exists() and (OUT / name).stat().st_size > 1024
        for name in [
            "profit_detail_optimistic_proxy_2030_2060_all_climate.csv",
            "profit_detail_optimistic_proxy_2030_2060_net_positive.csv",
            "optimistic_proxy_route_frontier_annual_2030_2060.csv",
        ]
    )
    detail_ok = all_files == len(YEARS) and net_files == len(YEARS) and combined_ok
    audit_rows.append(
        {
            "check": "annual_detail_and_combined_files",
            "status": "pass" if detail_ok else "fail",
            "detail": f"all={all_files}/{len(YEARS)}; net={net_files}/{len(YEARS)}; combined={int(combined_ok)}",
        }
    )
    if not detail_ok:
        score = min(score, 90)
    write_csv(OUT / "final_spatiotemporal_model_audit.csv", audit_rows)
    lines = [
        "# Annual Optimistic Proxy Audit",
        "",
        f"Score: {score}/100",
        "",
        "Finalized from annual per-year detail files. Annual detail files are full-stream profiled; large combined detail files are verified by existence, size, and manifest hash rather than loaded into memory.",
        "",
        "| Check | Status | Detail |",
        "|---|---:|---|",
    ]
    for row in audit_rows:
        lines.append(f"| {row['check']} | {row['status']} | {row['detail']} |")
    (OUT / "final_spatiotemporal_model_audit.md").write_text("\n".join(lines), encoding="utf-8")


def update_public_map_summary(lp_summaries: list[dict[str, str]]) -> None:
    update_interactive_map_summary(lp_summaries)
    # Keep a machine-readable LP summary beside the map data so that the public
    # map package can be regenerated without touching old deployment outputs.
    MAP_DATA.mkdir(parents=True, exist_ok=True)
    (MAP_DATA / "annual_lp_summary_2030_2060.json").write_text(
        json.dumps(lp_summaries, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


def main() -> None:
    lp_summaries = read_csv(OUT / "optimistic_proxy_lp_summary_annual_2030_2060.csv")
    constraints = read_csv(OUT / "optimistic_proxy_lp_constraint_usage_annual_2030_2060.csv")
    if not lp_summaries or not constraints:
        raise SystemExit("Annual LP outputs are missing; run build_annual_optimistic_proxy_aggregates.py first.")

    write_csv(OUT / "optimistic_proxy_scenario_comparison_annual_2030_2060.csv", scenario_comparison(lp_summaries))
    write_csv(OUT / "optimistic_proxy_resource_constraints_annual_2030_2060.csv", resource_summary_final(constraints))
    write_csv(OUT / "optimistic_proxy_figure_data_manifest_annual_2030_2060.csv", lightweight_figure_data_manifest())
    update_public_map_summary(lp_summaries)
    promote_annual_lp_outputs()
    write_annual_audit()
    print("Annual optimistic proxy finalization complete.")


if __name__ == "__main__":
    main()
