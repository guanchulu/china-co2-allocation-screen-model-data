"""Build data files for the interactive CO2 city map.

The web app deliberately consumes compact JSON/GeoJSON instead of the raw model
CSV files. This keeps the UI fast and makes the app reproducible from the
analysis outputs.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any

try:
    from pypinyin import lazy_pinyin
except ImportError:  # pragma: no cover - optional UI-name helper
    lazy_pinyin = None


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "interactive_map" / "data"
CITY = ROOT / "output" / "china2060_city_archetypes"
FRONTIER = ROOT / "output" / "china2060_frontier_upgrade"
OPT = ROOT / "output" / "china2060_deployment_optimization"
STRESS = ROOT / "output" / "china2060_market_stress"
MM = ROOT / "output" / "multimodal_evidence_layer"
DATA = ROOT / "data"
CEADS_CITY_SUMMARY = DATA / "processed" / "co2_sources" / "ceads_city_emissions_prefecture_summary.csv"
CEADS_CITY_LONG = DATA / "processed" / "co2_sources" / "ceads_city_emissions_prefecture_long.csv"
SOURCE_PREFECTURE_JOIN = DATA / "processed" / "admin" / "source_prefecture_join_top300_with_dac.csv"
STANDARD_CITY_NAMES = DATA / "processed" / "admin" / "city_names_en_standard.csv"


PATHWAY_LABELS = {
    "geological_storage": "Geological storage",
    "mineralization": "Mineralization",
    "co2_h2_ft_saf": "FT-SAF",
    "co2_methanol_to_jet_saf": "MTJ-SAF",
    "rwgs_to_co": "RWGS-CO",
    "co2_to_methanol": "Methanol",
    "co2_to_methane": "Methane",
    "electrolysis_to_formate": "Electro-formate",
    "electrolysis_to_co": "Electro-CO",
    "electrolysis_to_ethylene": "Electro-ethylene",
    "photoelectrochemical_to_formate": "PEC-formate",
    "photocatalytic_to_co": "Photocatalytic CO",
}

CITY_DISPLAY_NAMES = {
    "120000": "Tianjin",
    "130200": "Tangshan",
    "130300": "Qinhuangdao",
    "130800": "Chengde",
    "130900": "Cangzhou",
    "150600": "Ordos",
    "152500": "Xilingol League",
    "330900": "Zhoushan",
    "341200": "Fuyang",
    "360400": "Jiujiang",
    "360500": "Xinyu",
    "370100": "Jinan",
    "370400": "Zaozhuang",
    "371100": "Rizhao",
    "371400": "Dezhou",
    "371600": "Binzhou",
    "420100": "Wuhan",
    "440300": "Shenzhen",
    "522700": "Qiannan",
    "610800": "Yulin",
    "620100": "Lanzhou",
    "620900": "Jiuquan",
    "632800": "Haixi",
    "640100": "Yinchuan",
    "650500": "Hami",
}

ADMIN_SUFFIXES = (
    "特别行政区",
    "维吾尔自治区",
    "壮族自治区",
    "回族自治区",
    "自治区",
    "自治州",
    "自治县",
    "省",
    "地区",
    "盟",
    "市",
    "县",
)


def contains_cjk(value: str) -> bool:
    return any("\u3400" <= char <= "\u9fff" for char in value)


def pinyin_title(value: str) -> str:
    cleaned = value.strip()
    for suffix in ADMIN_SUFFIXES:
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)]
            break
    if not cleaned or not contains_cjk(cleaned) or lazy_pinyin is None:
        return ""
    joined = "".join(piece.lower() for piece in lazy_pinyin(cleaned, errors="ignore") if piece)
    return joined[:1].upper() + joined[1:] if joined else ""


def load_standard_city_names() -> dict[str, str]:
    if not STANDARD_CITY_NAMES.exists():
        return {}
    with STANDARD_CITY_NAMES.open(newline="", encoding="utf-8-sig") as handle:
        return {
            str(row["city_id"]).strip(): row["city_name_en"].strip()
            for row in csv.DictReader(handle)
            if row.get("city_id") and row.get("city_name_en")
        }


STANDARD_CITY_NAME_LOOKUP = load_standard_city_names()


def display_city_name(city_id: str, source_region: str, city_name: str = "") -> str:
    if city_id in STANDARD_CITY_NAME_LOOKUP:
        return STANDARD_CITY_NAME_LOOKUP[city_id]
    if city_id in CITY_DISPLAY_NAMES:
        return CITY_DISPLAY_NAMES[city_id]
    romanized = pinyin_title(city_name)
    if romanized:
        return romanized
    if city_name and not contains_cjk(city_name):
        return city_name
    return f"{source_region} prefecture {city_id}"


def display_admin_name(raw_name: str, fallback: str) -> str:
    romanized = pinyin_title(raw_name)
    if romanized:
        return romanized
    if raw_name and not contains_cjk(raw_name):
        return raw_name
    return fallback


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def f(value: Any, default: float = 0.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def simplify_ring(ring: list[list[float]], max_points: int = 80) -> list[list[float]]:
    if len(ring) <= max_points:
        return ring
    step = max(1, len(ring) // max_points)
    sampled = ring[::step]
    if sampled[-1] != ring[-1]:
        sampled.append(ring[-1])
    return sampled


def simplify_geometry(geometry: dict[str, Any]) -> dict[str, Any]:
    geom_type = geometry.get("type")
    coords = geometry.get("coordinates", [])
    if geom_type == "Polygon":
        return {
            "type": "Polygon",
            "coordinates": [simplify_ring(ring) for ring in coords],
        }
    if geom_type == "MultiPolygon":
        return {
            "type": "MultiPolygon",
            "coordinates": [[simplify_ring(ring) for ring in polygon] for polygon in coords],
        }
    return geometry


def load_points(path: Path, id_col: str) -> dict[str, dict[str, Any]]:
    points: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return points
    for row in read_csv(path):
        points[str(row[id_col])] = {
            "id": row[id_col],
            "region": row.get("region", ""),
            "type": row.get("source_type") or row.get("sink_type") or "",
            "lon": f(row.get("longitude")),
            "lat": f(row.get("latitude")),
            "capacity": f(row.get("co2_available_mtpa") or row.get("capacity_mtco2_per_year")),
        }
    return points


def load_ceads_city_histories() -> dict[str, dict[str, Any]]:
    if not CEADS_CITY_SUMMARY.exists() or not CEADS_CITY_LONG.exists():
        return {}
    summary_rows = {str(row["prefecture_code"]): row for row in read_csv(CEADS_CITY_SUMMARY)}
    series_by_city: dict[str, dict[int, float]] = {}
    for row in read_csv(CEADS_CITY_LONG):
        if row.get("match_status") != "matched" or int(f(row.get("use_in_map"))) != 1:
            continue
        city_id = str(row["prefecture_code"])
        year = int(f(row["year"]))
        series_by_city.setdefault(city_id, {})
        series_by_city[city_id][year] = series_by_city[city_id].get(year, 0.0) + f(row["emissions_mtco2"])
    histories: dict[str, dict[str, Any]] = {}
    for city_id, row in summary_rows.items():
        series = [
            {"year": year, "emissions_mtco2": value}
            for year, value in sorted(series_by_city.get(city_id, {}).items())
        ]
        histories[city_id] = {
            "available": True,
            "latest_year": int(f(row.get("latest_year"))),
            "latest_emissions_mtco2": f(row.get("latest_emissions_mtco2")),
            "peak_year": int(f(row.get("peak_year"))),
            "peak_emissions_mtco2": f(row.get("peak_emissions_mtco2")),
            "emissions_2010_mtco2": f(row.get("emissions_2010_mtco2")),
            "emissions_2019_mtco2": f(row.get("emissions_2019_mtco2")),
            "change_2010_to_latest_pct": f(row.get("change_2010_to_latest_pct"), None),
            "trend_slope_mtco2_per_year": f(row.get("trend_slope_mtco2_per_year")),
            "years_observed": int(f(row.get("years_observed"))),
            "match_confidence_min": f(row.get("match_confidence_min")),
            "history_evidence_grade": row.get("history_evidence_grade", ""),
            "series": series,
        }
    return histories


def load_screened_source_counts() -> dict[str, int]:
    if not SOURCE_PREFECTURE_JOIN.exists():
        return {}
    counts: dict[str, int] = {}
    for row in read_csv(SOURCE_PREFECTURE_JOIN):
        city_id = str(row.get("prefecture_code", ""))
        if not city_id:
            continue
        counts[city_id] = counts.get(city_id, 0) + 1
    return counts


def chain_steps_for_city(
    *,
    has_metrics: bool,
    source_count: int,
    has_ceads: bool,
) -> list[dict[str, str]]:
    source_ok = source_count > 0
    model_ok = has_metrics
    return [
        {
            "id": "boundary",
            "label": "1. City boundary",
            "status": "available",
            "detail": "Prefecture polygon is available and drawn on the map.",
        },
        {
            "id": "large_point_source",
            "label": "2. Large industrial CO2 point source",
            "status": "available" if source_ok else "missing",
            "detail": (
                f"{source_count} screened large point source(s) are joined to this prefecture."
                if source_ok
                else "No screened large industrial point source is joined to this prefecture in the current top-source package."
            ),
        },
        {
            "id": "capture_parameters",
            "label": "3. Capture cost, energy, purity and pressure",
            "status": "available" if model_ok else "missing",
            "detail": (
                "Capture cost, energy, purity, pressure and impurity assumptions are assigned to the screened source package."
                if model_ok
                else "Needs source-specific capture cost, capture energy, CO2 purity, pressure and impurity assumptions."
            ),
        },
        {
            "id": "destination_specs",
            "label": "4. Destination and CO2 specification",
            "status": "available" if model_ok else "missing",
            "detail": (
                "Storage/utilization destinations, capacity limits and CO2 acceptance specifications are linked."
                if model_ok
                else "Needs a linked storage basin, oilfield, mineralization site, chemical/fuel market, hub or port with CO2 acceptance specifications."
            ),
        },
        {
            "id": "transport",
            "label": "5. Transport route and cost",
            "status": "available" if model_ok else "missing",
            "detail": (
                "Source-sink distance, transport mode and route-cost assumptions are evaluated."
                if model_ok
                else "Needs a source-to-destination route, distance, transport mode and scale-adjusted cost/emissions calculation."
            ),
        },
        {
            "id": "market_policy",
            "label": "6. Market and policy parameters",
            "status": "available" if model_ok else ("partial" if has_ceads else "missing"),
            "detail": (
                "Product price/capacity, carbon price, carbon tax and credit assumptions are available for pathway evaluation."
                if model_ok
                else (
                    "City emissions are available, but product-market, policy-credit and pathway-capacity parameters are not linked."
                    if has_ceads
                    else "Needs product market size/prices and carbon-policy assumptions before profitability can be evaluated."
                )
            ),
        },
    ]


def build_city_metrics() -> dict[str, Any]:
    rows = read_csv(CITY / "city_archetypes_by_year.csv")
    features = read_csv(MM / "city_multimodal_features.csv") if (MM / "city_multimodal_features.csv").exists() else []
    feature_lookup = {str(row["city_id"]): row for row in features}
    ceads_histories = load_ceads_city_histories()
    by_city: dict[str, dict[str, Any]] = {}
    for row in rows:
        city_id = str(row["city_id"])
        year = str(int(row["year"]))
        city_display = display_city_name(city_id, row["source_region"], row.get("city_name", ""))
        record = by_city.setdefault(
            city_id,
            {
                "city_id": city_id,
                "city_name": city_display,
                "city_name_en": city_display,
                "display_name": city_display,
                "display_name_en": city_display,
                "source_region": row["source_region"],
                "timeline": {},
                "allocations": [],
                "ceads_history": ceads_histories.get(city_id, {"available": False, "series": []}),
            },
        )
        record["timeline"][year] = {
            "archetype": row["archetype"],
            "archetype_label": row["archetype_label"],
            "archetype_confidence": f(row["archetype_confidence"]),
            "investment_logic": row["investment_logic"],
            "recommended_base": row["recommended_base_from_previous_model"],
            "best_pathway": row["best_pathway"],
            "best_pathway_label": PATHWAY_LABELS.get(row["best_pathway"], row["best_pathway"]),
            "best_product": row["best_product"],
            "best_family": row["best_family"],
            "best_margin_usd_per_tco2": f(row["best_margin_usd_per_tco2"]),
            "best_npv_proxy_musd": f(row["best_npv_proxy_musd"]),
            "nearest_storage_distance_km": f(row["nearest_storage_distance_km"]),
            "storage_distance_band": row["storage_distance_band"],
            "best_storage_margin_usd_per_tco2": f(row["best_storage_margin_usd_per_tco2"]),
            "best_nonstorage_pathway": row["best_nonstorage_pathway"],
            "best_nonstorage_margin_usd_per_tco2": f(row["best_nonstorage_margin_usd_per_tco2"]),
            "candidate_count": f(row["candidate_count"]),
        }
    for city_id, row in feature_lookup.items():
        if city_id not in by_city:
            continue
        by_city[city_id]["multimodal"] = {
            "readiness_score": f(row["multimodal_readiness_score"]),
            "dominant_allocation_category": row["dominant_allocation_category"],
            "first_profitable_year": row.get("first_profitable_year", ""),
            "fusion_scores": {
                "near_term_profit": f(row.get("fusion_near_term_profit_score")),
                "neutrality_backbone": f(row.get("fusion_2060_neutrality_backbone_score")),
                "policy_exit_resilience": f(row.get("fusion_policy_exit_resilience_score")),
                "data_quality_priority": f(row.get("fusion_data_quality_priority_score")),
            },
            "fusion_ranks": {
                "near_term_profit": f(row.get("rank_near_term_profit")),
                "neutrality_backbone": f(row.get("rank_2060_neutrality_backbone")),
                "policy_exit_resilience": f(row.get("rank_policy_exit_resilience")),
                "data_quality_priority": f(row.get("rank_data_quality_priority")),
            },
            "component_scores": {
                "policy_text": f(row.get("feature_policy_text_score")),
                "visual_remote_sensing": f(row.get("feature_visual_remote_sensing_score")),
                "process_flowsheet": f(row.get("feature_process_flowsheet_score")),
                "reservoir_simulation": f(row.get("feature_reservoir_simulation_score")),
            },
            "component_sources": {
                "policy_top_doc_ids": row.get("policy_top_doc_ids", ""),
                "visual_raster_status": row.get("visual_raster_status", ""),
                "flowsheet_source_type": row.get("flowsheet_source_type", ""),
                "reservoir_simulator": row.get("reservoir_simulator", ""),
            },
            "flags": {
                "TEA/LCA": f(row["tabular_tea_lca_flag"]),
                "Geospatial": f(row["geospatial_vector_flag"]),
                "Temporal policy": f(row["temporal_power_policy_flag"]),
                "Policy text embedding": f(row["text_policy_literature_flag"]),
                "Process/reservoir simulation": f(row["process_simulation_flag"]),
                "Satellite/visual proxy": f(row["remote_sensing_facility_proxy_flag"]),
                "Market demand": f(row["market_demand_flag"]),
            },
        }
    return by_city


def attach_allocations(cities: dict[str, Any]) -> list[dict[str, Any]]:
    rows = read_csv(OPT / "lp_top_allocations.csv")
    sources = load_points(DATA / "real_inputs_top300_with_dac" / "spatial_sources_real.csv", "source_id")
    destinations = load_points(DATA / "real_inputs_top300_with_dac" / "spatial_destinations_real.csv", "destination_id")
    route_links: list[dict[str, Any]] = []
    for row in rows:
        if (
            int(row["year"]) != 2060
            or row["scenario"] != "policy_supported_effort"
            or row.get("climate_constraint") != "positive_net_avoided"
            or row.get("durable_target_mtco2_per_year")
        ):
            continue
        city_id = str(row["city_id"])
        allocation = {
            "source_id": row["source_id"],
            "destination_id": row["destination_id"],
            "category": row["category"],
            "pathway": row["pathway"],
            "pathway_label": row["pathway_label"],
            "product": row["product"],
            "allocated_mtco2_per_year": f(row["allocated_mtco2_per_year"]),
            "margin_usd_per_tco2": f(row["adjusted_margin_usd_per_tco2"]),
            "profit_musd_per_year": f(row["profit_musd_per_year"]),
            "durable_flag": int(row["durable_flag"]),
            "distance_km": f(row["distance_km"]),
        }
        if city_id in cities:
            cities[city_id]["allocations"].append(allocation)
        source = sources.get(row["source_id"])
        dest = destinations.get(row["destination_id"])
        if source and dest:
            route_links.append(
                {
                    **allocation,
                    "city_id": city_id,
                    "source_lon": source["lon"],
                    "source_lat": source["lat"],
                    "destination_lon": dest["lon"],
                    "destination_lat": dest["lat"],
                    "source_type": source["type"],
                    "destination_type": dest["type"],
                }
            )
    for city in cities.values():
        total = sum(item["allocated_mtco2_per_year"] for item in city["allocations"])
        durable = sum(item["allocated_mtco2_per_year"] for item in city["allocations"] if item["durable_flag"])
        profit = sum(item["profit_musd_per_year"] for item in city["allocations"])
        city["allocation_summary"] = {
            "allocated_mtco2_per_year": total,
            "durable_mtco2_per_year": durable,
            "profit_musd_per_year": profit,
            "route_count": len(city["allocations"]),
        }
        city["allocations"].sort(key=lambda item: item["allocated_mtco2_per_year"], reverse=True)
    route_links.sort(key=lambda item: item["allocated_mtco2_per_year"], reverse=True)
    return route_links


def build_boundaries(cities: dict[str, Any]) -> dict[str, Any]:
    admin = json.loads((DATA / "admin" / "prefecture_boundaries.geojson").read_text(encoding="utf-8"))
    ceads_histories = load_ceads_city_histories()
    source_counts = load_screened_source_counts()
    out_features = []
    for feature in admin.get("features", []):
        props = feature.get("properties", {})
        city_id = str(props.get("prefecture_code", ""))
        metrics = cities.get(city_id)
        source_count = source_counts.get(city_id, 0)
        standard_city_name = STANDARD_CITY_NAME_LOOKUP.get(city_id)
        city_display = (
            standard_city_name
            or (metrics["display_name"] if metrics else "")
            or display_admin_name(props.get("prefecture_name", ""), f"City {city_id}")
        )
        province_display = display_admin_name(props.get("province_name", ""), "Unknown province")
        ceads_history = metrics.get("ceads_history", {}) if metrics else ceads_histories.get(city_id, {})
        has_ceads = bool(ceads_history.get("available"))
        if metrics:
            data_status = "model_result"
            data_status_label = "Model result available"
        elif has_ceads:
            data_status = "emissions_only"
            data_status_label = "CEADs emissions only; no screened point-source pathway result"
        else:
            data_status = "boundary_only"
            data_status_label = "Boundary only; no matched city emissions or pathway result"
        chain_steps = chain_steps_for_city(
            has_metrics=bool(metrics),
            source_count=source_count,
            has_ceads=has_ceads,
        )
        missing_chain = [step["label"] for step in chain_steps if step["status"] == "missing"]
        compact_props = {
            "city_id": city_id,
            "city_name": city_display,
            "city_name_en": city_display,
            "province_name": province_display,
            "province_name_en": province_display,
            "screened": bool(metrics),
            "data_status": data_status,
            "data_status_label": data_status_label,
            "screened_source_count": source_count,
            "chain_steps": chain_steps,
            "missing_chain_count": len(missing_chain),
            "missing_chain_labels": missing_chain,
            "center": props.get("center") or props.get("centroid"),
            "ceads_latest_emissions": ceads_history.get("latest_emissions_mtco2"),
            "ceads_latest_year": ceads_history.get("latest_year"),
            "ceads_peak_year": ceads_history.get("peak_year"),
            "ceads_peak_emissions": ceads_history.get("peak_emissions_mtco2"),
            "ceads_evidence_grade": ceads_history.get("history_evidence_grade"),
        }
        if metrics and "2060" in metrics["timeline"]:
            y2060 = metrics["timeline"]["2060"]
            y2030 = metrics["timeline"].get("2030", {})
            compact_props.update(
                {
                    "archetype": y2060["archetype"],
                    "best_pathway": y2060["best_pathway"],
                    "best_margin_2030": y2030.get("best_margin_usd_per_tco2"),
                    "best_margin_2060": y2060["best_margin_usd_per_tco2"],
                    "allocated_2060": metrics["allocation_summary"]["allocated_mtco2_per_year"],
                }
            )
        out_features.append(
            {
                "type": "Feature",
                "properties": compact_props,
                "geometry": simplify_geometry(feature.get("geometry", {})),
            }
        )
    return {"type": "FeatureCollection", "features": out_features}


def build_city_overlay(boundaries: dict[str, Any]) -> dict[str, Any]:
    """Compact per-prefecture attributes used with CDN-hosted boundary geometry."""
    cities = {}
    for feature in boundaries.get("features", []):
        props = feature.get("properties", {})
        city_id = props.get("city_id")
        if not city_id:
            continue
        screened = 1 if props.get("screened") else 0
        source_count = props.get("screened_source_count") or 0
        if props.get("ceads_latest_emissions") is None and screened == 0 and source_count == 0:
            continue
        cities[city_id] = [
            round(float(props["ceads_latest_emissions"]), 3)
            if props.get("ceads_latest_emissions") is not None
            else None,
            props.get("ceads_latest_year"),
            round(float(props["ceads_peak_emissions"]), 3)
            if props.get("ceads_peak_emissions") is not None
            else None,
            props.get("ceads_peak_year"),
            screened,
            source_count,
        ]
    return {
        "schema": [
            "ceads_latest_emissions",
            "ceads_latest_year",
            "ceads_peak_emissions",
            "ceads_peak_year",
            "screened",
            "screened_source_count",
        ],
        "cities": cities,
    }


def build_supporting_tables() -> dict[str, Any]:
    uncertainty = {
        row["pathway"]: {
            "pathway_label": row["pathway_label"],
            "product": row["product"],
            "probability_positive": f(row["probability_positive"]),
            "p05": f(row["margin_p05_usd_per_tco2"]),
            "p50": f(row["margin_p50_usd_per_tco2"]),
            "p95": f(row["margin_p95_usd_per_tco2"]),
        }
        for row in read_csv(OPT / "uncertainty_positive_probability.csv")
    }
    drivers: dict[str, list[dict[str, Any]]] = {}
    driver_path = OPT / "uncertainty_driver_rank.csv"
    if driver_path.exists():
        for row in read_csv(driver_path):
            drivers.setdefault(row["pathway"], []).append(
                {"driver": row["driver"], "correlation": f(row["abs_correlation_with_margin"])}
            )
    stress_rows = [
        row
        for row in read_csv(STRESS / "market_stress_summary.csv")
        if int(row["year"]) == 2060 and row["pathway"] == "all"
    ]
    stress = [
        {
            "scenario": row["scenario"],
            "scenario_label": row["scenario_label"],
            "category": row["category"],
            "category_label": row["category_label"],
            "profit_busd_per_year": f(row["profit_busd_per_year"]),
            "allocated_mtco2_per_year": f(row["allocated_mtco2_per_year"]),
        }
        for row in stress_rows
    ]
    manifest_path = MM / "modality_manifest.csv"
    modalities = read_csv(manifest_path) if manifest_path.exists() else []
    return {"uncertainty": uncertainty, "drivers": drivers, "stress": stress, "modalities": modalities}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cities = build_city_metrics()
    route_links = attach_allocations(cities)
    boundaries = build_boundaries(cities)
    support = build_supporting_tables()
    summary = {
        "model_version": "temporal_dynamic_2030_2060",
        "temporal_dynamics_file": str((DATA / "china2060_temporal_dynamics.csv").relative_to(ROOT)),
        "temporal_dynamics_scope": (
            "Annual source availability, capture cost, capture energy, capture-process emissions, "
            "transport cost, destination capacity, and CEADs city caps are scaled before route scoring."
        ),
        "years": [2030, 2035, 2040, 2045, 2050, 2055, 2060],
        "city_count": len(cities),
        "positive_2030": sum(1 for city in cities.values() if city["timeline"].get("2030", {}).get("best_margin_usd_per_tco2", -1) > 0),
        "positive_2060": sum(1 for city in cities.values() if city["timeline"].get("2060", {}).get("best_margin_usd_per_tco2", -1) > 0),
        "allocated_cities_2060": sum(1 for city in cities.values() if city["allocation_summary"]["allocated_mtco2_per_year"] > 0),
        "managed_mtco2_2060": sum(city["allocation_summary"]["allocated_mtco2_per_year"] for city in cities.values()),
        "durable_mtco2_2060": sum(city["allocation_summary"]["durable_mtco2_per_year"] for city in cities.values()),
        "profit_busd_2060": sum(city["allocation_summary"]["profit_musd_per_year"] for city in cities.values()) / 1000.0,
        "prefecture_boundary_count": len(boundaries["features"]),
        "boundary_only_city_count": sum(
            1 for feature in boundaries["features"] if feature["properties"].get("data_status") == "boundary_only"
        ),
        "emissions_only_city_count": sum(
            1 for feature in boundaries["features"] if feature["properties"].get("data_status") == "emissions_only"
        ),
        "ceads_history_city_count": sum(1 for city in cities.values() if city.get("ceads_history", {}).get("available")),
        "ceads_latest_emissions_mtco2_sum": sum(
            f(city.get("ceads_history", {}).get("latest_emissions_mtco2"))
            for city in cities.values()
            if city.get("ceads_history", {}).get("available")
        ),
    }
    write_json(OUT / "city_boundaries.geojson", boundaries)
    write_json(OUT / "city_overlay.json", build_city_overlay(boundaries))
    write_json(
        OUT / "city_names_en.json",
        {
            str(feature["properties"]["city_id"]): feature["properties"]["city_name_en"]
            for feature in boundaries["features"]
            if feature.get("properties", {}).get("city_id")
        },
    )
    write_json(OUT / "city_metrics.json", cities)
    write_json(OUT / "route_links.json", route_links)
    write_json(OUT / "supporting_tables.json", support)
    write_json(OUT / "summary.json", summary)
    print(f"Wrote interactive map data to {OUT}")


if __name__ == "__main__":
    main()
