"""Verify numerical records shipped with the article, optionally including new local reruns."""
from pathlib import Path
import argparse,csv,math,hashlib
ROOT=Path(__file__).resolve().parent
def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def check(a,b):assert math.isclose(float(a),float(b),abs_tol=1e-6,rel_tol=2e-9),(a,b)
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while block:=f.read(4<<20):h.update(block)
    return h.hexdigest()
def run(replayed=False,hashes=False):
    o=ROOT/'outputs';t=read(o/'optimistic_proxy_lp_summary_annual_2030_2060.csv')
    main=[r for r in t if r['scenario']=='policy_supported_effort' and r['objective']=='climate_constrained_profit_max' and r['climate_constraint']=='positive_net_avoided']
    assert len(main)==31 and len(t)==1054
    v=next(r for r in main if r['year']=='2060');lr=read(o/'selected_routes_carbon_ledger_2060.csv');assert len(lr)==183
    for field,summary_field in [('x','allocated_mtco2_per_year'),('durable_route_feed_mtco2_per_year','durable_allocated_mtco2_per_year'),('net_avoided_mtco2e_per_year','net_avoided_allocated_mtco2e_per_year'),('margin_busd_per_year','profit_busd_per_year')]:
        check(sum(float(r[field]) for r in lr),v[summary_field])
    check(sum(float(r['gross_retained_mtco2_per_year']) for r in lr),187.338503697)
    check(sum(float(r['synthetic_jet_fuel_mt_product_per_year']) for r in lr),0.643038790748)
    fuel=[r for r in lr if r['is_saf']=='1']
    cost=sum(float(r['x'])*float(r['lp_cost']) for r in fuel)/(1000*sum(float(r['synthetic_jet_fuel_mt_product_per_year']) for r in fuel))
    check(cost,1.98875160)
    for r in read(ROOT/'Figure_panel_data_index.csv'):
        for p in r['data_paths'].split(' | '):assert (ROOT/p).is_file(),p
    if hashes:
        for row in read(ROOT/'manifest_sha256.csv'):assert digest(ROOT/row['file'])==row['sha256'],row['file']
    if replayed:
        f=ROOT/'model_fixed/output/optimistic_proxy/profit_detail_optimistic_proxy_2060_all_climate.csv'
        assert digest(f)=='cf9e1560568985457f8c119a22007fb7d28a8d481b6aabe3454b4700eb429b0d','inventory digest differs; check platform, package versions, working directory and year'
        vv=read(ROOT/'work/fixed/lp2060/variables_with_x.csv');positive=[r for r in vv if float(r['x'])>1e-9];assert len(positive)==183
        check(sum(float(r['x']) for r in positive),v['allocated_mtco2_per_year'])
        exp=read(o/'grounded_2060_results.csv');actual=read(ROOT/'work/llm_claude/grounded_2060_results.csv');assert len(exp)==len(actual)==3
        for old,new in zip(exp,actual):
            assert old['case']==new['case']
            for k in old:
                if k!='case':check(old[k],new[k])
    print('Verified',len(t),'annual LP records,',len(lr),'selected 2060 records and all 68 panel data locators.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--replayed',action='store_true');p.add_argument('--hashes',action='store_true');a=p.parse_args();run(a.replayed,a.hashes)

