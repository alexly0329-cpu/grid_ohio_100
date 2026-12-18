"""Independent website/Python parity audit. Run: python3 verify_website.py."""
import csv
import importlib.util
import itertools
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('energy_model', ROOT/'research/energy_cost_to_serve.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
data = json.loads((ROOT/'data/model.json').read_text())
for name,key,count in [('energy_sensitivity_scenarios.csv','scenarios',54),('energy_cost_to_serve_monthly.csv','monthly',24),('model_assumptions.csv','assumptions',47)]:
    with (ROOT/'data'/name).open(newline='') as f:
        assert list(csv.DictReader(f)) == data[key], name
    assert len(data[key]) == count, (name, count)
    assert (ROOT/'data'/name).read_bytes() == (ROOT/'research'/name).read_bytes(), name
html = (ROOT/'index.html').read_text()
for link in re.findall(r'(?:src|href)="([^"]+)"',html):
    if not link.startswith(('http','#')):
        assert (ROOT/link).is_file(), link

# Compute expectations directly from the original hourly-data Python functions.
pjm = m.read_pjm_prices()
markets = {'PJM':pjm, 'MISO':m.read_miso_prices(pjm)}
rates = {name:m.benchmark_rates(prices) for name,prices in markets.items()}
peaks, _, _ = m.peak_hours(markets)
sensitivity = []
for market,offer,gas,capacity,flex in itertools.product(markets,m.OFFERS,[-30,0,30],[-50,0,50],[False,True]):
    args = {'market':market,'contract':offer,'gas':gas,'capacity':capacity,'flex':flex}
    expected = m.scenario_cost(markets[market],rates[market],peaks[market],gas_change=gas/100,capacity_multiplier=1+capacity/100,flexible=flex)['totals'][offer]
    sensitivity.append({'args':args,'expected':expected})
tariffs=[]
for contract,actual,prior,ramp in itertools.product([26,50,75,76,100,150,200],[0,30,50,100,200],[False,True],range(5)):
    history=[contract if prior else 0.0]*11
    months=[]
    for _ in range(12):
        result=m.dct_billing_demand(actual,contract,history,ramp_fraction=None if ramp==0 else m.DCT_RAMP_FRACTIONS[ramp-1])
        months.append(result['billed_mw'])
        history.append(result['billed_mw'])
    tariffs.append({'args':{'contract':contract,'actual':actual,'priorPeak':prior,'ramp':ramp},'months':months,'increment':sum((v-actual)*6330 for v in months)})
script="""
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {tariff,scenarioCost} from './model.js';
const {data,sensitivity,tariffs}=JSON.parse(readFileSync(0,'utf8'));
for(const row of sensitivity) assert.ok(Math.abs(scenarioCost(data.scenarios,row.args).total-row.expected)<.02,JSON.stringify(row.args));
for(const row of tariffs){const got=tariff(row.args); assert.ok(Math.abs(got.increment-row.increment)<.001,JSON.stringify(row.args)); got.months.forEach((v,i)=>assert.ok(Math.abs(v-row.months[i])<1e-9));}
console.log(`PASS: ${sensitivity.length} hourly-data sensitivity comparisons and ${tariffs.length} twelve-month tariff paths.`);
"""
subprocess.run(['node','--input-type=module','-e',script],input=json.dumps({'data':data,'sensitivity':sensitivity,'tariffs':tariffs}),text=True,check=True,cwd=ROOT)

# Reconcile all downloadable tariff annual rows to their monthly detail.
with (ROOT/'data/aep_dct_scenarios.csv').open() as f:
    tariff_annual=list(csv.DictReader(f))
with (ROOT/'data/aep_dct_monthly.csv').open() as f:
    tariff_monthly=list(csv.DictReader(f))
assert len(tariff_annual)==27 and len(tariff_monthly)==324
for annual_row in tariff_annual:
    months=[r for r in tariff_monthly if r['scenario_id']==annual_row['scenario_id'] and r['contract']==annual_row['contract']]
    assert len(months)==12
    for field in ['mwh','supplier_model_usd','distribution_customer_metered_reference_usd','distribution_customer_with_dct_usd','floor_increment_usd','modeled_total_with_dct_usd','modeled_total_metered_reference_usd']:
        assert abs(sum(float(r[field]) for r in months)-float(annual_row[field]))<.02,(annual_row['scenario_id'],field)
    for row in months:
        expected=m.dct_distribution_component(float(row['billed_mw']))
        assert abs(expected-float(row['distribution_customer_with_dct_usd']))<.01
assert m.dct_financial_commitments()==json.loads((ROOT/'data/aep_dct_assumptions.json').read_text())['financial_commitments']
print('PASS: all 27 tariff annual cases reconcile to 324 monthly rows; financial illustrations match Python.')

annual={name:{'energy':sum(float(r['energy_cost']) for r in data['monthly'] if r['market']==name),'mwh':sum(float(r['mwh']) for r in data['monthly'] if r['market']==name)} for name in markets}
for name,prices in markets.items():
    expected=sum(row['price']*m.LOAD_BY_HOUR_MW[row['time_ept'].hour] for row in prices)
    assert abs(annual[name]['energy']-expected)<.01
    assert annual[name]['mwh']==788400
    assert len(prices)==8760
print('PASS: annual energy totals, weighted prices, MWh, monthly snapshots and all local links.')
print(json.dumps(annual,indent=2))
