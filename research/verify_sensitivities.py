"""Run: python3 verify_sensitivities.py. No output files changed."""
import math
import energy_cost_to_serve as s
m=s
pj=m.read_pjm_prices(); markets={"PJM":pj,"MISO":m.read_miso_prices(pj)}
rates={name:m.benchmark_rates(rows) for name,rows in markets.items()}
peaks,events,quality=s.peak_hours(markets)
assert len(events)==20
for market,prices in markets.items():
    assert len(peaks[market])==s.PEAK_HOURS
    base=s.scenario_cost(prices,rates[market],peaks[market])
    expected=m.compare_contracts(prices,rates[market])
    for offer in m.OFFERS:
        assert math.isclose(base['totals'][offer],expected['totals'][offer],abs_tol=.01)
    low=s.scenario_cost(prices,rates[market],peaks[market],gas_change=-.3)
    high=s.scenario_cost(prices,rates[market],peaks[market],gas_change=.3)
    shift=s.BASE_GAS_USD_PER_MMBTU*.3*s.HEAT_RATE_MMBTU_PER_MWH*s.GAS_RESPONSE_FACTOR
    assert math.isclose(high['totals']['Fixed price'],base['totals']['Fixed price'],abs_tol=.01)
    assert math.isclose(high['totals']['Index plus adder']-base['totals']['Index plus adder'],base['mwh']*shift,abs_tol=.01)
    assert math.isclose(base['totals']['Index plus adder']-low['totals']['Index plus adder'],base['mwh']*shift,abs_tol=.01)
    for multiplier in (.5,1.5):
        result=s.scenario_cost(prices,rates[market],peaks[market],capacity_multiplier=multiplier)
        for offer in m.OFFERS:
            assert math.isclose(result['totals'][offer]-base['totals'][offer],base['capacity_cost']*(multiplier-1),abs_tol=.01)
    flex=s.scenario_cost(prices,rates[market],peaks[market],flexible=True)
    flex_cap=s.scenario_cost(prices,rates[market],peaks[market],flexible=True,capacity_allocation_reduction=.2)
    removed=sum(m.LOAD_BY_HOUR_MW[r['time_ept'].hour]*s.FLEX_REDUCTION for r in prices if r['time_utc'] in peaks[market])
    assert math.isclose(flex['mwh'],base['mwh']-removed,abs_tol=1e-6)
    assert flex['capacity_cost']==base['capacity_cost']
    assert flex['transmission_cost']==base['transmission_cost']
    for offer in m.OFFERS:
        assert math.isclose(flex['totals'][offer]-flex_cap['totals'][offer],base['capacity_cost']*.2,abs_tol=.01)
# Load below block must resell excess at LMP; it must not receive an adder credit.
r=dict(pj[0],price=50.0)
result=s.scenario_cost([r],{'fixed':60.,'block':55.,'adder':5.},{r['time_utc']},flexible=True)
assert math.isclose(result['excess_block_sold_mwh'],2.)
assert math.isclose(result['energy']['Block plus index'],70*55-2*50)
# No floor at zero for LMP: a gas-down stress may produce negative prices.
r=dict(pj[0],price=1.0)
result=s.scenario_cost([r],{'fixed':60.,'block':55.,'adder':5.},set(),gas_change=-.3)
assert result['wholesale_energy_cost']<0
print('PASS: baseline consistency, locked rates, gas linkage, capacity-only changes, exact curtailment, isolated capacity benefit, surplus resale, and negative prices.')
