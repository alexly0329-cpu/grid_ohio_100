import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {tariff,contractFloor,scenarioCost,CONTRACTS} from './model.js';
const data=JSON.parse(readFileSync(new URL('./data/model.json',import.meta.url)));
test('historical floor and eleven-month ratchet',()=>{const r=tariff({});assert.equal(r.increment,2642775);assert.equal(r.months[10],85);assert.equal(r.months[11],82.5);assert.equal(contractFloor(100),82.5);assert.equal(tariff({priorPeak:false}).increment,2468700);assert.equal(tariff({ramp:1}).floor,42.5);assert.equal(tariff({actual:100}).increment,0);assert.throws(()=>contractFloor(25));});
test('all published sensitivity cases reproduced for both markets and all contracts',()=>{for(const r of data.scenarios){const got=scenarioCost(data.scenarios,{market:r.market,contract:r.contract,gas:+r.gas_change_percent,capacity:+r.capacity_price_change_percent,flex:r.flexible_load==='True',capacityReduction:Number(r.assumed_capacity_allocation_reduction_percent)/100});assert.ok(Math.abs(got.total-Number(r.annual_total_usd))<.02,JSON.stringify(r));}});
test('70MW stress hedge delta',()=>{assert.ok(Math.abs(scenarioCost(data.scenarios,{contract:CONTRACTS[2]}).delta-832550.4)<.01);});

test('reject invalid numerical inputs',()=>{for(const c of [NaN,Infinity,-1,25])assert.throws(()=>contractFloor(c));assert.throws(()=>tariff({actual:-1}));assert.throws(()=>tariff({ramp:5}));assert.throws(()=>scenarioCost(data.scenarios,{gas:NaN}));assert.throws(()=>scenarioCost(data.scenarios,{capacityReduction:.2}));});
