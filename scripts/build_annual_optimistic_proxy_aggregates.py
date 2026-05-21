"""Build annual optimistic-proxy aggregate outputs from completed year files.

The full annual pipeline can recompute every year and hold large combined
tables in memory. This resume-oriented builder assumes the per-year detail
files already exist, then:

1. streams combined detail CSVs;
2. rebuilds annual pathway/run/capacity summaries year by year;
3. runs annual LP/frontier from the per-year detail files;
4. writes QA and manifest outputs; and
5. promotes the annual LP outputs to the final optimization interface used by
   the strict multi-scenario regression audit.
"""

from __future__ import annotations

import csv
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

from co2alloc.cli import _apply_policy_source  # noqa: E402
from co2alloc.spatial import load_destinations, load_sources  # noqa: E402
from run_annual_optimistic_proxy_pipeline import (  # noqa: E402
    DATA,
    INPUT_DIR,
    OUT,
    YEARS,
    add_meta,
    audit_outputs,
    carbon_accounting_qa,
    destination_capacity_summary_rows,
    effort_rows,
    f,
    figure_data_manifest,
    read_csv,
    resource_summary,
    run_lp_and_frontier,
    scenario_comparison,
    scale_destinations_for_year,
    scale_sources_for_year,
    source_capacity_summary_rows,
    update_interactive_map_summary,
    write_csv,
)
from run_china2060_optimistic_profitability import (  # noqa: E402
    optimistic_destinations,
    scenario_for_effort,
    summarize_pathways,
    summarize_year,
)


FINAL_OPT = ROOT / "output" / "china2060_deployment_optimization"
CHINA_OUT = ROOT / "output" / "china2060_optimistic_profitability"


def detail_path(year: int, suffix: str) -> Path:
    return OUT / f"profit_detail_optimistic_proxy_{year}_{suffix}.csv"


def require_annual_detail_files() -> None:
    missing: list[str] = []
    small: list[str] = []
    for year in YEARS:
        for suffix in ("all_climate", "net_positive"):
            path = detail_path(year, suffix)
            if not path.exists():
                missing.append(path.name)
            elif path.stat().st_size < 1024:
                small.append(path.name)
    if missing or small:
        raise SystemExit(
            "Annual detail files are incomplete. "
            f"missing={missing[:10]} small={small[:10]}"
        )


def stream_concat(suffix: str, out_name: str) -> None:
    """Concatenate per-year CSVs without materializing the combined table."""

    target = OUT / out_name
    target.parent.mkdir(parents=True, exist_ok=True)
    header: str | None = None
    with target.open("w", encoding="utf-8", newline="") as out_handle:
        for year in YEARS:
            path = detail_path(year, suffix)
            with path.open(encoding="utf-8-sig", newline="") as in_handle:
                first = in_handle.readline()
                if not first:
                    raise SystemExit(f"Empty annual detail file: {path}")
                normalized = first.lstrip("\ufeff")
                if header is None:
                    header = normalized
                    out_handle.write(header)
                elif normalized.strip() != header.strip():
                    raise SystemExit(f"Header mismatch in {path}")
                shutil.copyfileobj(in_handle, out_handle, length=1024 * 1024)


def load_year_rows(year: int, suffix: str = "all_climate") -> list[dict[str, str]]:
    rows = read_csv(detail_path(year, suffix))
    if not rows:
        raise SystemExit(f"No rows loaded from {detail_path(year, suffix)}")
    return rows


def annual_destinations_for_metric(year: int, base_destinations: list[Any], effort: dict[str, Any]) -> list[Any]:
    destinations_path = DATA / f"spatial_destinations_optimistic_proxy_{year}.csv"
    base = scenario_for_effort(effort)
    if destinations_path.exists():
        destinations = load_destinations(destinations_path)
    else:
        destinations = scale_destinations_for_year(optimistic_destinations(base_destinations, effort), year)
    return _apply_policy_source(destinations, base, "cli")


def build_summaries_and_qa() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    efforts = effort_rows()
    sources = load_sources(INPUT_DIR / "spatial_sources_real.csv")
    base_destinations = load_destinations(INPUT_DIR / "spatial_destinations_real.csv")

    pathway_rows: list[dict[str, Any]] = []
    run_metrics: list[dict[str, Any]] = []
    source_capacity_rows: list[dict[str, Any]] = []
    destination_capacity_rows: list[dict[str, Any]] = []
    carbon_qa_rows: list[dict[str, Any]] = []
    audit_all_sample: list[dict[str, Any]] = []
    audit_net_sample: list[dict[str, Any]] = []

    for year in YEARS:
        records = load_year_rows(year, "all_climate")
        net_positive = load_year_rows(year, "net_positive")
        effort = efforts[year]
        year_sources = scale_sources_for_year(sources, year)
        destinations = annual_destinations_for_metric(year, base_destinations, effort)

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
        source_capacity_rows.extend(add_meta(row) for row in source_capacity_summary_rows(sources, year))
        destination_capacity_rows.extend(add_meta(row) for row in destination_capacity_summary_rows(base_destinations, year))
        carbon_qa_rows.extend(carbon_accounting_qa(records))

        # Keep a bounded sample for the existing audit helper. The strict annual
        # regression separately checks full-file presence; this sample is only
        # for schema, non-integer and carbon-accounting sanity.
        audit_all_sample.extend(records[:200])
        audit_net_sample.extend(net_positive[:200])
        print(f"summarized annual optimistic proxy {year}: all={len(records)} net_positive={len(net_positive)}")

    write_csv(OUT / "optimistic_proxy_pathway_summary_annual_2030_2060.csv", pathway_rows)
    write_csv(OUT / "optimistic_proxy_run_metrics_annual_2030_2060.csv", run_metrics)
    write_csv(OUT / "optimistic_proxy_source_capacity_annual_2030_2060.csv", source_capacity_rows)
    write_csv(OUT / "optimistic_proxy_destination_capacity_annual_2030_2060.csv", destination_capacity_rows)
    write_csv(OUT / "optimistic_proxy_carbon_accounting_qa_annual_2030_2060.csv", carbon_qa_rows)
    write_csv(CHINA_OUT / "china2060_system_summary.csv", run_metrics)
    write_csv(CHINA_OUT / "china2060_pathway_summary.csv", pathway_rows)
    return audit_all_sample, audit_net_sample, pathway_rows, run_metrics, carbon_qa_rows, source_capacity_rows


def promote_annual_lp_outputs() -> None:
    """Make the strict regression consume the annual LP as the final model."""

    FINAL_OPT.mkdir(parents=True, exist_ok=True)
    copies = {
        OUT / "optimistic_proxy_lp_summary_annual_2030_2060.csv": FINAL_OPT / "lp_deployment_summary.csv",
        OUT / "optimistic_proxy_lp_allocations_annual_2030_2060.csv": FINAL_OPT / "lp_top_allocations.csv",
        OUT / "optimistic_proxy_lp_constraint_usage_annual_2030_2060.csv": FINAL_OPT / "lp_constraint_binding_report.csv",
        OUT / "optimistic_proxy_route_frontier_annual_2030_2060.csv": FINAL_OPT / "profit_vs_durable_frontier.csv",
    }
    for src, dst in copies.items():
        if not src.exists():
            raise SystemExit(f"Cannot promote missing annual LP output: {src}")
        shutil.copy2(src, dst)


def check_sample_eor_durable(rows: list[dict[str, Any]]) -> bool:
    for row in rows:
        pathway = str(row.get("pathway", "")).lower()
        durable = f(row.get("net_durable_retained_kgco2e_per_tco2"), 0.0)
        if "eor" in pathway and durable > 1e-9:
            return False
    return True


def write_annual_audit(
    all_sample: list[dict[str, Any]],
    net_sample: list[dict[str, Any]],
    run_metrics: list[dict[str, Any]],
    lp_summaries: list[dict[str, Any]],
    frontier: list[dict[str, Any]],
    constraint_rows: list[dict[str, Any]],
) -> None:
    audit_rows, score = audit_outputs(all_sample, net_sample, run_metrics, lp_summaries, frontier, constraint_rows)
    if not check_sample_eor_durable(net_sample):
        score = min(score, 90)
        audit_rows.append({"check": "eor_not_durable_sample", "status": "fail", "detail": "EOR durable retention found in sample"})
    else:
        audit_rows.append({"check": "eor_not_durable_sample", "status": "pass", "detail": "No EOR durable retention in sampled positive rows"})

    # Add a direct annual detail file count because the sampled audit cannot
    # prove every combined row was loaded.
    all_files = sum(1 for year in YEARS if detail_path(year, "all_climate").exists())
    net_files = sum(1 for year in YEARS if detail_path(year, "net_positive").exists())
    full_ok = all_files == len(YEARS) and net_files == len(YEARS)
    audit_rows.append(
        {
            "check": "annual_detail_file_count",
            "status": "pass" if full_ok else "fail",
            "detail": f"all={all_files}/{len(YEARS)}; net_positive={net_files}/{len(YEARS)}",
        }
    )
    if not full_ok:
        score = min(score, 90)

    write_csv(OUT / "final_spatiotemporal_model_audit.csv", audit_rows)
    lines = [
        "# Annual Optimistic Proxy Audit",
        "",
        f"Score: {score}/100",
        "",
        "This audit is built from annual 2030-2060 detail files. Combined detail files are streamed, while schema and carbon-accounting checks use bounded annual samples to avoid loading multi-GB CSVs into memory.",
        "",
        "| Check | Status | Detail |",
        "|---|---:|---|",
    ]
    for row in audit_rows:
        lines.append(f"| {row['check']} | {row['status']} | {row['detail']} |")
    (OUT / "final_spatiotemporal_model_audit.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    CHINA_OUT.mkdir(parents=True, exist_ok=True)
    require_annual_detail_files()

    print("streaming combined all-climate detail")
    stream_concat("all_climate", "profit_detail_optimistic_proxy_2030_2060_all_climate.csv")
    print("streaming combined net-positive detail")
    stream_concat("net_positive", "profit_detail_optimistic_proxy_2030_2060_net_positive.csv")

    all_sample, net_sample, _, run_metrics, _, _ = build_summaries_and_qa()
    lp_summaries, _, frontier = run_lp_and_frontier()
    constraint_rows = read_csv(OUT / "optimistic_proxy_lp_constraint_usage_annual_2030_2060.csv")
    write_csv(OUT / "optimistic_proxy_scenario_comparison_annual_2030_2060.csv", scenario_comparison(lp_summaries))
    write_csv(OUT / "optimistic_proxy_resource_constraints_annual_2030_2060.csv", resource_summary(constraint_rows))
    write_csv(OUT / "optimistic_proxy_figure_data_manifest_annual_2030_2060.csv", figure_data_manifest())
    update_interactive_map_summary(lp_summaries)
    promote_annual_lp_outputs()
    write_annual_audit(all_sample, net_sample, run_metrics, lp_summaries, frontier, constraint_rows)
    print("Annual optimistic proxy aggregate build complete.")


if __name__ == "__main__":
    main()
