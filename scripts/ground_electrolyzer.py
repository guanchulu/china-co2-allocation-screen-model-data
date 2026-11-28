"""Ground electrolyser and green-H2 limits of the FIXED 2060 LP with verified provincial policy data, then re-solve.

Inputs : work/llm_claude/policy_verified.csv (verified == True only)
Method :
  * Only renewable-H2 production capacity and electrolyser capacity items are used (total/grey hydrogen is not).
  * Convert to electrolyser GW with the model's 52 kWh/kg and capacity factor CF (default 0.45, the model's FT/MTJ value).
  * Target-implied build rate r_p = latest official target (GW) / (target year - 2021); same-year duplicates -> most
    recently issued document; ranges -> midpoint.
  * Realization ratio rho_p = realized capacity / target for the same effective year (a value reported 'as of' Jan-Jun
    counts for the previous year-end); national rho = median over provinces with a match.
  * 2060 installed-stock cap = r_p x 20 yr (asset life), optionally x rho; green-H2 supply cap = output of that stock at CF.
  * Provinces without a verified renewable-H2 target keep the placeholders.

Usage (from saf_review/work): py -P ../scripts/ground_electrolyzer.py [CF]
"""
from __future__ import annotations

import pickle
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linprog

W = Path(__file__).resolve().parent.parent / "work"
CF = float(sys.argv[1]) if len(sys.argv) > 1 else 0.45
KWH_PER_KG = 52.0
LIFE = 20
PROV_EN = {"内蒙古": "Inner Mongolia", "新疆": "Xinjiang", "甘肃": "Gansu", "青海": "Qinghai", "宁夏": "Ningxia",
           "吉林": "Jilin", "陕西": "Shaanxi", "河北": "Hebei", "山东": "Shandong", "广东": "Guangdong", "上海": "Shanghai",
           "江苏": "Jiangsu", "辽宁": "Liaoning", "四川": "Sichuan"}


def gw_from_tpy(t):
    return t * 1000.0 * KWH_PER_KG / (8760.0 * CF) / 1e6


def h2_mt_from_gw(gw):
    return gw * 1e6 * 8760.0 * CF / KWH_PER_KG / 1e9


def to_gw(v, unit):
    u = str(unit).replace(" ", "")
    v = float(v)
    if "万吨" in u:
        return gw_from_tpy(v * 1e4)
    if "吨" in u:
        return gw_from_tpy(v * (365.0 if "天" in u else 1.0))
    if "万千瓦" in u:
        return v * 0.01
    if re.search(r"(?i)\bgw|吉瓦", u):
        return v
    if re.search(r"(?i)mw|兆瓦", u):
        return v / 1000.0
    return np.nan


def eff_year(s, kind):
    m = re.search(r"(20\d\d)(?:-(\d\d))?", str(s))
    if not m:
        return np.nan
    y = int(m.group(1))
    if kind == "realized" and m.group(2) and int(m.group(2)) <= 6:
        return y - 1
    return y


def main():
    P = pd.read_csv(W / "llm_claude" / "policy_verified.csv")
    P = P[(P["verified"] == True) & P["metric"].isin(["renewable_h2_production_capacity", "electrolyzer_capacity"])].copy()  # noqa: E712
    P["mid"] = np.where(P["value_high"].notna(), (P["value"] + P["value_high"].fillna(0)) / 2, P["value"])
    P["gw"] = [to_gw(v, u) for v, u in zip(P["mid"], P["unit"])]
    P["eyear"] = [eff_year(y, k) for y, k in zip(P["target_year"], P["kind"])]
    rows = []
    for prov, g in P.groupby("province"):
        tg = g[(g["kind"] == "target") & g["eyear"].notna() & g["gw"].notna()].sort_values(["eyear", "issue_date"])
        rz = g[(g["kind"] == "realized") & g["eyear"].notna() & g["gw"].notna()].sort_values(["eyear", "gw"])
        rec = {"province": prov, "region": PROV_EN.get(prov, prov)}
        if len(tg):
            t = tg.iloc[-1]
            rec.update(target_year=int(t["eyear"]), target_gw=float(t["gw"]), target_wt=float(t["mid"]) if "万吨" in str(t["unit"]) else np.nan,
                       rate_gw_yr=float(t["gw"]) / (int(t["eyear"]) - 2021))
        if len(rz):
            r = rz.iloc[-1]
            rec.update(realized_eyear=int(r["eyear"]), realized_gw=float(r["gw"]))
            for _, rr in rz.sort_values(["eyear", "gw"], ascending=[False, False]).iterrows():
                same = tg[tg["eyear"] == rr["eyear"]]
                if len(same):
                    rec["rho"] = float(rr["gw"]) / float(same.iloc[-1]["gw"])
                    rec["rho_year"] = int(rr["eyear"])
                    break
        rows.append(rec)
    T = pd.DataFrame(rows)
    rho_nat = float(T["rho"].median()) if "rho" in T and T["rho"].notna().any() else np.nan
    pd.set_option("display.width", 220)
    print(f"CF={CF}; national median realization ratio = {rho_nat:.2f} (n={int(T['rho'].notna().sum())})")
    T["cap_2060_gw_policy"] = T["rate_gw_yr"] * LIFE
    T["cap_2060_gw_policy_x_rho"] = T["cap_2060_gw_policy"] * rho_nat
    T["h2_2060_mt_policy"] = T["cap_2060_gw_policy"].map(h2_mt_from_gw)
    T["h2_2060_mt_policy_x_rho"] = T["cap_2060_gw_policy_x_rho"].map(h2_mt_from_gw)
    print(T.round(3).to_string())
    T.to_csv(W / "llm_claude" / "grounded_province_rates.csv", index=False, encoding="utf-8")

    d = pickle.load(open(W / "fixed" / "lp2060" / "lp.pkl", "rb"))
    V = pd.DataFrame(d["vars"])
    for c in ["lp_margin", "durable", "net_avoided", "saf_mt_per_mtco2", "electrolyzer_gw_per_mtco2"]:
        V[c] = pd.to_numeric(V[c], errors="coerce").fillna(0)
    C = pd.DataFrame(d["cons"])
    print("placeholder 2060 caps in LP for grounded regions:")
    for reg in T.dropna(subset=["rate_gw_yr"])["region"]:
        sub = C[C["constraint_key"] == reg]
        e = sub[sub["constraint_type"] == "regional_electrolyzer_installed_capacity"]["row_index"]
        h = sub[sub["constraint_type"] == "regional_green_h2_supply"]["row_index"]
        print(f"  {reg}: electrolyser {d['b'][e.to_numpy(int)].round(1).tolist()} GW; green H2 {d['b'][h.to_numpy(int)].round(2).tolist()} Mt")
    results = []
    for case, col in [("placeholder (fixed model)", None), ("policy-target trend", "cap_2060_gw_policy"),
                      (f"policy trend x realization ({rho_nat:.2f})", "cap_2060_gw_policy_x_rho")]:
        b = d["b"].copy()
        if col:
            for r in T.dropna(subset=[col]).itertuples():
                gw = getattr(r, col)
                for ctype, val in (("regional_electrolyzer_installed_capacity", gw), ("regional_green_h2_supply", h2_mt_from_gw(gw))):
                    idx = C[(C["constraint_type"] == ctype) & (C["constraint_key"] == r.region)]["row_index"].to_numpy(int)
                    b[idx] = val
        res = linprog(d["c"], A_ub=d["A"], b_ub=b, bounds=d["bounds"], method="highs")
        x = np.where(res.x > 1e-9, res.x, 0.0)
        cat = pd.Series(x).groupby(V["category"]).sum()
        results.append({"case": case, "managed": x.sum(), "durable": float(x @ V["durable"]),
                        "profit_busd": float(x @ V["lp_margin"]) / 1000, "saf_product": float(x @ V["saf_mt_per_mtco2"]),
                        "electrolyzer_gw": float(x @ V["electrolyzer_gw_per_mtco2"]),
                        **{f"cat_{k}": v for k, v in cat.items()}})
    R = pd.DataFrame(results)
    print(R.round(2).to_string())
    R.to_csv(W / "llm_claude" / "grounded_2060_results.csv", index=False)


if __name__ == "__main__":
    main()
