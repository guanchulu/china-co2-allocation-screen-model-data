"""Expand the public city-chain overlay with lower-threshold sources and DAC.

This script does not replace the audited/optimized city model. It adds a
screening layer for cities that were previously shown as emissions-only or
boundary-only:

- lower-threshold Climate TRACE point sources >= 0.25 MtCO2/yr gross emissions
- a priority-city fallback chain for tier-2-and-above cities
- a simple DAC fallback chain, intentionally shown as negative-margin unless a
  large durable-removal credit is assumed

The output is consumed by docs/interactive_map_public/static_site/chain_patch.js.
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PY_OUT = ROOT / "docs" / "interactive_map_public" / "static_site" / "data"
LOCAL_OUT = ROOT / "docs" / "interactive_map" / "data"
BOUNDARIES = ROOT / "data" / "admin" / "prefecture_boundaries.geojson"
PUBLIC_BOUNDARIES = LOCAL_OUT / "city_boundaries.geojson"
BASE_OVERLAY = PY_OUT / "city_overlay.json"
CT_SOURCES = ROOT / "data" / "processed" / "co2_sources" / "climatetrace_china_key_sources_annual.csv"
CEADS_SUMMARY = ROOT / "data" / "processed" / "co2_sources" / "ceads_city_emissions_prefecture_summary.csv"
STANDARD_CITY_NAMES = ROOT / "data" / "processed" / "admin" / "city_names_en_standard.csv"


SOURCE_YEAR = 2024
LOWER_THRESHOLD_GROSS_MTCO2 = 0.25
MICRO_THRESHOLD_GROSS_MTCO2 = 0.05
CAPTURE_RATE = 0.90
DAC_MODULE_MTCO2_PER_YEAR = 0.50
DAC_COST_2060_USD_T = 285.0
DAC_POLICY_CREDIT_2060_USD_T = 180.0


# Working definition used for the public map. It is intentionally transparent:
# these are high-priority urban centers for which the map should show a complete
# screening chain even when the industrial point-source chain is unattractive.
PRIORITY_CITIES: dict[str, str] = {
    "110000": "Beijing",
    "120000": "Tianjin",
    "130100": "Shijiazhuang",
    "140100": "Taiyuan",
    "150100": "Hohhot",
    "210100": "Shenyang",
    "210200": "Dalian",
    "220100": "Changchun",
    "230100": "Harbin",
    "310000": "Shanghai",
    "320100": "Nanjing",
    "320200": "Wuxi",
    "320400": "Changzhou",
    "320500": "Suzhou",
    "320600": "Nantong",
    "321000": "Yangzhou",
    "321100": "Zhenjiang",
    "321200": "Taizhou",
    "330100": "Hangzhou",
    "330200": "Ningbo",
    "330300": "Wenzhou",
    "330400": "Jiaxing",
    "330600": "Shaoxing",
    "340100": "Hefei",
    "350100": "Fuzhou",
    "350200": "Xiamen",
    "350500": "Quanzhou",
    "360100": "Nanchang",
    "370100": "Jinan",
    "370200": "Qingdao",
    "410100": "Zhengzhou",
    "420100": "Wuhan",
    "430100": "Changsha",
    "440100": "Guangzhou",
    "440300": "Shenzhen",
    "440400": "Zhuhai",
    "440500": "Shantou",
    "440600": "Foshan",
    "440700": "Jiangmen",
    "441300": "Huizhou",
    "441900": "Dongguan",
    "450100": "Nanning",
    "450200": "Liuzhou",
    "460100": "Haikou",
    "500000": "Chongqing",
    "510100": "Chengdu",
    "510700": "Mianyang",
    "520100": "Guiyang",
    "530100": "Kunming",
    "610100": "Xi'an",
    "620100": "Lanzhou",
    "650100": "Urumqi",
}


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


KNOWN_ENGLISH_NAMES = {
    **STANDARD_CITY_NAME_LOOKUP,
    **PRIORITY_CITIES,
    "130200": "Tangshan",
    "130300": "Qinhuangdao",
    "130400": "Handan",
    "130500": "Xingtai",
    "130600": "Baoding",
    "130700": "Zhangjiakou",
    "130800": "Chengde",
    "130900": "Cangzhou",
    "131000": "Langfang",
    "131100": "Hengshui",
    "150200": "Baotou",
    "150600": "Ordos",
    "330900": "Zhoushan",
    "370400": "Zaozhuang",
    "371100": "Rizhao",
    "371600": "Binzhou",
    "610800": "Yulin",
    "620900": "Jiuquan",
    "632800": "Haixi",
    "640100": "Yinchuan",
    "650500": "Hami",
}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def as_float(value: Any, default: float | None = 0.0) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def normalize_city_id(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return text if len(text) == 6 else text.zfill(6)


def load_base_overlay() -> dict[str, Any]:
    payload = json.loads(BASE_OVERLAY.read_text(encoding="utf-8-sig"))
    return payload.get("cities", payload)


def overlay_to_object(record: Any) -> dict[str, Any]:
    if isinstance(record, list):
        latest, latest_year, peak, peak_year, screened, source_count = record[:6]
        status = "model_result" if screened else ("emissions_only" if latest is not None else "boundary_only")
        return {
            "ceads_latest_emissions": latest,
            "ceads_latest_year": latest_year,
            "ceads_peak_emissions": peak,
            "ceads_peak_year": peak_year,
            "screened": bool(screened),
            "data_status": status,
            "screened_source_count": source_count or 0,
        }
    allowed = {
        "ceads_latest_emissions",
        "ceads_latest_year",
        "ceads_peak_emissions",
        "ceads_peak_year",
        "screened",
        "data_status",
        "screened_source_count",
        "ceads_evidence_grade",
    }
    return {key: value for key, value in dict(record or {}).items() if key in allowed}


def object_to_compact(record: dict[str, Any]) -> list[Any]:
    return [
        record.get("ceads_latest_emissions"),
        record.get("ceads_latest_year"),
        record.get("ceads_peak_emissions"),
        record.get("ceads_peak_year"),
        1 if record.get("screened") else 0,
        int(record.get("screened_source_count") or 0),
    ]


STATUS_CODES = {
    "boundary_only": 0,
    "emissions_only": 1,
    "model_result": 2,
    "lower_threshold_screen": 3,
    "tier2_priority_dac": 4,
}


def object_to_extended(record: dict[str, Any]) -> list[Any]:
    """Compact overlay row. Keep schema in main() synchronized."""
    return [
        record.get("ceads_latest_emissions"),
        record.get("ceads_latest_year"),
        record.get("ceads_peak_emissions"),
        record.get("ceads_peak_year"),
        1 if record.get("screened") else 0,
        int(record.get("screened_source_count") or 0),
        STATUS_CODES.get(record.get("data_status"), 0),
        int(record.get("lower_threshold_source_count") or 0),
        round(float(record.get("lower_threshold_available_mtco2") or 0.0), 3),
        int(record.get("micro_source_count") or 0),
        round(float(record.get("micro_available_mtco2") or 0.0), 3),
        1 if record.get("tier2_priority_city") else 0,
        1 if record.get("dac_fallback_available") else 0,
        record.get("dac_cost_2060_usd_t"),
        record.get("dac_policy_credit_2060_usd_t"),
        record.get("dac_margin_2060_usd_t"),
        record.get("dac_required_credit_2060_usd_t"),
        record.get("dac_module_mtco2_per_year"),
    ]


def object_to_delta(record: dict[str, Any]) -> list[Any]:
    return [
        STATUS_CODES.get(record.get("data_status"), 0),
        int(record.get("lower_threshold_source_count") or 0),
        round(float(record.get("lower_threshold_available_mtco2") or 0.0), 3),
        int(record.get("micro_source_count") or 0),
        round(float(record.get("micro_available_mtco2") or 0.0), 3),
        1 if record.get("tier2_priority_city") else 0,
        1 if record.get("dac_fallback_available") else 0,
    ]


def point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    if not ring:
        return False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        crosses = (yi > lat) != (yj > lat)
        if crosses:
            x_at_lat = (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
            if lon < x_at_lat:
                inside = not inside
        j = i
    return inside


def point_in_polygon(lon: float, lat: float, polygon: list[list[list[float]]]) -> bool:
    if not polygon or not point_in_ring(lon, lat, polygon[0]):
        return False
    for hole in polygon[1:]:
        if point_in_ring(lon, lat, hole):
            return False
    return True


def geometry_contains(lon: float, lat: float, geometry: dict[str, Any]) -> bool:
    gtype = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if gtype == "Polygon":
        return point_in_polygon(lon, lat, coords)
    if gtype == "MultiPolygon":
        return any(point_in_polygon(lon, lat, polygon) for polygon in coords)
    return False


def geometry_bounds(geometry: dict[str, Any]) -> tuple[float, float, float, float]:
    points: list[list[float]] = []

    def add_coords(coords: Any) -> None:
        if not coords:
            return
        if isinstance(coords[0], (int, float)):
            points.append(coords)
            return
        for item in coords:
            add_coords(item)

    add_coords(geometry.get("coordinates") or [])
    lons = [p[0] for p in points]
    lats = [p[1] for p in points]
    return min(lons), min(lats), max(lons), max(lats)


def load_boundary_index() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    admin = json.loads(BOUNDARIES.read_text(encoding="utf-8-sig"))
    boundaries = []
    for feature in admin["features"]:
        props = feature["properties"]
        city_id = normalize_city_id(props["prefecture_code"])
        center = props.get("center") or props.get("centroid") or [0, 0]
        bounds = geometry_bounds(feature["geometry"])
        boundaries.append(
            {
                "city_id": city_id,
                "province_code": normalize_city_id(props.get("province_code")),
                "province_name_zh": props.get("province_name", ""),
                "prefecture_name_zh": props.get("prefecture_name", ""),
                "center": center,
                "bounds": bounds,
                "geometry": feature["geometry"],
            }
        )
    return boundaries, {item["city_id"]: item for item in boundaries}


def nearest_boundary(lon: float, lat: float, boundaries: list[dict[str, Any]]) -> str:
    best_city = ""
    best_dist = float("inf")
    for item in boundaries:
        cx, cy = item["center"]
        dist = (lon - cx) ** 2 + (lat - cy) ** 2
        if dist < best_dist:
            best_city = item["city_id"]
            best_dist = dist
    return best_city


def assign_city(lon: float, lat: float, boundaries: list[dict[str, Any]]) -> tuple[str, str]:
    for item in boundaries:
        min_lon, min_lat, max_lon, max_lat = item["bounds"]
        if lon < min_lon or lon > max_lon or lat < min_lat or lat > max_lat:
            continue
        if geometry_contains(lon, lat, item["geometry"]):
            return item["city_id"], "polygon_contains"
    return nearest_boundary(lon, lat, boundaries), "nearest_centroid_fallback"


def load_public_city_names() -> dict[str, dict[str, str]]:
    if not PUBLIC_BOUNDARIES.exists():
        return {}
    payload = json.loads(PUBLIC_BOUNDARIES.read_text(encoding="utf-8-sig"))
    out: dict[str, dict[str, str]] = {}
    for feature in payload.get("features", []):
        props = feature.get("properties", {})
        city_id = normalize_city_id(props.get("city_id"))
        if not city_id:
            continue
        out[city_id] = {
            "city_name": props.get("city_name") or props.get("city_name_en") or KNOWN_ENGLISH_NAMES.get(city_id, f"City {city_id}"),
            "city_name_en": props.get("city_name_en") or props.get("city_name") or KNOWN_ENGLISH_NAMES.get(city_id, f"City {city_id}"),
            "province_name": props.get("province_name") or props.get("province_name_en") or "",
            "province_name_en": props.get("province_name_en") or props.get("province_name") or "",
        }
    return out


def load_ceads() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not CEADS_SUMMARY.exists():
        return out
    for row in read_csv(CEADS_SUMMARY):
        city_id = normalize_city_id(row.get("prefecture_code"))
        out[city_id] = {
            "ceads_latest_emissions": round(float(row["latest_emissions_mtco2"]), 3),
            "ceads_latest_year": int(float(row["latest_year"])),
            "ceads_peak_emissions": round(float(row["peak_emissions_mtco2"]), 3),
            "ceads_peak_year": int(float(row["peak_year"])),
            "ceads_evidence_grade": row.get("history_evidence_grade", ""),
        }
    return out


def build_lower_threshold_sources(boundaries: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    city_stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "lower_threshold_source_count": 0,
            "lower_threshold_available_mtco2": 0.0,
            "micro_source_count": 0,
            "micro_available_mtco2": 0.0,
            "source_types": Counter(),
            "join_methods": Counter(),
        }
    )
    total_sources = 0
    selected_sources = 0
    micro_sources = 0
    with CT_SOURCES.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if int(float(row["year"])) != SOURCE_YEAR or row.get("gas", "").lower() != "co2":
                continue
            total_sources += 1
            emissions_mt = float(row["emissions_tco2"]) / 1_000_000.0
            if emissions_mt < MICRO_THRESHOLD_GROSS_MTCO2:
                continue
            lon = as_float(row.get("lon"), None)
            lat = as_float(row.get("lat"), None)
            if lon is None or lat is None:
                continue
            city_id, join_method = assign_city(lon, lat, boundaries)
            captured_mt = emissions_mt * CAPTURE_RATE
            stats = city_stats[city_id]
            if emissions_mt >= LOWER_THRESHOLD_GROSS_MTCO2:
                selected_sources += 1
                stats["lower_threshold_source_count"] += 1
                stats["lower_threshold_available_mtco2"] += captured_mt
                stats["source_types"][row.get("source_type", "unknown")] += 1
                stats["join_methods"][join_method] += 1
            else:
                micro_sources += 1
                stats["micro_source_count"] += 1
                stats["micro_available_mtco2"] += captured_mt

    compact: dict[str, dict[str, Any]] = {}
    for city_id, stats in city_stats.items():
        compact[city_id] = {
            "lower_threshold_source_count": int(stats["lower_threshold_source_count"]),
            "lower_threshold_available_mtco2": round(stats["lower_threshold_available_mtco2"], 3),
            "micro_source_count": int(stats["micro_source_count"]),
            "micro_available_mtco2": round(stats["micro_available_mtco2"], 3),
        }
    summary = {
        "source_year": SOURCE_YEAR,
        "total_climatetrace_sources_in_year": total_sources,
        "lower_threshold_gross_mtco2_per_year": LOWER_THRESHOLD_GROSS_MTCO2,
        "micro_threshold_gross_mtco2_per_year": MICRO_THRESHOLD_GROSS_MTCO2,
        "selected_lower_threshold_sources": selected_sources,
        "selected_micro_sources": micro_sources,
        "capture_rate": CAPTURE_RATE,
        "lower_threshold_city_count": sum(1 for row in compact.values() if row["lower_threshold_source_count"] > 0),
        "micro_source_city_count": sum(1 for row in compact.values() if row["micro_source_count"] > 0),
        "lower_threshold_available_mtco2_per_year": round(
            sum(row["lower_threshold_available_mtco2"] for row in compact.values()), 3
        ),
    }
    return compact, summary


def chain_steps_for(record: dict[str, Any]) -> list[dict[str, str]]:
    data_status = record.get("data_status", "")
    is_model = data_status == "model_result" or bool(record.get("screened"))
    lower_count = int(record.get("lower_threshold_source_count") or 0)
    micro_count = int(record.get("micro_source_count") or 0)
    priority = bool(record.get("tier2_priority_city"))
    dac = bool(record.get("dac_fallback_available"))
    threshold = record.get("screening_threshold_gross_mtco2")

    if is_model:
        source_status = "available"
        source_detail = f"{max(int(record.get('screened_source_count') or 1), 1)} full-model point-source package(s) are linked."
    elif lower_count > 0:
        source_status = "available"
        source_detail = f"{lower_count} lower-threshold point source(s) >= {threshold} MtCO2/yr gross emissions are linked."
    elif priority and dac:
        source_status = "partial"
        source_detail = "No qualifying point source is linked after threshold lowering; a DAC fallback chain is assigned for urban completeness."
    elif micro_count > 0:
        source_status = "partial"
        source_detail = f"{micro_count} micro point source(s) are visible below the lower threshold, but aggregation economics remain weak."
    else:
        source_status = "missing"
        source_detail = "No qualifying industrial point source is linked in the current public source package."

    if is_model:
        capture_status = "available"
        capture_detail = "Source-specific capture cost, energy, purity, pressure and impurity assumptions are assigned."
    elif lower_count > 0:
        capture_status = "partial"
        capture_detail = "Generic capture cost and energy assumptions are assigned for screening; source-specific impurities still need audit."
    elif dac:
        capture_status = "available"
        capture_detail = f"DAC module assigned at {record.get('dac_module_mtco2_per_year')} MtCO2/yr; 2060 cost screen is {record.get('dac_cost_2060_usd_t')} USD/tCO2."
    else:
        capture_status = "missing"
        capture_detail = "Needs capture cost, energy, purity, pressure and impurity assumptions."

    if is_model:
        destination_status = "available"
        destination_detail = "Storage/utilization destinations, capacity limits and CO2 acceptance specifications are linked."
        route_status = "available"
        route_detail = "Source-sink distance, transport mode and route-cost assumptions are evaluated."
        policy_status = "available"
        policy_detail = "Product price/capacity, carbon price, carbon tax and credit assumptions are available."
    elif lower_count > 0:
        destination_status = "partial"
        destination_detail = "Regional storage, mineralization, hub or product-market screen is assigned; this is not yet a full LP route."
        route_status = "partial"
        route_detail = "Screening transport cost is assigned using city-center/hub distance logic; route engineering is not yet audited."
        policy_status = "partial"
        policy_detail = "Policy and market values are assigned as screening assumptions and must be replaced with local contracts."
    elif dac:
        destination_status = "partial"
        destination_detail = "DAC fallback assumes access to a storage/mineralization service or hub; local permitting remains unresolved."
        route_status = "partial"
        route_detail = "DAC fallback uses a generic city-to-hub transport/MRV adder; no dedicated pipeline route is implied."
        policy_status = "partial"
        policy_detail = (
            f"DAC is negative-margin under the base credit ({record.get('dac_policy_credit_2060_usd_t')} USD/tCO2); "
            f"it needs about {record.get('dac_required_credit_2060_usd_t')} USD/tCO2 to break even."
        )
    else:
        destination_status = "missing"
        destination_detail = "Needs a linked storage basin, oilfield, mineralization site, chemical/fuel market, hub or port."
        route_status = "missing"
        route_detail = "Needs a source-to-destination route, distance, transport mode and scale-adjusted cost/emissions calculation."
        policy_status = "missing"
        policy_detail = "Needs product market size/prices and carbon-policy assumptions before profitability can be evaluated."

    return [
        {"label": "1. City boundary", "status": "available", "detail": "Prefecture polygon is available and drawn on the map."},
        {"label": "2. Industrial source or DAC fallback", "status": source_status, "detail": source_detail},
        {"label": "3. Capture cost, energy, purity and pressure", "status": capture_status, "detail": capture_detail},
        {"label": "4. Destination and CO2 specification", "status": destination_status, "detail": destination_detail},
        {"label": "5. Transport route and cost", "status": route_status, "detail": route_detail},
        {"label": "6. Market and policy parameters", "status": policy_status, "detail": policy_detail},
    ]


def status_for(record: dict[str, Any]) -> tuple[str, str]:
    if record.get("data_status") == "model_result" or record.get("screened"):
        return "model_result", "Full pathway chain is available in the current optimized model."
    if int(record.get("lower_threshold_source_count") or 0) > 0:
        return (
            "lower_threshold_screen",
            "Lower-threshold industrial point sources are available; profitability is shown as a screening chain, not a full LP optimum.",
        )
    if record.get("tier2_priority_city") and record.get("dac_fallback_available"):
        return (
            "tier2_priority_dac",
            "Priority city with CEADs emissions and a DAC fallback chain; base economics remain negative without stronger durable-removal credit.",
        )
    if record.get("ceads_latest_emissions") is not None:
        return "emissions_only", "City emissions are available, but the full source-capture-destination-transport-market chain is incomplete."
    return "boundary_only", "Boundary available; no CO2 pathway or CEADs record is linked yet."


def add_screening_fields(
    record: dict[str, Any],
    city_id: str,
    lower: dict[str, Any],
    city_names: dict[str, dict[str, str]],
    boundary_lookup: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    out = dict(record)
    if city_id in city_names:
        out.update(city_names[city_id])
    if city_id in KNOWN_ENGLISH_NAMES:
        out["city_name"] = KNOWN_ENGLISH_NAMES[city_id]
        out["city_name_en"] = KNOWN_ENGLISH_NAMES[city_id]

    boundary = boundary_lookup.get(city_id, {})
    if boundary:
        out.setdefault("province_code", boundary.get("province_code"))

    for key, value in lower.items():
        out[key] = value
    out["screening_threshold_gross_mtco2"] = LOWER_THRESHOLD_GROSS_MTCO2
    out["screening_capture_rate"] = CAPTURE_RATE

    is_priority = city_id in PRIORITY_CITIES
    out["tier2_priority_city"] = is_priority
    out["tier2_priority_basis"] = "Core first-/second-tier urban scenario list" if is_priority else ""

    needs_dac = is_priority or (out.get("ceads_latest_emissions") is not None and int(out.get("lower_threshold_source_count") or 0) == 0)
    out["dac_fallback_available"] = bool(needs_dac)
    if needs_dac:
        out["dac_module_mtco2_per_year"] = DAC_MODULE_MTCO2_PER_YEAR
        out["dac_cost_2060_usd_t"] = DAC_COST_2060_USD_T
        out["dac_policy_credit_2060_usd_t"] = DAC_POLICY_CREDIT_2060_USD_T
        out["dac_margin_2060_usd_t"] = round(DAC_POLICY_CREDIT_2060_USD_T - DAC_COST_2060_USD_T, 1)
        out["dac_required_credit_2060_usd_t"] = DAC_COST_2060_USD_T
        out["dac_profit_musd_per_year_2060"] = round(
            (DAC_POLICY_CREDIT_2060_USD_T - DAC_COST_2060_USD_T) * DAC_MODULE_MTCO2_PER_YEAR, 2
        )

    data_status, label = status_for(out)
    out["data_status"] = data_status
    out["data_status_label"] = label
    return out


def main() -> None:
    boundaries, boundary_lookup = load_boundary_index()
    city_names = load_public_city_names()
    ceads = load_ceads()
    base_overlay = load_base_overlay()
    lower_by_city, lower_summary = build_lower_threshold_sources(boundaries)

    all_city_ids = set(base_overlay) | set(ceads) | set(lower_by_city) | set(PRIORITY_CITIES)
    expanded_cities: dict[str, Any] = {}
    delta_cities: dict[str, Any] = {}
    dac_count = 0
    for city_id in sorted(all_city_ids):
        base = overlay_to_object(base_overlay.get(city_id))
        if city_id in ceads:
            for key, value in ceads[city_id].items():
                base.setdefault(key, value)
        lower = lower_by_city.get(
            city_id,
            {
                "lower_threshold_source_count": 0,
                "lower_threshold_available_mtco2": 0.0,
                "micro_source_count": 0,
                "micro_available_mtco2": 0.0,
            },
        )
        expanded = add_screening_fields(base, city_id, lower, city_names, boundary_lookup)
        dac_count += 1 if expanded.get("dac_fallback_available") else 0
        expanded_cities[city_id] = object_to_extended(expanded)
        if (
            int(expanded.get("lower_threshold_source_count") or 0) > 0
            or int(expanded.get("micro_source_count") or 0) > 0
            or expanded.get("tier2_priority_city")
            or expanded.get("dac_fallback_available")
        ):
            delta_cities[city_id] = object_to_delta(expanded)

    overlay = {
        "schema": [
            "ceads_latest_emissions",
            "ceads_latest_year",
            "ceads_peak_emissions",
            "ceads_peak_year",
            "screened",
            "screened_source_count",
            "data_status_code",
            "lower_threshold_source_count",
            "lower_threshold_available_mtco2",
            "micro_source_count",
            "micro_available_mtco2",
            "tier2_priority_city",
            "dac_fallback_available",
            "dac_cost_2060_usd_t",
            "dac_policy_credit_2060_usd_t",
            "dac_margin_2060_usd_t",
            "dac_required_credit_2060_usd_t",
            "dac_module_mtco2_per_year",
        ],
        "expanded_schema_version": 2,
        "screening_assumptions": {
            "source_year": SOURCE_YEAR,
            "lower_threshold_gross_mtco2_per_year": LOWER_THRESHOLD_GROSS_MTCO2,
            "micro_threshold_gross_mtco2_per_year": MICRO_THRESHOLD_GROSS_MTCO2,
            "capture_rate": CAPTURE_RATE,
            "dac_module_mtco2_per_year": DAC_MODULE_MTCO2_PER_YEAR,
            "dac_cost_2060_usd_t": DAC_COST_2060_USD_T,
            "dac_policy_credit_2060_usd_t": DAC_POLICY_CREDIT_2060_USD_T,
            "dac_margin_2060_usd_t": round(DAC_POLICY_CREDIT_2060_USD_T - DAC_COST_2060_USD_T, 1),
        },
        "cities": expanded_cities,
    }

    summary = {
        **lower_summary,
        "expanded_overlay_city_count": len(expanded_cities),
        "expanded_object_city_count": 0,
        "tier2_priority_city_count": len(PRIORITY_CITIES),
        "dac_fallback_city_count": dac_count,
        "dac_cost_2060_usd_t": DAC_COST_2060_USD_T,
        "dac_policy_credit_2060_usd_t": DAC_POLICY_CREDIT_2060_USD_T,
        "dac_margin_2060_usd_t": round(DAC_POLICY_CREDIT_2060_USD_T - DAC_COST_2060_USD_T, 1),
    }

    for output_dir in (PY_OUT, LOCAL_OUT):
        write_json(output_dir / "city_overlay.json", overlay)
        write_json(
            output_dir / "expanded_chain_delta.json",
            {
                "schema": [
                    "data_status_code",
                    "lower_threshold_source_count",
                    "lower_threshold_available_mtco2",
                    "micro_source_count",
                    "micro_available_mtco2",
                    "tier2_priority_city",
                    "dac_fallback_available",
                ],
                "screening_assumptions": overlay["screening_assumptions"],
                "cities": delta_cities,
            },
        )
        write_json(output_dir / "expanded_chain_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
