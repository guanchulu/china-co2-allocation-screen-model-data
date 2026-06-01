"""Generate only missing annual optimistic-proxy profitability files.

This utility exists because the full annual pipeline can take a long time and
write very large per-year detail tables. It resumes from existing year files
instead of recomputing completed years.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "scripts"
SRC = ROOT / "src"
for path in (SCRIPT_DIR, SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from co2alloc.cli import _apply_policy_source  # noqa: E402
from co2alloc.hourly import load_hourly_profiles  # noqa: E402
from co2alloc.learning import load_learning_rows  # noqa: E402
from co2alloc.profitability import city_profit_recommendations, profit_scan  # noqa: E402
from co2alloc.spatial import generate_spatial_candidates, load_destinations, load_hubs, load_sources, load_transport_modes  # noqa: E402
from run_annual_optimistic_proxy_pipeline import (  # noqa: E402
    DATA,
    INCLUDE_ALL_LCA,
    INPUT_DIR,
    LEARNING,
    OUT,
    YEARS,
    add_meta,
    augment_record,
    effort_rows,
    f,
    load_assumptions,
    read_csv,
    write_csv,
)
from run_china2060_optimistic_profitability import SOURCE_JOIN, optimistic_destinations, scenario_for_effort  # noqa: E402
from temporal_scenario import scale_destinations_for_year, scale_sources_for_year, scale_transport_modes_for_year  # noqa: E402


CHINA_OUT = ROOT / "output" / "china2060_optimistic_profitability"


def year_complete(year: int) -> bool:
    all_path = OUT / f"profit_detail_optimistic_proxy_{year}_all_climate.csv"
    net_path = OUT / f"profit_detail_optimistic_proxy_{year}_net_positive.csv"
    return all_path.exists() and net_path.exists() and all_path.stat().st_size > 1024 and net_path.stat().st_size > 1024


def generate_year(year: int, force: bool = False) -> dict[str, int]:
    if year_complete(year) and not force:
        return {"year": year, "generated": 0, "candidate_count": -1, "net_positive_count": -1}

    efforts = effort_rows()
    effort = efforts[year]
    base = scenario_for_effort(effort).with_updates(min_net_avoided_kgco2e_per_tco2=INCLUDE_ALL_LCA)

    sources = scale_sources_for_year(load_sources(INPUT_DIR / "spatial_sources_real.csv"), year)
    base_destinations = load_destinations(INPUT_DIR / "spatial_destinations_real.csv")
    destinations_path = DATA / f"spatial_destinations_optimistic_proxy_{year}.csv"
    if destinations_path.exists():
        destinations = load_destinations(destinations_path)
    else:
        destinations = scale_destinations_for_year(optimistic_destinations(base_destinations, effort), year)
    destinations = _apply_policy_source(destinations, base, "cli")

    modes = scale_transport_modes_for_year(load_transport_modes(DATA / "transport_modes.csv"), year)
    hubs = load_hubs(INPUT_DIR / "hubs_real.csv")
    hourly_path = DATA / f"hourly_energy_profiles_optimistic_proxy_{year}.csv"
    hourly = load_hourly_profiles(hourly_path if hourly_path.exists() else INPUT_DIR / "hourly_energy_profiles_real.csv")
    learning = load_learning_rows(LEARNING)
    assumptions = load_assumptions()

    candidates = generate_spatial_candidates(
        sources,
        destinations,
        modes,
        base=base,
        max_distance_km=1500.0,
        hubs=hubs,
        hourly_profiles=hourly,
        learning_rows=learning,
        technology_year=year,
    )
    records = [
        augment_record(row, year)
        for row in profit_scan(candidates, assumptions=assumptions, year=year, target_market="china", price_case="high")
    ]
    net_positive = [row for row in records if f(row.get("adjusted_net_avoided_tco2e_per_tco2")) > 0.0]

    write_csv(OUT / f"profit_detail_optimistic_proxy_{year}_all_climate.csv", records)
    write_csv(OUT / f"profit_detail_optimistic_proxy_{year}_net_positive.csv", net_positive)
    write_csv(CHINA_OUT / f"china2060_{year}_profit_detail.csv", records)
    write_csv(CHINA_OUT / f"china2060_{year}_city_recommendations.csv", [add_meta({"year": year, **row}) for row in city_profit_recommendations(records)])
    return {"year": year, "generated": 1, "candidate_count": len(records), "net_positive_count": len(net_positive)}


def parse_years(raw: str | None) -> list[int]:
    if not raw:
        return [year for year in YEARS if not year_complete(year)]
    years: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            left, right = part.split("-", 1)
            years.extend(range(int(left), int(right) + 1))
        else:
            years.append(int(part))
    return sorted(set(year for year in years if year in YEARS))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--years", default=None, help="Comma-separated years or ranges, e.g. 2044,2046-2049.")
    parser.add_argument("--force", action="store_true", help="Regenerate years even if outputs already exist.")
    args = parser.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    CHINA_OUT.mkdir(parents=True, exist_ok=True)
    status = []
    for year in parse_years(args.years):
        result = generate_year(year, force=args.force)
        status.append(result)
        action = "generated" if result["generated"] else "skipped"
        print(f"{year}: {action}; candidates={result['candidate_count']}; net_positive={result['net_positive_count']}")
    if status:
        tag = f"{status[0]['year']}_{status[-1]['year']}"
    else:
        tag = "none"
    write_csv(OUT / f"missing_annual_generation_status_{tag}.csv", status)


if __name__ == "__main__":
    main()
