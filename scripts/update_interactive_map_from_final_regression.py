"""Sync the interactive map with final multi-scenario regression outputs.

This script updates the public map data layer after the final dynamic model has
been rerun. It intentionally treats the LP output as authoritative for route
allocations, route links, stress tables, and 2030-2060 headline summaries.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(r"H:\chatgpt\co2_allocation_model_temporal_dynamic_clean_20260511")
REG = ROOT / "output" / "final_multiscenario_regression"
MAP = ROOT / "docs" / "interactive_map" / "data"
DATA = ROOT / "data"

POLICY = "policy_supported_effort"
OBJECTIVE = "climate_constrained_profit_max"
CLIMATE = "positive_net_avoided"
YEARS = list(range(2030, 2061))
TARGETS = [80.0, 100.0, 250.0, 500.0, 1000.0]

CATEGORY_LABELS = {
    "geological_storage": "Geological storage",
    "mineral_products": "Mineral products",
    "synthetic_fuels": "SAF / fuels",
    "saf_fuels": "SAF / fuels",
    "chemicals": "Chemicals",
    "eor": "EOR overlay",
}

ARCHETYPE_BY_CATEGORY = {
    "geological_storage": ("storage_first", "Storage backbone"),
    "mineral_products": ("mineralization_base", "Mineralization base"),
    "synthetic_fuels": ("coastal_saf_export_hub", "SAF / fuel hub"),
    "saf_fuels": ("coastal_saf_export_hub", "SAF / fuel hub"),
    "chemicals": ("policy_backed_chemical_hub", "Chemical utilization hub"),
}


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def finite(value: Any, default: float = 0.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def normalize_city_id(value: Any) -> str:
    text = str(value).strip()
    return text if len(text) == 6 else text.zfill(6)


def clean_nan(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: clean_nan(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean_nan(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    return obj


def filter_policy(df: pd.DataFrame, year: int | None = None) -> pd.DataFrame:
    mask = (
        df["scenario"].eq(POLICY)
        & df["objective"].eq(OBJECTIVE)
        & df["climate_constraint"].eq(CLIMATE)
        & df["durable_target_mtco2_per_year"].isna()
    )
    if year is not None:
        mask &= df["year"].eq(year)
    return df.loc[mask].copy()


def group_evidence(rows: pd.DataFrame) -> dict[str, float]:
    if rows.empty or "result_evidence_grade" not in rows.columns:
        return {}
    total = rows["allocated_mtco2_per_year"].sum()
    if total <= 0:
        return {}
    grouped = rows.groupby("result_evidence_grade")["allocated_mtco2_per_year"].sum()
    return {str(k): round(float(v / total), 4) for k, v in grouped.items()}


def pathway_sentence(category: str, margin: float, allocated: float, durable: float) -> str:
    label = CATEGORY_LABELS.get(category, category.replace("_", " "))
    if allocated <= 0:
        return "The final dynamic LP does not allocate this city in the selected year."
    durable_text = f"{durable:.1f} Mt durable CO2 yr-1" if durable > 0 else "short-cycle or non-durable carbon service"
    return (
        f"Final dynamic LP selects {label} at {allocated:.1f} Mt CO2 yr-1, "
        f"with {durable_text} and an average margin of {margin:.1f} USD tCO2-1."
    )


def load_coordinates(boundaries: dict[str, Any]) -> pd.DataFrame:
    rows = []
    for feat in boundaries.get("features", []):
        props = feat.get("properties", {})
        city_id = normalize_city_id(props.get("city_id") or props.get("adcode") or "")
        xs, ys = [], []
        geom = feat.get("geometry") or {}
        polys = geom.get("coordinates", [])
        if geom.get("type") == "Polygon":
            polys = [polys]
        for poly in polys:
            if poly and poly[0]:
                for x, y in poly[0]:
                    xs.append(float(x))
                    ys.append(float(y))
        if xs and ys:
            rows.append({"city_id": city_id, "longitude": sum(xs) / len(xs), "latitude": sum(ys) / len(ys)})
    return pd.DataFrame(rows)


def build_route_links(alloc2060: pd.DataFrame, boundaries: dict[str, Any]) -> list[dict[str, Any]]:
    sources = pd.read_csv(DATA / "real_inputs_top300_with_dac" / "spatial_sources_real.csv")
    dest_path = DATA / "spatial_destinations_optimistic_proxy_2060.csv"
    destinations = pd.read_csv(dest_path)
    centers = load_coordinates(boundaries)
    centers["city_id"] = centers["city_id"].astype(str)

    source_cols = ["source_id", "longitude", "latitude"]
    dest_cols = ["destination_id", "longitude", "latitude"]
    merged = (
        alloc2060.merge(sources[source_cols], on="source_id", how="left")
        .rename(columns={"longitude": "source_lon", "latitude": "source_lat"})
        .merge(destinations[dest_cols], on="destination_id", how="left")
        .rename(columns={"longitude": "destination_lon", "latitude": "destination_lat"})
    )
    merged["city_id"] = merged["city_id"].map(normalize_city_id)
    merged = merged.merge(centers, on="city_id", how="left", suffixes=("", "_center"))
    merged["source_lon"] = merged["source_lon"].fillna(merged["longitude"])
    merged["source_lat"] = merged["source_lat"].fillna(merged["latitude"])
    merged = merged.dropna(subset=["source_lon", "source_lat", "destination_lon", "destination_lat"])
    merged = merged.sort_values("allocated_mtco2_per_year", ascending=False)

    links = []
    for _, row in merged.iterrows():
        allocated = finite(row["allocated_mtco2_per_year"])
        profit = finite(row["profit_musd_per_year"])
        margin = profit / allocated if allocated > 0 else 0.0
        links.append(
            {
                "city_id": normalize_city_id(row["city_id"]),
                "city_name": row.get("city_name_en") or row.get("city_name") or "",
                "source_id": row["source_id"],
                "destination_id": row["destination_id"],
                "category": row["category"],
                "pathway": row["pathway"],
                "pathway_label": row["pathway_label"],
                "source_lon": round(finite(row["source_lon"]), 6),
                "source_lat": round(finite(row["source_lat"]), 6),
                "destination_lon": round(finite(row["destination_lon"]), 6),
                "destination_lat": round(finite(row["destination_lat"]), 6),
                "allocated_mtco2_per_year": round(allocated, 6),
                "durable_mtco2_per_year": round(allocated * finite(row["durable_flag"]), 6),
                "margin_usd_per_tco2": round(margin, 3),
                "distance_km": round(finite(row["distance_km"]), 3),
                "evidence_grade": row.get("result_evidence_grade", ""),
            }
        )
    return links


def update_city_metrics(metrics: dict[str, Any], alloc: pd.DataFrame, boundaries: dict[str, Any]) -> dict[str, Any]:
    alloc = alloc.copy()
    alloc["city_id"] = alloc["city_id"].map(normalize_city_id)
    centers = load_coordinates(boundaries).set_index("city_id").to_dict("index")

    # Reset final LP fields so stale allocations and stale optimistic timelines
    # cannot survive. Earlier map builds stored screening/upside results in the
    # same `timeline` field that the final map uses for LP-selected allocations.
    # The public map now keeps only final LP-selected timeline entries.
    for city in metrics.values():
        city.pop("screening_timeline_legacy", None)
        city.pop("screening_timeline_legacy_note", None)
        city["timeline"] = {}
        city["timeline_source"] = "final_multiscenario_regression_lp_selected_only"
        city["allocation_summary"] = {
            "allocated_mtco2_per_year": 0.0,
            "durable_mtco2_per_year": 0.0,
            "profit_busd_per_year": 0.0,
            "route_count": 0,
            "evidence_grade_mix": {},
            "final_model_source": "final_multiscenario_regression",
        }
        city["allocations"] = []

    for city_id, rows in alloc.groupby("city_id"):
        name = rows["city_name_en"].dropna().iloc[0] if rows["city_name_en"].notna().any() else str(city_id)
        if city_id not in metrics:
            center = centers.get(city_id, {})
            metrics[city_id] = {
                "city_id": city_id,
                "city_name": name,
                "city_name_en": name,
                "display_name": name,
                "display_name_en": name,
                "source_region": "",
                "longitude": center.get("longitude"),
                "latitude": center.get("latitude"),
                "timeline": {},
                "ceads_history": {"available": False},
                "multimodal": {"fusion_scores": {}, "component_scores": {}, "fusion_ranks": {}},
            }
        city = metrics[city_id]
        city["city_name_en"] = city.get("city_name_en") or name
        city["display_name_en"] = city.get("display_name_en") or city["city_name_en"]
        city.setdefault("timeline", {})

        rows2060 = rows[rows["year"].eq(2060)]
        if not rows2060.empty:
            allocated = rows2060["allocated_mtco2_per_year"].sum()
            durable = (rows2060["allocated_mtco2_per_year"] * rows2060["durable_flag"]).sum()
            profit_musd = rows2060["profit_musd_per_year"].sum()
            city["allocation_summary"] = {
                "allocated_mtco2_per_year": round(float(allocated), 6),
                "durable_mtco2_per_year": round(float(durable), 6),
                "profit_busd_per_year": round(float(profit_musd / 1000.0), 6),
                "route_count": int(len(rows2060)),
                "evidence_grade_mix": group_evidence(rows2060),
                "final_model_source": "final_multiscenario_regression",
            }
            city["allocations"] = []
            for _, row in rows2060.sort_values("allocated_mtco2_per_year", ascending=False).iterrows():
                flow = finite(row["allocated_mtco2_per_year"])
                profit = finite(row["profit_musd_per_year"])
                city["allocations"].append(
                    {
                        "category": row["category"],
                        "pathway": row["pathway"],
                        "pathway_label": row["pathway_label"],
                        "product": row.get("product", ""),
                        "outlet_type": row.get("outlet_type", ""),
                        "allocated_mtco2_per_year": round(flow, 6),
                        "durable_mtco2_per_year": round(flow * finite(row["durable_flag"]), 6),
                        "margin_usd_per_tco2": round(profit / flow, 3) if flow > 0 else 0.0,
                        "distance_km": round(finite(row.get("distance_km")), 3),
                        "evidence_grade": row.get("result_evidence_grade", ""),
                    }
                )

        for year, yr_rows in rows.groupby("year"):
            allocated = yr_rows["allocated_mtco2_per_year"].sum()
            if allocated <= 0:
                continue
            durable = (yr_rows["allocated_mtco2_per_year"] * yr_rows["durable_flag"]).sum()
            profit_musd = yr_rows["profit_musd_per_year"].sum()
            margin = profit_musd / allocated
            top = yr_rows.sort_values("allocated_mtco2_per_year", ascending=False).iloc[0]
            arch, arch_label = ARCHETYPE_BY_CATEGORY.get(top["category"], ("wait_or_aggregate", "Wait / aggregate to hub"))
            city["timeline"][str(int(year))] = {
                "archetype": arch,
                "archetype_label": arch_label,
                "archetype_confidence": round(min(0.99, 0.65 + allocated / 100.0), 3),
                "investment_logic": pathway_sentence(top["category"], margin, allocated, durable),
                "recommended_base": "final_dynamic_lp_selected",
                "best_pathway": top["pathway"],
                "best_pathway_label": top["pathway_label"],
                "best_product": top.get("product", "none"),
                "best_family": top["category"],
                "best_margin_usd_per_tco2": round(float(margin), 3),
                "best_npv_proxy_musd": round(float(profit_musd), 3),
                "allocated_mtco2_per_year": round(float(allocated), 6),
                "durable_mtco2_per_year": round(float(durable), 6),
                "profit_musd_per_year": round(float(profit_musd), 3),
                "evidence_grade_mix": group_evidence(yr_rows),
                "final_model_source": "final_multiscenario_regression",
            }
    return metrics


def update_supporting_tables(support: dict[str, Any], mix: pd.DataFrame) -> dict[str, Any]:
    stress_rows = []
    filt = mix[
        mix["year"].eq(2060)
        & mix["objective"].eq(OBJECTIVE)
        & mix["climate_constraint"].eq(CLIMATE)
        & mix["durable_target_mtco2_per_year"].isna()
    ].copy()
    for _, row in filt.iterrows():
        stress_rows.append(
            {
                "scenario": row["scenario"],
                "scenario_label": row.get("scenario_label", row["scenario"]),
                "category": row["category"],
                "category_label": CATEGORY_LABELS.get(row["category"], row["category"]),
                "profit_busd_per_year": round(finite(row.get("profit_busd_per_year")), 6),
                "allocated_mtco2_per_year": round(finite(row.get("allocated_mtco2_per_year")), 6),
                "durable_mtco2_per_year": round(finite(row.get("durable_mtco2_per_year")), 6),
                "net_avoided_mtco2e_per_year": round(finite(row.get("net_avoided_mtco2e_per_year")), 6),
            }
        )
    support["stress"] = stress_rows
    support["final_model_note"] = {
        "source": "output/final_multiscenario_regression",
        "policy_case": "policy_supported_effort / climate_constrained_profit_max / positive_net_avoided",
        "eor_rule": "EOR overlay is not counted as durable CO2.",
        "dac_rule": "DAC is displayed as fallback/removal context, not cheap feedstock.",
    }
    return support


def build_summary(core: pd.DataFrame, metrics: dict[str, Any], boundaries: dict[str, Any]) -> dict[str, Any]:
    policy = filter_policy(core)
    row2060 = policy[policy["year"].eq(2060)].iloc[0]
    summary_by_year = []
    for _, row in policy.sort_values("year").iterrows():
        summary_by_year.append(
            {
                "year": int(row["year"]),
                "managed_mtco2_per_year": round(finite(row["managed_mtco2_per_year"]), 6),
                "durable_mtco2_per_year": round(finite(row["durable_mtco2_per_year"]), 6),
                "net_avoided_mtco2e_per_year": round(finite(row["net_avoided_mtco2e_per_year"]), 6),
                "profit_busd_per_year": round(finite(row["profit_busd_per_year"]), 6),
            }
        )

    target_rows = core[
        core["scenario"].eq(POLICY)
        & core["objective"].eq("durable_target_min_cost")
        & core["climate_constraint"].eq(CLIMATE)
        & core["year"].eq(2060)
        & core["durable_target_mtco2_per_year"].notna()
    ]
    target_status = []
    for target in TARGETS:
        rows = target_rows[target_rows["durable_target_mtco2_per_year"].sub(target).abs() < 1e-6]
        if rows.empty:
            target_status.append({"target_mtco2_per_year": target, "status": "missing"})
            continue
        row = rows.iloc[0]
        target_status.append(
            {
                "target_mtco2_per_year": target,
                "feasible": bool(int(finite(row["success"]))),
                "achieved_mtco2_per_year": round(finite(row["durable_mtco2_per_year"]), 6),
                "status": row.get("status", ""),
                "binding_constraint_types": row.get("binding_constraint_types", ""),
            }
        )

    allocated_cities = [city for city in metrics.values() if finite(city.get("allocation_summary", {}).get("allocated_mtco2_per_year")) > 0]
    emissions_only = sum(
        1
        for feat in boundaries.get("features", [])
        if feat.get("properties", {}).get("data_status") == "emissions_only"
    )
    boundary_only = sum(
        1
        for feat in boundaries.get("features", [])
        if feat.get("properties", {}).get("data_status") == "boundary_only"
    )
    return {
        "model_version": "final_multiscenario_regression_2030_2060",
        "map_updated_utc": pd.Timestamp.now(tz="UTC").isoformat(),
        "data_source": "output/final_multiscenario_regression",
        "policy_case": "policy_supported_effort",
        "objective": OBJECTIVE,
        "climate_constraint": CLIMATE,
        "years": YEARS,
        "city_count": len(metrics),
        "prefecture_boundary_count": len(boundaries.get("features", [])),
        "allocated_cities_2060": len(allocated_cities),
        "positive_2030": sum(1 for city in metrics.values() if finite(city.get("timeline", {}).get("2030", {}).get("best_margin_usd_per_tco2")) > 0),
        "positive_2060": sum(1 for city in metrics.values() if finite(city.get("timeline", {}).get("2060", {}).get("best_margin_usd_per_tco2")) > 0),
        "managed_mtco2_2060": round(finite(row2060["managed_mtco2_per_year"]), 6),
        "durable_mtco2_2060": round(finite(row2060["durable_mtco2_per_year"]), 6),
        "profit_busd_2060": round(finite(row2060["profit_busd_per_year"]), 6),
        "net_avoided_mtco2e_2060": round(finite(row2060["net_avoided_mtco2e_per_year"]), 6),
        "emissions_only_city_count": emissions_only,
        "boundary_only_city_count": boundary_only,
        "annual_summary": summary_by_year,
        "durable_target_status_2060": target_status,
        "latest_conclusion": (
            "Final dynamic LP selects 9 city chains in 2060, managing 86.2 MtCO2 yr-1, "
            "delivering 54.6 MtCO2 yr-1 durable service and 49.7 BUSD yr-1 profit. "
            "Durable targets of 80-1000 MtCO2 yr-1 remain infeasible in the screened network, "
            "so the map is a deployment diagnostic rather than a national build mandate."
        ),
    }


def update_boundary_screening(boundaries: dict[str, Any], metrics: dict[str, Any]) -> dict[str, Any]:
    stale_boundary_keys = (
        "archetype",
        "best_pathway",
        "best_product",
        "best_margin_2030",
        "best_margin_2060",
        "allocated_2060",
    )
    for feat in boundaries.get("features", []):
        props = feat.setdefault("properties", {})
        city_id = normalize_city_id(props.get("city_id") or props.get("adcode") or "")
        city = metrics.get(city_id)
        alloc = finite(city.get("allocation_summary", {}).get("allocated_mtco2_per_year")) if city else 0.0
        for key in stale_boundary_keys:
            props.pop(key, None)
        if city and alloc > 0:
            y2030 = city.get("timeline", {}).get("2030", {})
            y2060 = city.get("timeline", {}).get("2060", {})
            props["screened"] = True
            props["data_status"] = "model_result"
            props["data_status_label"] = "Final dynamic model result is available for this city."
            props["archetype"] = y2060.get("archetype")
            props["best_pathway"] = y2060.get("best_pathway")
            props["best_product"] = y2060.get("best_product")
            props["best_margin_2030"] = y2030.get("best_margin_usd_per_tco2")
            props["best_margin_2060"] = y2060.get("best_margin_usd_per_tco2")
            props["allocated_2060"] = round(alloc, 6)
            props["allocated_mtco2_per_year_2060"] = round(alloc, 6)
            props["durable_mtco2_per_year_2060"] = round(finite(city.get("allocation_summary", {}).get("durable_mtco2_per_year")), 6)
        elif city:
            has_emissions = bool(city.get("ceads_history", {}).get("available")) or finite(props.get("ceads_latest_emissions")) > 0
            props["screened"] = False
            props["data_status"] = "screened_no_allocation" if city.get("chain_steps") else ("emissions_only" if has_emissions else "boundary_only")
            props["data_status_label"] = (
                "A screened city chain exists, but the final dynamic LP does not allocate this city under the selected policy case."
                if city.get("chain_steps")
                else (
                    "City emissions are retained, but the final dynamic LP does not allocate a complete route here."
                    if has_emissions
                    else "Boundary is retained, but no final LP route or matched city-emissions record is available."
                )
            )
            props["allocated_2060"] = 0.0
            props["allocated_mtco2_per_year_2060"] = 0.0
            props["durable_mtco2_per_year_2060"] = 0.0
        else:
            props["screened"] = bool(props.get("screened"))
    return boundaries


def main() -> None:
    core = pd.read_csv(REG / "scenario_core_metrics.csv")
    alloc = pd.read_csv(REG / "scenario_city_route_allocations.csv")
    mix = pd.read_csv(REG / "scenario_route_category_mix.csv")
    policy_alloc = filter_policy(alloc)
    alloc2060 = policy_alloc[policy_alloc["year"].eq(2060)].copy()

    boundaries = read_json(MAP / "city_boundaries.geojson", {"type": "FeatureCollection", "features": []})
    metrics = read_json(MAP / "city_metrics.json", {})
    support = read_json(MAP / "supporting_tables.json", {})

    metrics = update_city_metrics(metrics, policy_alloc, boundaries)
    boundaries = update_boundary_screening(boundaries, metrics)
    route_links = build_route_links(alloc2060, boundaries)
    support = update_supporting_tables(support, mix)
    summary = build_summary(core, metrics, boundaries)

    write_json(MAP / "city_metrics.json", clean_nan(metrics))
    write_json(MAP / "city_boundaries.geojson", clean_nan(boundaries))
    write_json(MAP / "route_links.json", clean_nan(route_links))
    write_json(MAP / "supporting_tables.json", clean_nan(support))
    write_json(MAP / "summary.json", clean_nan(summary))
    write_json(MAP / "annual_lp_summary_2030_2060.json", clean_nan(summary["annual_summary"]))
    write_json(MAP / "final_dynamic_map_summary.json", clean_nan(summary))

    allocated_sum = sum(finite(city.get("allocation_summary", {}).get("allocated_mtco2_per_year")) for city in metrics.values())
    # Final LP rows are stored to three decimals in the regression CSV, while
    # scenario summaries retain full precision. A 0.01 Mt tolerance is tighter
    # than figure precision but avoids false failures from CSV rounding.
    if abs(allocated_sum - finite(summary["managed_mtco2_2060"])) > 1e-2:
        raise SystemExit(
            f"Map allocation mismatch: city sum={allocated_sum:.6f}, summary={summary['managed_mtco2_2060']:.6f}"
        )
    print(f"updated_map_cities={len(metrics)}")
    print(f"allocated_cities_2060={summary['allocated_cities_2060']}")
    print(f"managed_2060={summary['managed_mtco2_2060']}")
    print(f"route_links={len(route_links)}")


if __name__ == "__main__":
    main()
