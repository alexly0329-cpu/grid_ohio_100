export const CONTRACTS = ['Fixed price', 'Index plus adder', 'Block plus index'];
export function contractFloor(c) {
  if (!Number.isFinite(c) || !(c > 25)) throw new RangeError('This example applies above 25 MW.');
  return c <= 75 ? 15 + .85 * (c - 25) : Math.min(57.5 + c - 75, .85 * c);
}
export function tariff({contract=100,actual=50,priorPeak=true,ramp=0}) {
  if (!Number.isFinite(actual) || actual < 0 || !Number.isInteger(ramp) || ramp < 0 || ramp > 4) throw new RangeError('Invalid actual demand or ramp stage.');
  contractFloor(contract);
  const floor = ramp ? .85 * contract * [0,.5,.65,.8,.9][ramp] : contractFloor(contract);
  const history = Array(11).fill(priorPeak ? contract : 0);
  const months = Array.from({length:12}, () => {
    const billed = Math.max(actual, floor, ramp ? 0 : .85 * Math.max(...history.slice(-11)));
    history.push(billed);
    return billed;
  });
  const increment = months.reduce((s,v)=>s+(v-actual)*1000*6.33,0);
  return {floor,months,increment,distribution:months.reduce((s,v)=>s+v*6330+138.5,0)};
}
export function scenarioCost(rows,{market='PJM',contract='Index plus adder',gas=30,capacity=0,flex=false,capacityReduction=0}) {
  if (!CONTRACTS.includes(contract) || !Number.isFinite(gas) || gas < -100 || !Number.isFinite(capacity) || capacity < -100 || !Number.isFinite(capacityReduction) || capacityReduction < 0 || capacityReduction > 1 || (!flex && capacityReduction)) throw new RangeError('Invalid sensitivity inputs.');
  const base=rows.find(r=>r.market===market && r.contract===contract && r.scenario_id==='baseline');
  const flexible=rows.find(r=>r.market===market && r.contract===contract && r.scenario_id==='flex_energy');
  if(!base || !flexible) throw new Error('Missing baseline or flexibility data.');
  const energy=flex ? +flexible.mwh : +base.mwh;
  const shift=3.52*7.5*.6*gas/100;
  const exposed=contract===CONTRACTS[0] ? 0 : contract===CONTRACTS[1] ? energy : energy-70*8760;
  const delta=(flex ? +flexible.change_from_baseline_usd : 0)+exposed*shift+Number(base.capacity_cost_usd)*((1-capacityReduction)*(1+capacity/100)-1);
  return {total:+base.annual_total_usd+delta,delta,curtailed:flex ? +flexible.curtailed_mwh : 0};
}
