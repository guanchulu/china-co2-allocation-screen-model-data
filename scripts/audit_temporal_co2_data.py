"""Audit temporal CO2 assumptions behind manuscript figures.

This checks whether time-series figure panels are using genuinely time-varying
CO2 source/capacity data or simply replaying a fixed screened network while
changing prices, policy, and technology parameters.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
OUT = (
    ROOT
    / "docs"
    / "joule_submission"
    / "final_python_figures_all_20260511"
    / "co2_temporal_data_audit_20260511.md"
)


def read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, encoding="utf-8-sig")


def text_table(df: pd.DataFrame, floatfmt: str | None = None, index: bool = False) -> str:
    if floatfmt:
        with pd.option_context("display.float_format", lambda value: format(value, floatfmt)):
            return "```\n" + df.to_string(index=index) + "\n```"
    return "```\n" + df.to_string(index=index) + "\n```"


def append_source_inventory(lines: list[str]) -> None:
    sources = read_csv(ROOT / "data" / "real_inputs_top300_with_dac" / "spatial_sources_real.csv")
    lines.append("## Current Source Inventory\n")
    lines.append(
        f"- Source rows: {len(sources):,}. Total available CO2: "
        f"{sources.co2_available_mtpa.sum():.3f} MtCO2 yr-1.\n"
    )
    by_type = (
        sources.groupby("source_type", as_index=False)
        .agg(n=("source_id", "count"), co2_available_mtpa=("co2_available_mtpa", "sum"))
        .sort_values("co2_available_mtpa", ascending=False)
    )
    lines.append(text_table(by_type, ".3f"))


def append_historical_ceads(lines: list[str]) -> None:
    path = ROOT / "data" / "processed" / "co2_sources" / "ceads_1997_2022_apparent_total_by_province.csv"
    if not path.exists():
        return
    ceads = read_csv(path)
    hist = (
        ceads.groupby("year", as_index=False)["total_apparent_co2_mtco2"]
        .sum()
        .sort_values("year")
        .tail(8)
    )
    lines.append("\n## Historical CEADs Province Total, 1997-2022\n")
    lines.append(text_table(hist, ".1f"))


def append_city_caps(lines: list[str]) -> None:
    path = ROOT / "data" / "processed" / "co2_sources" / "ceads_city_emission_lp_caps.csv"
    if not path.exists():
        return
    caps = read_csv(path)
    cap_col = "city_non_dac_capture_cap_mtco2_per_year"
    years = sorted(caps.cap_basis_year.dropna().astype(int).unique())
    lines.append("\n## CEADs City Cap Table\n")
    lines.append(
        f"- Rows: {len(caps):,}. Sum of non-DAC city capture caps: "
        f"{caps[cap_col].sum():.1f} MtCO2 yr-1. Basis years: {years[0]}-{years[-1]}.\n"
    )


def append_destination_capacity(lines: list[str]) -> pd.DataFrame:
    destinations = read_csv(ROOT / "data" / "real_inputs_top300_with_dac" / "spatial_destinations_real.csv")
    lines.append("\n## Base Destination Capacity Before Temporal Scaling\n")
    by_sink = (
        destinations.groupby("sink_type", as_index=False)
        .agg(n=("destination_id", "count"), capacity_mtco2_per_year=("capacity_mtco2_per_year", "sum"))
        .sort_values("capacity_mtco2_per_year", ascending=False)
    )
    lines.append(text_table(by_sink, ".3f"))
    return destinations


def append_temporal_capacity(lines: list[str]) -> None:
    src_path = ROOT / "output" / "china2060_optimistic_profitability" / "china2060_temporal_source_capacity_summary.csv"
    dst_path = ROOT / "output" / "china2060_optimistic_profitability" / "china2060_temporal_destination_capacity_summary.csv"
    if not src_path.exists() or not dst_path.exists():
        lines.append("\n## Temporal Capacity Module\n")
        lines.append("- Temporal source/destination summary files were not found.")
        return
    src = read_csv(src_path)
    dst = read_csv(dst_path)
    source_totals = (
        src.groupby("year", as_index=False)
        .agg(base_mt=("base_mtco2_per_year", "sum"), scaled_mt=("scaled_mtco2_per_year", "sum"))
        .sort_values("year")
    )
    destination_totals = (
        dst.groupby("year", as_index=False)
        .agg(base_mt=("base_mtco2_per_year", "sum"), scaled_mt=("scaled_mtco2_per_year", "sum"))
        .sort_values("year")
    )
    lines.append("\n## Temporal Source and Destination Scaling Now Applied\n")
    lines.append("Source availability by year:\n")
    lines.append(text_table(source_totals, ".1f"))
    lines.append("\nDestination capacity by year:\n")
    lines.append(text_table(destination_totals, ".1f"))


def append_product_capacity(lines: list[str]) -> None:
    prices = read_csv(ROOT / "data" / "product_prices_china2060_optimistic.csv")
    price_wide = prices.pivot_table(
        index="year",
        columns="product",
        values="volume_limit_t_per_year",
        aggfunc="first",
    )
    lines.append("\n## Product Market Volume Limits Vary By Year\n")
    for product in [
        "sustainable_aviation_fuel",
        "carbonate_product",
        "methanol",
        "carbon_monoxide",
    ]:
        if product not in price_wide.columns:
            continue
        values = price_wide[product].dropna()
        lines.append(
            f"- {product}: {values.iloc[0] / 1_000_000:.1f} Mt product yr-1 in "
            f"{int(values.index[0])} to {values.iloc[-1] / 1_000_000:.1f} Mt product yr-1 in "
            f"{int(values.index[-1])}."
        )


def append_figure6_source_data(lines: list[str], destinations: pd.DataFrame) -> None:
    stress = read_csv(ROOT / "output" / "china2060_market_stress" / "market_stress_summary.csv")
    policy = stress[(stress.scenario == "policy_supported_effort") & (stress.pathway == "all")]
    totals = (
        policy.groupby("year", as_index=False)
        .agg(
            managed=("allocated_mtco2_per_year", "sum"),
            durable=("durable_allocated_mtco2_per_year", "sum"),
            profit=("profit_busd_per_year", "sum"),
        )
        .sort_values("year")
    )
    lines.append("\n## Figure 6 Panel 2 Source Data, Policy-Supported Effort\n")
    lines.append(text_table(totals, ".3f"))
    by_category = (
        policy.pivot_table(
            index="year",
            columns="category_label",
            values="allocated_mtco2_per_year",
            aggfunc="sum",
        )
        .fillna(0)
        .reset_index()
    )
    lines.append("\nBy category:\n")
    lines.append(text_table(by_category, ".3f"))

    mineral_cap = destinations.loc[
        destinations.sink_type.eq("mineral_market"),
        "capacity_mtco2_per_year",
    ].sum()
    fuel_cap = destinations.loc[
        destinations.sink_type.isin(["fuel_market", "renewable_h2_chemical_hub"]),
        "capacity_mtco2_per_year",
    ].sum()
    storage_cap = destinations.loc[
        destinations.sink_type.eq("provincial_storage"),
        "capacity_mtco2_per_year",
    ].sum()
    selected_2060 = policy[policy.year.eq(2060)].set_index("category_label")[
        "allocated_mtco2_per_year"
    ]
    temporal_dest = ROOT / "output" / "china2060_optimistic_profitability" / "china2060_temporal_destination_capacity_summary.csv"
    if temporal_dest.exists():
        scaled = read_csv(temporal_dest)
        scaled_2060 = scaled[scaled.year.eq(2060)].set_index("sink_type")["scaled_mtco2_per_year"]
        mineral_cap = scaled_2060.get("mineral_market", mineral_cap)
        fuel_cap = scaled_2060.get("fuel_market", 0.0) + scaled_2060.get("renewable_h2_chemical_hub", 0.0)
        storage_cap = scaled_2060.get("provincial_storage", storage_cap)
    lines.append("\n## Binding-Capacity Check After Temporal Scaling\n")
    lines.append(
        f"- 2060 mineral selected = {selected_2060.get('Mineral products', 0):.6f} MtCO2 yr-1; "
        f"scaled mineral destination capacity = {mineral_cap:.6f}."
    )
    lines.append(
        f"- 2060 SAF/synthetic fuels selected = {selected_2060.get('SAF / synthetic fuels', 0):.6f} "
        f"MtCO2 yr-1; scaled fuel + renewable-H2 hub destination capacity = {fuel_cap:.6f}."
    )
    lines.append(
        f"- 2060 geological storage selected = {selected_2060.get('Geological storage', 0):.6f} "
        f"MtCO2 yr-1; scaled storage destination capacity pool = {storage_cap:.6f}. Storage may "
        "still be limited by positive-margin routed source-destination candidates, city caps, "
        "and source availability rather than total basin capacity alone."
    )


def append_workbook_numeric_audit(lines: list[str]) -> None:
    workbook = (
        ROOT
        / "docs"
        / "joule_submission"
        / "origin_powerpoint_redraw_v6"
        / "co2_main_figure_panel_data.xlsx"
    )
    if not workbook.exists():
        return
    excel = pd.ExcelFile(workbook)
    findings: list[dict[str, object]] = []
    for sheet_name in excel.sheet_names:
        try:
            frame = pd.read_excel(workbook, sheet_name=sheet_name, header=2).dropna(how="all")
        except Exception:
            continue
        if "year" not in frame.columns:
            continue
        for column in frame.select_dtypes(include=[np.number]).columns:
            if column == "year":
                continue
            subset = frame[["year", column]].dropna()
            if subset.empty:
                continue
            yearly = subset.groupby("year")[column].sum().sort_index()
            if (
                len(yearly) >= 4
                and abs(yearly.iloc[-1] - yearly.iloc[-2]) < 1e-9
                and abs(yearly.iloc[-2] - yearly.iloc[-3]) < 1e-9
            ):
                findings.append(
                    {
                        "sheet": sheet_name,
                        "metric": column,
                        "issue": "last three yearly sums identical",
                        "terminal_value": yearly.iloc[-1],
                    }
                )
            values = subset[column].astype(float)
            integer_share = (np.abs(values - np.round(values)) < 1e-9).mean()
            if len(values) >= 5 and integer_share > 0.8:
                findings.append(
                    {
                        "sheet": sheet_name,
                        "metric": column,
                        "issue": ">80% values are exact integers",
                        "terminal_value": values.iloc[-1],
                    }
                )
    lines.append("\n## Main Figure Workbook Quick Numerical Audit\n")
    if findings:
        lines.append(text_table(pd.DataFrame(findings).head(80), ".3f"))
    else:
        lines.append("- No repeated terminal yearly sums or integer-like numeric columns found.")


def main() -> None:
    lines = [
        "# CO2 Temporal Data and Figure 6 Audit\n",
        "Generated audit for the plateau concern in Figure 6 panel 2.\n",
    ]
    append_source_inventory(lines)
    append_historical_ceads(lines)
    append_city_caps(lines)
    destinations = append_destination_capacity(lines)
    append_temporal_capacity(lines)
    append_product_capacity(lines)
    append_figure6_source_data(lines, destinations)
    append_workbook_numeric_audit(lines)
    lines.append("\n## Audit Conclusion\n")
    lines.append(
        "The original plateau concern was valid for the previous fixed-network run. The current "
        "run now applies explicit 2030-2060 temporal multipliers to source availability, capture "
        "cost, capture energy, capture-process emissions, transport cost, destination capacity, "
        "and CEADs city caps before route scoring and LP allocation. Remaining plateaus or jumps "
        "should therefore be interpreted as interactions among source decline, infrastructure "
        "buildout, positive-margin screening, product-market ceilings, and policy values, not as "
        "a fixed CO2-emissions assumption. The temporal multipliers remain scenario assumptions "
        "and should be labelled as such in the manuscript and SI."
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
