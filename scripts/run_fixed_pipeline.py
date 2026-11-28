"""Regenerate the annual optimistic-proxy profit scans and LP suite with the FIXED model copy (model_fixed/).

Fixes (see fixes_20261118.patch):
  F1  purity/impurity screen and specification costs use the captured product stream (spatial.captured_stream);
  F2  electrolyser and capital limits are cumulative build-rate limits on installed stock; CO2 electrolysers count
      against the stack budget; shadow prices reported in MUSD/unit and USD/unit.

Usage (from saf_review/):
  py -P scripts/run_fixed_pipeline.py scan 2060            # one year, for timing/validation
  py -P scripts/run_fixed_pipeline.py scan all 6           # all years with 6 worker processes
  py -P scripts/run_fixed_pipeline.py lp                   # full LP/frontier suite (all scenarios, targets)
  py -P scripts/run_fixed_pipeline.py headline 2060        # headline LP only for given year(s)
"""
from __future__ import annotations

import sys
import time
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
MF = HERE.parent / "model_fixed"
sys.path.insert(0, str(MF / "scripts"))
sys.path.insert(0, str(MF / "src"))

_P = None
_COMMON = {}


def _init():
    global _P
    import run_annual_optimistic_proxy_pipeline as P
    _P = P
    _COMMON.update(
        efforts=P.effort_rows(),
        sources=P.load_sources(P.INPUT_DIR / "spatial_sources_real.csv"),
        base_destinations=P.load_destinations(P.INPUT_DIR / "spatial_destinations_real.csv"),
        modes=P.load_transport_modes(P.DATA / "transport_modes.csv"),
        hubs=P.load_hubs(P.INPUT_DIR / "hubs_real.csv"),
        learning=P.load_learning_rows(P.LEARNING),
        assumptions=P.load_assumptions(),
    )


def scan_year(year: int) -> dict:
    P, C = _P, _COMMON
    t0 = time.time()
    effort = C["efforts"][year]
    base = P.scenario_for_effort(effort).with_updates(min_net_avoided_kgco2e_per_tco2=P.INCLUDE_ALL_LCA)
    year_sources = P.scale_sources_for_year(C["sources"], year)
    destinations_path = P.DATA / f"spatial_destinations_optimistic_proxy_{year}.csv"
    hourly_path = P.DATA / f"hourly_energy_profiles_optimistic_proxy_{year}.csv"
    if destinations_path.exists():
        destinations = P.load_destinations(destinations_path)
    else:
        destinations = P.optimistic_destinations(C["base_destinations"], effort)
        destinations = P.scale_destinations_for_year(destinations, year)
    destinations = P._apply_policy_source(destinations, base, "cli")
    year_modes = P.scale_transport_modes_for_year(C["modes"], year)
    hourly = P.load_hourly_profiles(hourly_path if hourly_path.exists() else P.INPUT_DIR / "hourly_energy_profiles_real.csv")
    candidates = P.generate_spatial_candidates(
        year_sources, destinations, year_modes, base=base, max_distance_km=1500.0, hubs=C["hubs"],
        hourly_profiles=hourly, learning_rows=C["learning"], technology_year=year)
    records = [P.augment_record(row, year)
               for row in P.profit_scan(candidates, assumptions=C["assumptions"], year=year, target_market="china", price_case="high")]
    P.write_csv(P.OUT / f"profit_detail_optimistic_proxy_{year}_all_climate.csv", records)
    n_pass = sum(1 for r in records if str(r.get("impurity_hard_screen_pass")) in ("1", "1.0", "True"))
    return {"year": year, "records": len(records), "impurity_pass": n_pass, "seconds": round(time.time() - t0, 1)}


def headline(years: list[int]) -> None:
    import csv
    import optimize_and_uncertainty_screen as opt
    import run_annual_optimistic_proxy_pipeline as P
    prices = P.price_table()
    scen = {s.name: s for s in P.STRESS_SCENARIOS}["policy_supported_effort"]
    for y in years:
        t0 = time.time()
        with (P.OUT / f"profit_detail_optimistic_proxy_{y}_all_climate.csv").open(newline="", encoding="utf-8-sig") as h:
            records = list(csv.DictReader(h))
        sc, dc = P.load_capacities(y)
        summary, rows = opt.solve_lp(y, scen, records, sc, dc, prices, climate_constraint="positive_net_avoided")
        keys = ["variable_count", "allocated_mtco2_per_year", "durable_allocated_mtco2_per_year",
                "net_avoided_allocated_mtco2e_per_year", "profit_busd_per_year", "binding_resource_constraint_count"]
        print(y, {k: summary[k] for k in keys}, f"{time.time()-t0:.1f}s", flush=True)


def main():
    mode = sys.argv[1]
    if mode == "scan":
        years = list(range(2030, 2061)) if sys.argv[2] == "all" else [int(v) for v in sys.argv[2].split(",")]
        workers = int(sys.argv[3]) if len(sys.argv) > 3 else 1
        t0 = time.time()
        if workers == 1:
            _init()
            out = [scan_year(y) for y in years]
        else:
            with Pool(workers, initializer=_init) as pool:
                out = pool.map(scan_year, years, chunksize=1)
        for o in out:
            print(o, flush=True)
        print(f"scan done in {time.time()-t0:.0f}s")
    elif mode == "headline":
        headline([int(v) for v in sys.argv[2].split(",")])
    elif mode == "lp":
        import run_annual_optimistic_proxy_pipeline as P
        t0 = time.time()
        P.run_lp_and_frontier()
        print(f"LP suite done in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
