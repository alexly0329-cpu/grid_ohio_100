"""Run: python3 verify_dct_tariff.py. Checks the historical tariff case study."""
import math
import energy_cost_to_serve as m
assert m.dct_contract_floor(75)==57.5
assert m.dct_contract_floor(100)==82.5
assert m.dct_contract_floor(150)==127.5
for invalid in (0,25,-1,float('nan')):
    try:m.dct_contract_floor(invalid)
    except ValueError:pass
    else:raise AssertionError('Invalid/nonqualifying contract capacity accepted')
assert m.dct_billing_demand(50,100)['billed_mw']==82.5
assert m.dct_billing_demand(50,100,[100]*11)['billed_mw']==85
for ramp,expected in zip(m.DCT_RAMP_FRACTIONS,(42.5,55.25,68,76.5)):
    assert math.isclose(m.dct_billing_demand(0,100,ramp_fraction=ramp)['billed_mw'],expected)
assert m.dct_billing_demand(0,100,ramp_fraction=.5,energized=False)['billed_mw']==100
assert m.dct_billing_demand(100,100,[100]*11)['billed_mw']==100
history=[100.]*11
billed=[]
for _ in range(12):
    row=m.dct_billing_demand(50,100,history)
    billed.append(row['billed_mw']);history.append(row['billed_mw'])
assert billed==[85.]*11+[82.5]
assert math.isclose(m.dct_distribution_component(85),538188.5)
assert m.dct_distribution_component(85,'transmission')==3600
assert math.isclose(sum(m.dct_distribution_component(v)-m.dct_distribution_component(50) for v in billed),2642775)
prices=m.read_pjm_prices();rates=m.benchmark_rates(prices)
baseline=m.dct_supply_cost(prices,rates)
expected=m.compare_contracts(prices,rates)
for offer in m.OFFERS:
    assert math.isclose(baseline['supplier_totals'][offer],expected['totals'][offer],abs_tol=.01)
# The distribution floor must never fabricate energy consumption.
reduced=m.dct_supply_cost(prices,rates,load_scale=.5)
assert reduced['mwh']==baseline['mwh']*.5
financial=m.dct_financial_commitments()
assert financial['modeled_term_years']==12
assert financial['earliest_exit_after_completed_year']==9
assert financial['partial_collateral_if_credit_exception_not_met_usd']==.5*financial['distribution_customer_minimums_full_term_usd']

# A 100 MW contract by itself must not imply an earlier 100 MW operating peak.
assert m.dct_billing_demand(50,100,[])['billed_mw']==82.5
history=[50.]*10+[100.]
path=[]
for _ in range(12):
    billed=m.dct_billing_demand(50,100,history)['billed_mw']
    path.append(billed);history.append(billed)
assert path==[85.]*11+[82.5]
assert [m.dct_billing_demand(0,100,ramp_fraction=f)['billed_mw'] for f in m.DCT_RAMP_FRACTIONS]==[42.5,55.25,68.,76.5]

print('PASS: eligibility, sliding tiers, rolling ratchet, ramp, no energization, service voltage, supplier consistency, no invented energy, and partial financial commitments.')
