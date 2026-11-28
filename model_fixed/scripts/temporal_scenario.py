"""Shared 2030-2060 temporal multipliers for China CO2 allocation runs.

The model starts from a screened current source-sink network. This module
converts that static network into year-specific source availability, capture
performance, transport cost, destination capacity, and city-emission caps.
Values are scenario multipliers, not forecasts.
"""

from __future__ import annotations

import csv
import math
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TEMPORAL_DYNAMICS = DATA / "china2060_temporal_dynamics.csv"


def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


@lru_cache(maxsize=1)
def temporal_rows() -> list[dict[str, str]]:
    with TEMPORAL_DYNAMICS.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


@lru_cache(maxsize=None)
def temporal_factor(kind: str, key: str, year: int, default: float = 1.0) -> float:
    rows = temporal_rows()
    kind_n = _norm(kind)
    key_n = _norm(key)
    exact: list[tuple[int, float]] = []
    fallback: list[tuple[int, float]] = []
    for row in rows:
        if _norm(row.get("kind")) != kind_n:
            continue
        row_year = int(float(row["year"]))
        multiplier = float(row["multiplier"])
        row_key = _norm(row.get("key"))
        if row_key == key_n:
            exact.append((row_year, multiplier))
        elif row_key == "default":
            fallback.append((row_year, multiplier))
    series = sorted(exact or fallback)
    if not series:
        return default
    for row_year, multiplier in series:
        if row_year == year:
            return multiplier
    if year <= series[0][0]:
        return series[0][1]
    if year >= series[-1][0]:
        return series[-1][1]
    for (y0, f0), (y1, f1) in zip(series, series[1:]):
        if y0 <= year <= y1:
            frac = (year - y0) / (y1 - y0)
            return f0 + frac * (f1 - f0)
    return default


def source_capacity_factor(source_type: str, year: int) -> float:
    return temporal_factor("source_type", source_type, year, default=1.0)


def destination_capacity_factor(sink_type: str, year: int) -> float:
    return temporal_factor("destination_sink_type", sink_type, year, default=1.0)


def capture_cost_factor(source_type: str, year: int) -> float:
    return temporal_factor("capture_cost", source_type, year, default=1.0)


def capture_energy_factor(source_type: str, year: int) -> float:
    return temporal_factor("capture_energy", source_type, year, default=1.0)


def capture_process_emissions_factor(source_type: str, year: int) -> float:
    return temporal_factor("capture_process_emissions", source_type, year, default=1.0)


def transport_cost_factor(year: int) -> float:
    return temporal_factor("transport_cost", "default", year, default=1.0)


def city_non_dac_cap_factor(year: int) -> float:
    return temporal_factor("city_non_dac_cap", "default", year, default=1.0)


def national_reference_emissions_factor(year: int) -> float:
    return temporal_factor("national_gross_emissions_reference", "all", year, default=1.0)


def scale_sources_for_year(sources: Iterable[Any], year: int) -> list[Any]:
    scaled = []
    for source in sources:
        source_type = getattr(source, "source_type", "")
        cap_factor = source_capacity_factor(source_type, year)
        cost_factor = capture_cost_factor(source_type, year)
        energy_factor = capture_energy_factor(source_type, year)
        emissions_factor = capture_process_emissions_factor(source_type, year)
        scaled.append(
            replace(
                source,
                co2_available_mtpa=max(0.0, float(source.co2_available_mtpa) * cap_factor),
                capture_cost_usd_per_tco2=max(0.0, float(source.capture_cost_usd_per_tco2) * cost_factor),
                capture_energy_kwh_per_tco2=max(0.0, float(source.capture_energy_kwh_per_tco2) * energy_factor),
                capture_emissions_kgco2e_per_tco2=max(
                    0.0,
                    float(source.capture_emissions_kgco2e_per_tco2) * emissions_factor,
                ),
            )
        )
    return scaled


def scale_destinations_for_year(destinations: Iterable[Any], year: int) -> list[Any]:
    scaled = []
    for destination in destinations:
        factor = destination_capacity_factor(getattr(destination, "sink_type", ""), year)
        scaled.append(
            replace(
                destination,
                capacity_mtco2_per_year=max(0.0, float(destination.capacity_mtco2_per_year) * factor),
            )
        )
    return scaled


def scale_transport_modes_for_year(modes: Iterable[Any], year: int) -> list[Any]:
    factor = transport_cost_factor(year)
    return [
        replace(
            mode,
            fixed_cost_usd_per_tco2=max(0.0, float(mode.fixed_cost_usd_per_tco2) * factor),
            cost_usd_per_tkm=max(0.0, float(mode.cost_usd_per_tkm) * factor),
        )
        for mode in modes
    ]


def scale_source_cap_map(source_caps: dict[str, float], source_types: dict[str, str], year: int) -> dict[str, float]:
    return {
        source_id: max(0.0, cap * source_capacity_factor(source_types.get(source_id, ""), year))
        for source_id, cap in source_caps.items()
    }


def scale_destination_cap_map(dest_caps: dict[str, float], sink_types: dict[str, str], year: int) -> dict[str, float]:
    return {
        dest_id: max(0.0, cap * destination_capacity_factor(sink_types.get(dest_id, ""), year))
        for dest_id, cap in dest_caps.items()
    }


def source_capacity_summary_rows(sources: Iterable[Any], year: int) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, float]] = {}
    for source in sources:
        source_type = str(getattr(source, "source_type", "unknown"))
        base = float(source.co2_available_mtpa)
        factor = source_capacity_factor(source_type, year)
        row = grouped.setdefault(source_type, {"source_count": 0, "base_mtco2_per_year": 0.0, "scaled_mtco2_per_year": 0.0})
        row["source_count"] += 1
        row["base_mtco2_per_year"] += base
        row["scaled_mtco2_per_year"] += base * factor
    return [
        {
            "year": year,
            "source_type": source_type,
            "source_count": int(values["source_count"]),
            "base_mtco2_per_year": values["base_mtco2_per_year"],
            "temporal_multiplier": (
                values["scaled_mtco2_per_year"] / values["base_mtco2_per_year"]
                if values["base_mtco2_per_year"] > 0
                else math.nan
            ),
            "scaled_mtco2_per_year": values["scaled_mtco2_per_year"],
        }
        for source_type, values in sorted(grouped.items())
    ]


def destination_capacity_summary_rows(destinations: Iterable[Any], year: int) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, float]] = {}
    for destination in destinations:
        sink_type = str(getattr(destination, "sink_type", "unknown"))
        base = float(destination.capacity_mtco2_per_year)
        factor = destination_capacity_factor(sink_type, year)
        row = grouped.setdefault(sink_type, {"destination_count": 0, "base_mtco2_per_year": 0.0, "scaled_mtco2_per_year": 0.0})
        row["destination_count"] += 1
        row["base_mtco2_per_year"] += base
        row["scaled_mtco2_per_year"] += base * factor
    return [
        {
            "year": year,
            "sink_type": sink_type,
            "destination_count": int(values["destination_count"]),
            "base_mtco2_per_year": values["base_mtco2_per_year"],
            "temporal_multiplier": (
                values["scaled_mtco2_per_year"] / values["base_mtco2_per_year"]
                if values["base_mtco2_per_year"] > 0
                else math.nan
            ),
            "scaled_mtco2_per_year": values["scaled_mtco2_per_year"],
        }
        for sink_type, values in sorted(grouped.items())
    ]
