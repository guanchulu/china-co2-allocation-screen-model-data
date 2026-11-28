"""E7f: stochastic re-optimization of the FIXED 2060 LP (post-capture screen, build-rate stock caps).

Usage (from saf_review/): py -P scripts/exp7f_mc.py [N] [workers]
"""
from __future__ import annotations

import math
import pickle
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linprog
from scipy.stats import qmc, spearmanr

HERE = Path(__file__).resolve().parent
W = HERE.parent / "work"
RAMP_SUM_20Y = 13.36  # sum of ramp(2041..2060): converts a per-year build rate into the 2060 stock cap

PARAMS = [
    ("ely_build_gw_per_region_yr", 0.5, 10.0, "log"),
    ("capital_build_busd_per_region_yr", 5.0, 100.0, "log"),
    ("mrv_cap_mt_per_region", 25.0, 150.0, "log"),
    ("storage_pressure_mult", 0.5, 2.0, "lin"),
    ("storage_wells_dest_mult", 0.5, 2.0, "lin"),
    ("saf_infra_mult", 1.0, 10.0, "log"),
    ("h2_supply_mult", 0.5, 2.0, "lin"),
    ("product_price_level", 0.0, 1.0, "lin"),
    ("saf_price_usd_per_kg", 1.5, 10.3, "lin"),
    ("policy_mult", 0.0, 1.25, "lin"),
    ("h2_price_mult", 0.6, 2.0, "lin"),
    ("chem_market_mult", 0.1, 1.0, "lin"),
]
H2_KG = {"co2_h2_ft_saf": 165.0, "co2_methanol_to_jet_saf": 178.0, "co2_to_methanol": 140.0,
         "co2_to_methane": 185.0, "rwgs_to_co": 45.0}
G = {}


def _init():
    d = pickle.load(open(W / "fixed" / "lp2060" / "lp.pkl", "rb"))
    V = pd.DataFrame(d["vars"])
    num = ["lp_margin", "durable", "net_avoided", "saf_mt_per_mtco2", "h2_kg_per_tco2", "h2_price_usd_per_kg",
           "marketable_product_kg_per_tco2", "policy_revenue_usd_per_tco2", "target_product_price"]
    for c in num:
        V[c] = pd.to_numeric(V[c], errors="coerce").fillna(0.0)
    C = pd.DataFrame(d["cons"])
    prices = pd.read_csv(HERE.parent / "model_fixed" / "data" / "product_prices_optimistic_proxy.csv")
    p60 = prices[prices["year"] == 2060].set_index("product")
    prod = V["product"].to_numpy()

    def col(name):
        return np.array([p60.at[p, name] if (p in p60.index and p != "none") else 0.0 for p in prod])

    chem_products = set(V.loc[V["category"] == "chemicals", "product"]) - {"none"}
    rows = {t: C.loc[C["constraint_type"] == t, "row_index"].to_numpy(int) for t in C["constraint_type"].unique()}
    storage_dest = C.loc[(C["constraint_type"] == "destination_capacity") & C["constraint_key"].astype(str).str.startswith(("STORAGE_", "EOR_")), "row_index"].to_numpy(int)
    G.update(dict(
        c0=d["c"], A=d["A"], b0=d["b"], bounds=d["bounds"], V=V, rows=rows, storage_dest=storage_dest,
        saf=(V["is_saf"].astype(int).to_numpy() == 1), is_prod=(prod != "none"),
        mk=V["marketable_product_kg_per_tco2"].to_numpy(), tgt=V["target_product_price"].to_numpy(),
        plow=col("price_low_usd_per_kg"), pbase=col("price_base_usd_per_kg"), phigh=col("price_high_usd_per_kg"),
        pol=V["policy_revenue_usd_per_tco2"].to_numpy(), m0=V["lp_margin"].to_numpy(),
        h2k=np.array([H2_KG.get(p, 0.0) for p in V["pathway"]]), h2p=V["h2_price_usd_per_kg"].to_numpy(),
        chem_rows=C.loc[(C["constraint_type"] == "product_market_capacity") & C["constraint_key"].isin(chem_products), "row_index"].to_numpy(int),
        key=(V["city_name"].astype(str) + "|" + V["source_type"].astype(str) + "|" + V["pathway"].astype(str)).to_numpy(),
    ))


def _margins(p):
    g = G
    u = p["product_price_level"]
    newp = np.where(u <= 0.5, g["plow"] + (g["pbase"] - g["plow"]) * (u / 0.5),
                    g["pbase"] + (g["phigh"] - g["pbase"]) * ((u - 0.5) / 0.5))
    newp = np.where(g["saf"], p["saf_price_usd_per_kg"], newp)
    m = g["m0"] + np.where(g["is_prod"], (newp - g["tgt"]) * g["mk"], 0.0)
    m = m + (p["policy_mult"] - 1.0) * g["pol"]
    return m - g["h2k"] * g["h2p"] * (p["h2_price_mult"] - 1.0)


def _one(args):
    i, p = args
    g = G
    b = g["b0"].copy()
    R = g["rows"]
    b[R["regional_electrolyzer_installed_capacity"]] = p["ely_build_gw_per_region_yr"] * RAMP_SUM_20Y
    b[R["regional_capital_stock"]] = p["capital_build_busd_per_region_yr"] * RAMP_SUM_20Y
    b[R["regional_mrv_capacity"]] = p["mrv_cap_mt_per_region"]
    b[R["storage_pressure_risk_budget"]] *= p["storage_pressure_mult"]
    b[R["storage_well_drilling_capacity"]] *= p["storage_wells_dest_mult"]
    b[R["storage_basin_annual_injection"]] *= p["storage_wells_dest_mult"]
    b[g["storage_dest"]] *= p["storage_wells_dest_mult"]
    for t in ("saf_certified_offtake_capacity", "saf_refinery_integration_capacity"):
        b[R[t]] *= p["saf_infra_mult"]
    b[R["regional_green_h2_supply"]] *= p["h2_supply_mult"]
    b[g["chem_rows"]] *= p["chem_market_mult"]
    bounds = g["bounds"]
    if p["storage_wells_dest_mult"] > 1.0:  # destination caps are also embedded in column upper bounds
        st = (g["V"]["category"].to_numpy() == "geological_storage")
        bounds = [(lo, hi * p["storage_wells_dest_mult"] if st[j] else hi) for j, (lo, hi) in enumerate(bounds)]
    m = _margins(p)
    res = linprog(-m, A_ub=g["A"], b_ub=b, bounds=bounds, method="highs")
    out = {"run": i, **p, "ok": int(res.success)}
    if not res.success:
        return out, None
    x = np.where(res.x > 1e-9, res.x, 0.0)
    V = g["V"]
    out.update({"managed_mt": x.sum(), "durable_mt": float(x @ V["durable"].to_numpy()),
                "net_avoided_mt": float(x @ V["net_avoided"].to_numpy()), "profit_busd": float(x @ m) / 1000,
                "saf_product_mt": float(x @ V["saf_mt_per_mtco2"].to_numpy()),
                "dac_mt": float(x[(V["source_type"] == "dac").to_numpy()].sum()),
                "storage_mt": float(x[(V["category"] == "geological_storage").to_numpy()].sum()),
                "chemicals_mt": float(x[(V["category"] == "chemicals").to_numpy()].sum()),
                "mineral_mt": float(x[(V["category"] == "mineral_products").to_numpy()].sum())})
    flows = pd.Series(x, index=g["key"]).groupby(level=0).sum()
    return out, flows[flows > 1e-3].to_dict()


def eta2(xv, yv, bins=20):
    if np.var(yv) <= 1e-12:
        return 0.0
    q = np.quantile(xv, np.linspace(0, 1, bins + 1))
    idx = np.clip(np.searchsorted(q, xv, side="right") - 1, 0, bins - 1)
    means = pd.Series(yv).groupby(idx).mean()
    counts = pd.Series(yv).groupby(idx).size()
    return float(((means - yv.mean()) ** 2 * counts).sum() / counts.sum() / yv.var())


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    out_dir = W / "fixed" / "exp7f"
    out_dir.mkdir(parents=True, exist_ok=True)
    lhs = qmc.LatinHypercube(d=len(PARAMS), seed=20261118).random(n)
    ps = [{nm: float(math.exp(math.log(lo) + u * (math.log(hi) - math.log(lo))) if sc == "log" else lo + u * (hi - lo))
           for (nm, lo, hi, sc), u in zip(PARAMS, row)} for row in lhs]
    t0 = time.time()
    with Pool(workers, initializer=_init) as pool:
        res = pool.map(_one, list(enumerate(ps)), chunksize=4)
    print(f"{n} LPs in {time.time()-t0:.0f}s")
    runs = pd.DataFrame([r for r, _ in res])
    runs.to_csv(out_dir / "mc_runs.csv", index=False)
    flows = pd.DataFrame([f or {} for _, f in res]).fillna(0.0)
    ok = runs[runs["ok"] == 1]
    outs = ["managed_mt", "durable_mt", "net_avoided_mt", "profit_busd", "saf_product_mt", "dac_mt", "storage_mt",
            "chemicals_mt", "mineral_mt"]
    print(f"feasible {len(ok)}/{len(runs)}")
    print(ok[outs].describe(percentiles=[0.05, 0.5, 0.95]).T[["5%", "50%", "95%"]].round(2).to_string())
    S = pd.DataFrame([{"output": o, "parameter": nm, "eta2": eta2(ok[nm].to_numpy(), ok[o].to_numpy()),
                       "spearman": spearmanr(ok[nm], ok[o]).statistic} for o in outs for nm, *_ in PARAMS])
    S.to_csv(out_dir / "mc_sensitivity.csv", index=False)
    print(S.pivot(index="parameter", columns="output", values="eta2").loc[[p[0] for p in PARAMS]].round(2).to_string())
    fr = pd.DataFrame({"p_selected": (flows.loc[ok.index] > 0.05).mean(), "mean_mt": flows.loc[ok.index].mean()})
    fr.sort_values("mean_mt", ascending=False).to_csv(out_dir / "mc_chain_frequency.csv")
    print(fr.sort_values("mean_mt", ascending=False).head(25).round(3).to_string())


if __name__ == "__main__":
    main()
