"""Build the headline LP from the FIXED model for a year, verify the fast resource indexing against the original
per-column scan (2060 only), cache it like lp2060_build.py, and print the allocation breakdown.

Usage (from saf_review/): py -P scripts/lp_build_fixed.py 2060 [verify]
"""
from __future__ import annotations

import csv
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linprog

HERE = Path(__file__).resolve().parent
MF = HERE.parent / "model_fixed"
sys.path.insert(0, str(MF / "scripts"))
sys.path.insert(0, str(MF / "src"))
import optimize_and_uncertainty_screen as opt  # noqa: E402
import run_annual_optimistic_proxy_pipeline as P  # noqa: E402

YEAR = int(sys.argv[1]) if len(sys.argv) > 1 else 2060
VERIFY = len(sys.argv) > 2 and sys.argv[2] == "verify"
OUT = HERE.parent / "work" / "fixed" / f"lp{YEAR}"
OUT.mkdir(parents=True, exist_ok=True)
KEEP = ["year", "city_id", "city_name", "source_id", "source_region", "source_type", "destination_id",
        "destination_region", "sink_type", "pathway", "technology_family", "product", "transport_mode", "hub_id",
        "distance_km", "marketable_product_kg_per_tco2", "h2_kg_per_tco2", "h2_price_usd_per_kg",
        "process_electricity_kwh_per_tco2", "total_low_carbon_electricity_kwh_per_tco2",
        "effective_electricity_capacity_factor", "capex_usd_per_tpa_co2", "saf_output_t_per_tco2",
        "product_revenue_usd_per_tco2", "policy_revenue_usd_per_tco2", "capture_cost_usd_per_tco2",
        "spec_cost_usd_per_tco2", "transport_cost_usd_per_tco2", "margin_usd_per_tco2",
        "adjusted_net_avoided_tco2e_per_tco2", "saf_lca_gco2e_per_mj", "saf_certification_pass",
        "avoided_credit_revenue_usd_per_tco2", "durable_credit_revenue_usd_per_tco2"]


def build(records, scenario, sc, dc, prices, cc):
    return opt.build_lp(records, scenario, sc, dc, prices, durable_target_mtco2=None, city_caps=cc,
                        climate_constraint="positive_net_avoided", objective_mode="climate_constrained_profit_max")


def main():
    t0 = time.time()
    with (P.OUT / f"profit_detail_optimistic_proxy_{YEAR}_all_climate.csv").open(newline="", encoding="utf-8-sig") as h:
        records = list(csv.DictReader(h))
    prices = P.price_table()
    scenario = {s.name: s for s in P.STRESS_SCENARIOS}["policy_supported_effort"]
    sc, dc = P.load_capacities(YEAR)
    cc = opt.load_city_emission_caps(YEAR)
    t1 = time.time()
    c, a, b, bounds, variables, meta = build(records, scenario, sc, dc, prices, cc)
    A = a.tocsr()
    print(f"read {time.time()-t0-(time.time()-t1):.1f}s; fast build {time.time()-t1:.1f}s; {A.shape}")
    if VERIFY:
        opt.SLOW_RESOURCE_SCAN = True
        t2 = time.time()
        c2, a2, b2, _, _, _ = build(records, scenario, sc, dc, prices, cc)
        opt.SLOW_RESOURCE_SCAN = False
        A2 = a2.tocsr()
        diff = abs(A - A2).max() if A.nnz or A2.nnz else 0.0
        print(f"slow build {time.time()-t2:.1f}s; max|A_fast-A_slow|={diff}; c equal={np.array_equal(c, c2)}; "
              f"b equal={np.array_equal(b, b2)}; nnz {A.nnz} vs {A2.nnz}")
    t3 = time.time()
    res = linprog(c, A_ub=A, b_ub=b, bounds=bounds, method="highs")
    print(f"solve {time.time()-t3:.1f}s: {res.message}")
    x = np.where(res.x > 1e-9, res.x, 0.0)
    rows = []
    for it in variables:
        r = it["row"]
        d = {k: r.get(k, "") for k in KEEP}
        d.update({"lp_margin": it["margin"], "lp_cost": it["cost"], "ub": it["ub"], "durable": it["durable"],
                  "net_avoided": it["net_avoided_tco2e_per_tco2"], "category": it["category"],
                  "target_product_price": it["target_product_price"], "is_saf": int(opt.saf_route(r)),
                  "electrolyzer_gw_per_mtco2": opt.electrolyzer_gw_per_mtco2(r) + opt.co2_electrolyzer_gw_per_mtco2(r),
                  "capex_busd_per_mtco2": opt.annual_capex_busd_per_mtco2(r),
                  "saf_mt_per_mtco2": opt.saf_product_mt_per_mtco2(r)})
        rows.append(d)
    cons = [{k: m.get(k) for k in ("row_index", "constraint_type", "constraint_key", "unit", "limit")} for m in meta]
    with (OUT / "lp.pkl").open("wb") as h:
        pickle.dump({"c": c, "A": A, "b": b, "bounds": bounds, "vars": rows, "cons": cons, "x_base": x,
                     "ineq_marginals": res.ineqlin.marginals}, h)
    V = pd.DataFrame(rows).assign(x=x)
    for col in ["lp_margin", "durable", "net_avoided", "saf_mt_per_mtco2", "electrolyzer_gw_per_mtco2"]:
        V[col] = pd.to_numeric(V[col])
    tot = {"managed": V.x.sum(), "durable": (V.x * V.durable).sum(), "net_avoided": (V.x * V.net_avoided).sum(),
           "profit_busd": (V.x * V.lp_margin).sum() / 1000, "saf_product": (V.x * V.saf_mt_per_mtco2).sum(),
           "electrolyzer_gw": (V.x * V.electrolyzer_gw_per_mtco2).sum(),
           "dac_share": V.loc[V.source_type == "dac", "x"].sum() / V.x.sum(), "n_cities": V.loc[V.x > 1e-5, "city_name"].nunique(),
           "n_alloc": int((V.x > 1e-5).sum())}
    print({k: round(float(v), 3) for k, v in tot.items()})
    pd.set_option("display.width", 220)
    print(V[V.x > 1e-5].groupby(["source_type", "pathway"]).x.sum().round(2).to_string())
    pi = -np.asarray(res.ineqlin.marginals)
    C = pd.DataFrame(cons)
    C["used"] = (A @ x)[C.row_index]
    C["b"] = b[C.row_index]
    C["pi_musd"] = pi[C.row_index]
    bind = C[(C.b - C.used).abs() <= 1e-6 * np.maximum(1, C.b.abs())]
    print("binding by type:", bind.groupby("constraint_type").size().to_dict())
    print(bind.sort_values("pi_musd", ascending=False).head(12)[["constraint_type", "constraint_key", "used", "b", "pi_musd"]].round(2).to_string())
    V.to_csv(OUT / "variables_with_x.csv", index=False, encoding="utf-8")
    bind.to_csv(OUT / "binding.csv", index=False)


if __name__ == "__main__":
    main()
