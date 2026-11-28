"""E10: SAF eligibility sensitivity on the FIXED 2060 LP (post-capture screen + build-rate stock caps).

The archived model admits a fuel as 'SAF' if its model fuel-intensity indicator is <= 280 gCO2e/MJ, which is above
fossil jet (~89 gCO2e/MJ). Here SAF columns are removed if the indicator exceeds stricter thresholds, or if the CO2
source is fossil (DAC-only rule).

Usage (from saf_review/): py -P scripts/exp10_saf_eligibility.py
"""
from __future__ import annotations

import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.optimize import linprog

W = Path(__file__).resolve().parent.parent / "work"
d = pickle.load(open(W / "fixed" / "lp2060" / "lp.pkl", "rb"))
V = pd.DataFrame(d["vars"])
for c in ["lp_margin", "durable", "net_avoided", "saf_mt_per_mtco2", "saf_lca_gco2e_per_mj", "ub"]:
    V[c] = pd.to_numeric(V[c], errors="coerce")
saf = V["is_saf"].astype(int).to_numpy() == 1
print("SAF columns:", int(saf.sum()), "| indicator by source type:")
print(V[saf].groupby("source_type")["saf_lca_gco2e_per_mj"].describe()[["count", "min", "50%", "max"]].round(1).to_string())

rows = []
variants = [("archived <=280 g/MJ", lambda v: np.ones(len(v), bool)),
            ("<=89 g/MJ (fossil jet)", lambda v: (v["saf_lca_gco2e_per_mj"] <= 89).to_numpy()),
            ("<=80 g/MJ (~10% below fossil)", lambda v: (v["saf_lca_gco2e_per_mj"] <= 80.1).to_numpy()),
            ("<=28 g/MJ (~70% below fossil)", lambda v: (v["saf_lca_gco2e_per_mj"] <= 28.2).to_numpy()),
            ("DAC-only CO2 for SAF", lambda v: (v["source_type"] == "dac").to_numpy())]
for name, rule in variants:
    keep = rule(V)
    bounds = [(lo, (0.0 if (saf[j] and not keep[j]) else hi)) for j, (lo, hi) in enumerate(d["bounds"])]
    res = linprog(d["c"], A_ub=d["A"], b_ub=d["b"], bounds=bounds, method="highs")
    x = np.where(res.x > 1e-9, res.x, 0.0)
    rec = {"variant": name, "eligible_saf_columns": int((saf & keep).sum()),
           "saf_product_mt": float(x @ V["saf_mt_per_mtco2"].fillna(0).to_numpy()),
           "saf_co2_mt": float(x[saf].sum()), "managed": float(x.sum()), "durable": float(x @ V["durable"].to_numpy()),
           "profit_busd": float(x @ V["lp_margin"].to_numpy()) / 1000}
    by = pd.Series(x[saf], index=V.index[saf]).groupby(V.loc[saf, "source_type"]).sum()
    rec["saf_co2_by_source"] = {k: round(v, 2) for k, v in by[by > 1e-4].items()}
    rows.append(rec)
    print(rec)
out = W / "fixed" / "E10_saf_eligibility_2060.csv"
pd.DataFrame(rows).to_csv(out, index=False)
print("wrote", out)
