"""Download and normalize real-data supplements for the CO2 allocation model.

The normalized outputs are intentionally kept separate from the core model
inputs. They provide auditable real series for market stress, fuel benchmarks,
energy prices, commodity shocks, and carbon price sensitivity.
"""

from __future__ import annotations

import hashlib
import re
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw" / "real_data_supplements"
PROCESSED_DIR = ROOT / "data" / "processed" / "real_data_supplements"
DOC_PATH = ROOT / "docs" / "release_20260530" / "model_generated_docs" / "real_data_supplement_gap_audit_20260512.md"


@dataclass(frozen=True)
class DownloadSpec:
    dataset: str
    file_name: str
    source_name: str
    source_url: str
    evidence_grade: str
    model_use: str


DOWNLOADS = [
    DownloadSpec(
        dataset="eia_wti_daily",
        file_name="eia_wti_daily.xls",
        source_name="U.S. EIA petroleum historical data",
        source_url="https://www.eia.gov/dnav/pet/hist_xls/RWTCd.xls",
        evidence_grade="A",
        model_use="EOR oil-price sensitivity and correlated energy shock calibration.",
    ),
    DownloadSpec(
        dataset="eia_jetfuel_weekly",
        file_name="eia_jetfuel_weekly.xls",
        source_name="U.S. EIA petroleum historical data",
        source_url="https://www.eia.gov/dnav/pet/hist_xls/EER_EPJK_PF4_RGC_DPGw.xls",
        evidence_grade="A",
        model_use="SAF fossil-jet parity benchmark and aviation fuel stress calibration.",
    ),
    DownloadSpec(
        dataset="eia_henry_hub_daily",
        file_name="eia_henry_hub_daily.xls",
        source_name="U.S. EIA natural gas historical data",
        source_url="https://www.eia.gov/dnav/ng/hist_xls/RNGWHHDd.xls",
        evidence_grade="A",
        model_use="Hydrogen, heat, power and fossil counterfactual energy-shock calibration.",
    ),
    DownloadSpec(
        dataset="worldbank_cmo_monthly",
        file_name="worldbank_cmo_monthly.xlsx",
        source_name="World Bank Commodity Price Data, monthly Pink Sheet",
        source_url="https://thedocs.worldbank.org/en/doc/18675f1d1639c7a34d463f59263ba0a2-0050012025/related/CMO-Historical-Data-Monthly.xlsx",
        evidence_grade="A",
        model_use="Commodity price levels, volatility, and correlated stress blocks.",
    ),
    DownloadSpec(
        dataset="worldbank_carbon_pricing_dashboard",
        file_name="worldbank_carbon_pricing_dashboard_data_08_2025.xlsx",
        source_name="World Bank Carbon Pricing Dashboard",
        source_url="https://carbonpricingdashboard.worldbank.org/sites/default/files/carbon-pricing-dashboard-data/data_08_2025.xlsx",
        evidence_grade="A",
        model_use="Carbon-price distribution, policy revenue stress, stackability checks.",
    ),
]


EIA_SERIES = [
    {
        "dataset": "eia_wti_daily",
        "series_id": "RWTC",
        "commodity": "wti_crude_oil",
        "frequency": "daily",
        "unit": "USD/bbl",
        "converted_unit": "USD/bbl",
        "converter": lambda value: value,
        "notes": "Nominal daily WTI Cushing spot price.",
    },
    {
        "dataset": "eia_jetfuel_weekly",
        "series_id": "EER_EPJK_PF4_RGC_DPG",
        "commodity": "us_gulf_coast_jet_fuel",
        "frequency": "weekly",
        "unit": "USD/gal",
        "converted_unit": "USD/kg",
        "converter": lambda value: value / (3.785411784 * 0.804),
        "notes": "Nominal U.S. Gulf Coast kerosene-type jet fuel spot price; converted using 0.804 kg/L.",
    },
    {
        "dataset": "eia_henry_hub_daily",
        "series_id": "RNGWHHD",
        "commodity": "henry_hub_natural_gas",
        "frequency": "daily",
        "unit": "USD/MMBtu",
        "converted_unit": "USD/GJ",
        "converter": lambda value: value / 1.05505585,
        "notes": "Nominal daily Henry Hub spot price.",
    },
]


CMO_KEEP_PATTERNS = [
    r"crude oil",
    r"brent",
    r"dubai",
    r"wti",
    r"coal",
    r"natural gas",
    r"lng",
    r"phosphate",
    r"dap",
    r"tsp",
    r"urea",
    r"potassium chloride",
    r"aluminum",
    r"iron ore",
    r"copper",
    r"lead",
    r"tin",
    r"nickel",
    r"zinc",
    r"gold",
    r"silver",
    r"platinum",
]


def download_file(spec: DownloadSpec) -> str:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / spec.file_name
    if path.exists() and path.stat().st_size > 0:
        return "cached"
    request = urllib.request.Request(
        spec.source_url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
            )
        },
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        path.write_bytes(response.read())
    return "downloaded"


def sha256_short(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()[:16]


def parse_eia_series(specs_by_dataset: dict[str, DownloadSpec]) -> pd.DataFrame:
    rows: list[pd.DataFrame] = []
    for series in EIA_SERIES:
        spec = specs_by_dataset[series["dataset"]]
        path = RAW_DIR / spec.file_name
        raw = pd.read_excel(path, sheet_name="Data 1", header=None)
        data = raw.iloc[3:, [0, 1]].copy()
        data.columns = ["date", "value"]
        data["date"] = pd.to_datetime(data["date"], errors="coerce")
        data["value"] = pd.to_numeric(data["value"], errors="coerce")
        data = data.dropna(subset=["date", "value"])
        converter: Callable[[pd.Series], pd.Series] = series["converter"]
        data["converted_value"] = converter(data["value"])
        data["series_id"] = series["series_id"]
        data["commodity"] = series["commodity"]
        data["frequency"] = series["frequency"]
        data["unit"] = series["unit"]
        data["converted_unit"] = series["converted_unit"]
        data["source_name"] = spec.source_name
        data["source_url"] = spec.source_url
        data["evidence_grade"] = spec.evidence_grade
        data["notes"] = series["notes"]
        rows.append(
            data[
                [
                    "series_id",
                    "commodity",
                    "date",
                    "frequency",
                    "value",
                    "unit",
                    "converted_value",
                    "converted_unit",
                    "source_name",
                    "source_url",
                    "evidence_grade",
                    "notes",
                ]
            ]
        )
    return pd.concat(rows, ignore_index=True)


def parse_cmo_monthly(spec: DownloadSpec) -> pd.DataFrame:
    path = RAW_DIR / spec.file_name
    raw = pd.read_excel(path, sheet_name="Monthly Prices", header=None)
    commodity_row = raw.iloc[4].astype(str).str.strip()
    unit_row = raw.iloc[5].astype(str).str.strip()
    data = raw.iloc[6:].copy()
    period_col = raw.columns[0]

    keep_regex = re.compile("|".join(CMO_KEEP_PATTERNS), flags=re.IGNORECASE)
    long_frames: list[pd.DataFrame] = []
    for col in raw.columns[1:]:
        commodity = commodity_row.loc[col]
        if not commodity or commodity.lower() in {"nan", "na"}:
            continue
        if not keep_regex.search(commodity):
            continue
        frame = data[[period_col, col]].copy()
        frame.columns = ["period", "value"]
        frame["commodity"] = commodity
        frame["unit"] = unit_row.loc[col]
        long_frames.append(frame)

    if not long_frames:
        return pd.DataFrame()

    long = pd.concat(long_frames, ignore_index=True)
    long["period"] = long["period"].astype(str).str.strip()
    period_parts = long["period"].str.extract(r"(?P<year>\d{4})M(?P<month>\d{1,2})")
    long["date"] = pd.to_datetime(
        {
            "year": pd.to_numeric(period_parts["year"], errors="coerce"),
            "month": pd.to_numeric(period_parts["month"], errors="coerce"),
            "day": 1,
        },
        errors="coerce",
    )
    long["value"] = pd.to_numeric(long["value"], errors="coerce")
    long = long.dropna(subset=["date", "value"])
    long["source_name"] = spec.source_name
    long["source_url"] = spec.source_url
    long["evidence_grade"] = spec.evidence_grade
    long["notes"] = "Nominal monthly commodity price series from the World Bank Pink Sheet."
    return long[
        [
            "date",
            "period",
            "commodity",
            "value",
            "unit",
            "source_name",
            "source_url",
            "evidence_grade",
            "notes",
        ]
    ]


def parse_carbon_prices(spec: DownloadSpec) -> pd.DataFrame:
    path = RAW_DIR / spec.file_name
    raw = pd.read_excel(path, sheet_name="Compliance_Price", header=1)
    year_cols = [
        col
        for col in raw.columns
        if re.fullmatch(r"\d{4}", str(col).replace(".0", "").strip())
    ]
    id_cols = [
        "Unique ID",
        "Name of the initiative",
        "Instrument Type",
        "Region",
        "Income group",
        "Metric",
    ]
    available_id_cols = [col for col in id_cols if col in raw.columns]
    long = raw.melt(
        id_vars=available_id_cols,
        value_vars=year_cols,
        var_name="year",
        value_name="price_usd_per_tco2e",
    )
    long["year"] = pd.to_numeric(long["year"].astype(str).str.replace(".0", "", regex=False), errors="coerce")
    long["price_usd_per_tco2e"] = pd.to_numeric(long["price_usd_per_tco2e"], errors="coerce")
    long = long.dropna(subset=["year", "price_usd_per_tco2e"])
    long["year"] = long["year"].astype(int)
    long = long.rename(
        columns={
            "Unique ID": "unique_id",
            "Name of the initiative": "initiative",
            "Instrument Type": "instrument_type",
            "Region": "region",
            "Income group": "income_group",
            "Metric": "metric",
        }
    )
    for col in ["unique_id", "initiative", "instrument_type", "region", "income_group", "metric"]:
        if col not in long.columns:
            long[col] = ""
    long["source_name"] = spec.source_name
    long["source_url"] = spec.source_url
    long["evidence_grade"] = spec.evidence_grade
    long["notes"] = "Nominal carbon price levels reported by the World Bank Carbon Pricing Dashboard."
    return long[
        [
            "unique_id",
            "initiative",
            "instrument_type",
            "region",
            "income_group",
            "metric",
            "year",
            "price_usd_per_tco2e",
            "source_name",
            "source_url",
            "evidence_grade",
            "notes",
        ]
    ]


def q05(series: pd.Series) -> float:
    return float(series.quantile(0.05))


def q95(series: pd.Series) -> float:
    return float(series.quantile(0.95))


def build_annual_market_features(
    eia: pd.DataFrame,
    cmo: pd.DataFrame,
    carbon_prices: pd.DataFrame,
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []

    eia_work = eia.copy()
    eia_work["year"] = pd.to_datetime(eia_work["date"]).dt.year
    eia_annual = (
        eia_work.groupby(["year", "commodity", "converted_unit"], dropna=False)["converted_value"]
        .agg(["count", "mean", "std", "min", "max", q05, q95])
        .reset_index()
        .rename(columns={"converted_unit": "unit", "q05": "p05", "q95": "p95"})
    )
    eia_annual["source_group"] = "EIA"
    frames.append(eia_annual)

    cmo_work = cmo.copy()
    cmo_work["year"] = pd.to_datetime(cmo_work["date"]).dt.year
    cmo_annual = (
        cmo_work.groupby(["year", "commodity", "unit"], dropna=False)["value"]
        .agg(["count", "mean", "std", "min", "max", q05, q95])
        .reset_index()
        .rename(columns={"q05": "p05", "q95": "p95"})
    )
    cmo_annual["source_group"] = "World Bank CMO"
    frames.append(cmo_annual)

    carbon_annual = (
        carbon_prices.groupby(["year"], dropna=False)["price_usd_per_tco2e"]
        .agg(["count", "mean", "std", "min", "max", q05, q95])
        .reset_index()
        .rename(columns={"q05": "p05", "q95": "p95"})
    )
    carbon_annual["commodity"] = "carbon_price_compliance_global"
    carbon_annual["unit"] = "USD/tCO2e"
    carbon_annual["source_group"] = "World Bank Carbon Pricing Dashboard"
    frames.append(carbon_annual)

    annual = pd.concat(frames, ignore_index=True)
    annual["std"] = annual["std"].fillna(0.0)
    return annual[
        [
            "year",
            "source_group",
            "commodity",
            "unit",
            "count",
            "mean",
            "std",
            "min",
            "p05",
            "p95",
            "max",
        ]
    ]


def build_gap_audit(markets: pd.DataFrame, cmo: pd.DataFrame, carbon: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "domain": "EOR oil-price exposure",
                "previous_gap": "Oil price sensitivity could be scenario-only or integer proxy.",
                "added_data": "WTI daily spot-price history.",
                "rows_added": int((markets["commodity"] == "wti_crude_oil").sum()),
                "remaining_gap": "China domestic crude-price pass-through and field-level EOR oil-cut decline remain unresolved.",
                "recommended_model_use": "Use empirical WTI distribution for EOR price stress, but keep EOR climate accounting separate.",
            },
            {
                "domain": "SAF fossil benchmark",
                "previous_gap": "SAF route lacked an observed fossil jet parity anchor.",
                "added_data": "U.S. Gulf Coast jet fuel weekly spot-price history.",
                "rows_added": int((markets["commodity"] == "us_gulf_coast_jet_fuel").sum()),
                "remaining_gap": "China SAF premium contracts, airline blending mandates and HEFA/FT route-specific premiums are still not directly observed.",
                "recommended_model_use": "Use as fossil baseline and stress variable, not as SAF selling price.",
            },
            {
                "domain": "Energy/H2 shock calibration",
                "previous_gap": "Energy price and H2 cost shocks were under-calibrated.",
                "added_data": "Henry Hub daily gas prices plus World Bank coal, gas and LNG monthly prices.",
                "rows_added": int((markets["commodity"] == "henry_hub_natural_gas").sum())
                + int(cmo["commodity"].str.contains("coal|natural gas|lng", case=False, na=False).sum()),
                "remaining_gap": "Hourly low-carbon electricity and regional green-H2 buildout constraints still need China-specific data.",
                "recommended_model_use": "Use for correlated energy shock blocks and counterfactual fuel-price sensitivity.",
            },
            {
                "domain": "Commodity and mineralization input shocks",
                "previous_gap": "Fertilizer, metals and mineral price risks were mostly proxy assumptions.",
                "added_data": "World Bank monthly fertilizer, metal and selected mineral commodity prices.",
                "rows_added": int(
                    cmo["commodity"].str.contains(
                        "phosphate|dap|tsp|urea|potassium|aluminum|iron ore|copper|nickel|zinc",
                        case=False,
                        na=False,
                    ).sum()
                ),
                "remaining_gap": "Mine/tailings alkalinity, logistics, grinding energy and verified CO2 uptake kinetics remain route-specific gaps.",
                "recommended_model_use": "Use for market-stress and input-cost sensitivity only.",
            },
            {
                "domain": "Policy/carbon price",
                "previous_gap": "Policy revenue could be treated as fixed or over-stackable.",
                "added_data": "World Bank compliance carbon-pricing panel, 1990-2025.",
                "rows_added": int(len(carbon)),
                "remaining_gap": "China CCER/ETS route eligibility and credit stackability must still be encoded separately.",
                "recommended_model_use": "Use as empirical policy-price distribution and stress scenarios; do not assume all routes qualify.",
            },
            {
                "domain": "Still missing high-impact data",
                "previous_gap": "Some core variables are still not solved by public commodity datasets.",
                "added_data": "None in this pass.",
                "rows_added": 0,
                "remaining_gap": "China domestic methanol/ethylene/formate prices, China ETS transaction-level data, hourly marginal electricity, regional H2 project buildout, reservoir simulation labels, verified plant CAPEX/OPEX and SAF premium contracts.",
                "recommended_model_use": "Keep these as explicit C/D-grade assumptions until separately collected or simulated.",
            },
        ]
    )


def write_gap_audit_md(gap_audit: pd.DataFrame, manifest: pd.DataFrame, annual: pd.DataFrame) -> None:
    DOC_PATH.parent.mkdir(parents=True, exist_ok=True)
    latest_by_source = (
        annual.groupby("source_group")["year"].max().reset_index().sort_values("source_group")
    )
    lines = [
        "# Real-data supplement gap audit",
        "",
        f"Generated: {datetime.now(timezone.utc).replace(microsecond=0).isoformat()}",
        "",
        "## What was added",
        "",
    ]
    for row in manifest.itertuples(index=False):
        lines.append(
            f"- {row.dataset}: {row.rows} normalized rows; evidence {row.evidence_grade}; use: {row.model_use}"
        )
    lines.extend(["", "## Latest coverage by source", ""])
    for row in latest_by_source.itertuples(index=False):
        lines.append(f"- {row.source_group}: through {int(row.year)}")
    lines.extend(["", "## Model-facing audit", ""])
    for row in gap_audit.itertuples(index=False):
        lines.append(f"### {row.domain}")
        lines.append(f"- Added: {row.added_data} ({row.rows_added} rows)")
        lines.append(f"- Remaining gap: {row.remaining_gap}")
        lines.append(f"- Recommended use: {row.recommended_model_use}")
        lines.append("")
    lines.extend(
        [
            "## Reviewer warning",
            "",
            "These datasets improve external anchoring for price, policy and stress calibration. "
            "They do not by themselves solve China-specific product prices, route-specific plant costs, "
            "hourly electricity constraints, green-H2 availability, reservoir physics, or route eligibility. "
            "Those variables should stay visible as assumptions or be replaced by separate primary data/simulation.",
            "",
        ]
    )
    DOC_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    specs_by_dataset = {spec.dataset: spec for spec in DOWNLOADS}
    download_status = {spec.dataset: download_file(spec) for spec in DOWNLOADS}

    eia = parse_eia_series(specs_by_dataset)
    cmo = parse_cmo_monthly(specs_by_dataset["worldbank_cmo_monthly"])
    carbon = parse_carbon_prices(specs_by_dataset["worldbank_carbon_pricing_dashboard"])
    annual = build_annual_market_features(eia, cmo, carbon)
    gap_audit = build_gap_audit(eia, cmo, carbon)

    out_eia = PROCESSED_DIR / "eia_energy_price_series.csv"
    out_cmo = PROCESSED_DIR / "worldbank_commodity_prices_monthly_long.csv"
    out_carbon = PROCESSED_DIR / "worldbank_carbon_pricing_prices_long.csv"
    out_annual = PROCESSED_DIR / "annual_real_market_stress_features.csv"
    out_gap = PROCESSED_DIR / "model_data_gap_audit_20260512.csv"
    out_manifest = PROCESSED_DIR / "real_data_supplements_manifest.csv"

    eia.to_csv(out_eia, index=False)
    cmo.to_csv(out_cmo, index=False)
    carbon.to_csv(out_carbon, index=False)
    annual.to_csv(out_annual, index=False)
    gap_audit.to_csv(out_gap, index=False)

    manifest_rows = []
    processed_by_dataset = {
        "eia_wti_daily": str(out_eia.relative_to(ROOT)),
        "eia_jetfuel_weekly": str(out_eia.relative_to(ROOT)),
        "eia_henry_hub_daily": str(out_eia.relative_to(ROOT)),
        "worldbank_cmo_monthly": str(out_cmo.relative_to(ROOT)),
        "worldbank_carbon_pricing_dashboard": str(out_carbon.relative_to(ROOT)),
    }
    rows_by_dataset = {
        "eia_wti_daily": int((eia["commodity"] == "wti_crude_oil").sum()),
        "eia_jetfuel_weekly": int((eia["commodity"] == "us_gulf_coast_jet_fuel").sum()),
        "eia_henry_hub_daily": int((eia["commodity"] == "henry_hub_natural_gas").sum()),
        "worldbank_cmo_monthly": int(len(cmo)),
        "worldbank_carbon_pricing_dashboard": int(len(carbon)),
    }
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    for spec in DOWNLOADS:
        raw_path = RAW_DIR / spec.file_name
        manifest_rows.append(
            {
                "dataset": spec.dataset,
                "download_status": download_status[spec.dataset],
                "raw_path": str(raw_path.relative_to(ROOT)),
                "raw_sha256_16": sha256_short(raw_path),
                "processed_path": processed_by_dataset[spec.dataset],
                "source_name": spec.source_name,
                "source_url": spec.source_url,
                "rows": rows_by_dataset[spec.dataset],
                "date_downloaded_or_checked": now,
                "evidence_grade": spec.evidence_grade,
                "model_use": spec.model_use,
            }
        )
    manifest = pd.DataFrame(manifest_rows)
    manifest.to_csv(out_manifest, index=False)
    write_gap_audit_md(gap_audit, manifest, annual)

    print("Real-data supplements completed.")
    print(f"Processed directory: {PROCESSED_DIR}")
    print(f"Manifest: {out_manifest}")
    print(f"Gap audit: {DOC_PATH}")
    print(f"EIA rows: {len(eia):,}")
    print(f"World Bank commodity rows: {len(cmo):,}")
    print(f"World Bank carbon price rows: {len(carbon):,}")
    print(f"Annual feature rows: {len(annual):,}")


if __name__ == "__main__":
    main()
