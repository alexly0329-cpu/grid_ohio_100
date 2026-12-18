import {tariff,scenarioCost,CONTRACTS} from './model.js';
const $=id=>document.getElementById(id);
const money=v=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0}).format(v);
const precise=v=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',minimumFractionDigits:2,maximumFractionDigits:2}).format(v);
const short=v=>Math.abs(v)<.5?'$0':`${v<0?'−':v>0?'+':''}$${(Math.abs(v)/1e6).toFixed(2)}M`;
const escape=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function syncThemeButton(){
 const dark=document.documentElement.dataset.theme==='dark';
 $('theme-toggle').setAttribute('aria-pressed',String(dark));
 $('theme-icon').textContent=dark?'☾':'☀';
}
syncThemeButton();
$('theme-toggle').onclick=()=>{
 const theme=document.documentElement.dataset.theme==='dark'?'light':'dark';
 document.documentElement.dataset.theme=theme;
 try{localStorage.setItem('grid-ohio-theme',theme);}catch{}
 syncThemeButton();
};
$('menu').onclick=()=>{const open=$('navigation').hidden;$('navigation').hidden=!open;$('menu').setAttribute('aria-expanded',String(open));};
$('navigation').onclick=e=>{if(e.target.closest('a')){$('navigation').hidden=true;$('menu').setAttribute('aria-expanded','false');}};
document.querySelectorAll('[data-detail]').forEach(b=>b.onclick=()=>{const el=$(b.dataset.detail);el.hidden=!el.hidden;b.setAttribute('aria-expanded',String(!el.hidden));});
function updateTariff(){
 const contract=+$('contract').value,actual=+$('actual').value,ramp=+$('ramp').value;
 $('prior').disabled=!!ramp;
 const r=tariff({contract,actual,priorPeak:$('prior').checked,ramp});
 $('contract-value').textContent=`${contract} MW`;$('actual-value').textContent=`${actual} MW`;
 $('demand-summary').innerHTML=`${contract} → ${actual} <small>MW</small>`;
 $('floor-cost').textContent=`$${(r.increment/1e6).toFixed(2)}M`;
 $('tariff-exact').textContent=`Exact annual increment: ${money(r.increment)}. Annual base distribution and customer charges: ${money(r.distribution)}.`;
 $('actual-legend').textContent=`${actual} MW`;
 $('floor-caption').textContent=`${+r.months[0].toFixed(2)} MW first month → ${+r.months[11].toFixed(2)} MW month 12`;
 const ceiling=Math.max(contract,actual,...r.months)*1.15;
 $('tariff-chart').innerHTML=r.months.map((v,i)=>`<div class="month-bar"><div class="actual-line" style="bottom:${actual/ceiling*100}%"></div><div class="billed" style="height:${v/ceiling*100}%"><span class="bar-value">${+v.toFixed(1)}</span></div><span class="month-number">${i+1}</span></div>`).join('');
 $('tariff-explanation').textContent=ramp?`Ramp year ${ramp}: agreed ramp capacity is ${contract*[0,.5,.65,.8,.9][ramp]} MW. Its 85% minimum is ${+r.floor.toFixed(2)} MW; actual peak applies if higher. The original tariff sets this minimum ramp commitment; agreed commitments may be higher. This is an independent one-year stage example.`:`Post-ramp contract floor: ${+r.floor.toFixed(2)} MW. ${$('prior').checked?'A prior full-contract billed peak establishes the 85% ratchet for the following 11 months. Each month updates the trailing billed-demand history.':'No prior full-contract peak is assumed. The contract floor still applies.'} Annual base distribution and customer charges: ${money(r.distribution)}. The displayed increment is the portion above billing at actual peak.`;
}
['contract','actual','prior','ramp'].forEach(id=>$(id).addEventListener('input',updateTariff));updateTariff();
async function init(){
 const responses=await Promise.all(['data/model.json','data/ohio.json'].map(url=>fetch(url).then(r=>{if(!r.ok)throw new Error(`Cannot load ${url}`);return r.json();})));
 const [data,ohio]=responses;
 const annual=Object.fromEntries(['PJM','MISO'].map(market=>{
  const rows=data.monthly.filter(r=>r.market===market);
  return [market,{energy:rows.reduce((sum,r)=>sum+Number(r.energy_cost),0),mwh:rows.reduce((sum,r)=>sum+Number(r.mwh),0)}];
 }));
 for(const market of ['PJM','MISO']) $(market.toLowerCase()+'-weighted').innerHTML=`$${(annual[market].energy/annual[market].mwh).toFixed(2)}<span>/MWh</span>`;
 const difference=annual.MISO.energy-annual.PJM.energy;
 $('market-difference').innerHTML=`${short(difference).replace(/M$/,'')}<span>M</span>`;
 $('market-exact').textContent=`Annual energy: PJM ${precise(annual.PJM.energy)}; MISO ${precise(annual.MISO.energy)}. Difference: ${precise(difference)}.`;

 // Equirectangular projection matches the downloaded imagery's geographic extent.
 const project=([lon,lat])=>[(lon+85.4)/5.6*1000,(42.5-lat)/4.6*800];
 const ring=ohio.geometry.coordinates[0];
 const path=ring.map((p,i)=>`${i?'L':'M'}${project(p).join(',')}`).join(' ')+'Z';
 let map=`<path d="${path}" fill="#e9fc8208" stroke="#ecefd4" stroke-width="1.7"/>`;
 for(const [name,coords] of [['Columbus',[-82.9988,39.9612]],['Cleveland',[-81.6944,41.4993]],['Cincinnati',[-84.512,39.1031]]]){
 const [x,y]=project(coords);map+=`<g><circle cx="${x}" cy="${y}" r="${name==='Columbus'?14:8}" fill="none" stroke="#f4f2e9"/><circle cx="${x}" cy="${y}" r="3" fill="#e9fc82"/><text x="${x+20}" y="${y+4}" fill="#f4f2e9" font-family="Arial,sans-serif" font-size="16" letter-spacing="1">${name.toUpperCase()}</text>${name==='Columbus'?`<text x="${x+20}" y="${y+25}" fill="#f4f2e9" font-family="monospace" font-size="11">GEOGRAPHIC FOCUS</text>`:''}</g>`;
 }
 $('map-lines').innerHTML=map;
 function updateStress(){
 const market=$('market').value,gas=+$('gas').value,capacity=+$('capacity').value,flex=$('flex').checked;
 $('gas-value').textContent=`${gas>0?'+':''}${gas}%`;$('capacity-value').textContent=`${capacity>0?'+':''}${capacity}%`;
 $('stress-title').textContent=gas===0?'When the assumptions shift.':`When gas ${gas>0?'rises':'falls'} ${Math.abs(gas)}%.`;
 $('contract-results').innerHTML=CONTRACTS.map((contract,i)=>{const r=scenarioCost(data.scenarios,{market,contract,gas,capacity,flex});return `<article class="contract-result"><h3>${['Fixed','Index + adder','70 MW block'][i]}</h3><strong>${short(r.delta)}</strong><small>Annual total ${money(r.total)}</small><small>${['Energy rate locked','All usage exposed to hourly prices','Remainder at hourly prices + adder'][i]}</small></article>`;}).join('');
 const curtailed=scenarioCost(data.scenarios,{market,gas,capacity,flex}).curtailed;
 $('stress-explanation').textContent=`${market}: ${gas>0?'+':''}${(3.52*7.5*.6*gas/100).toFixed(3)} $/MWh additive price shift. Capacity: $${(200*(1+capacity/100)).toFixed(0)}/MW-day × 75 MW × 365 days. ${flex?`${curtailed} MWh curtailed; no rebound, lost-workload or implementation costs included. Peak hours selected with hindsight; not official billing peaks.`:'Inflexible 788,400 MWh annual load.'}`;
 const tc=$('tornado-contract').value;
 const rows=[['Gas ±30%',scenarioCost(data.scenarios,{market,contract:tc,gas:-30}).delta,scenarioCost(data.scenarios,{market,contract:tc,gas:30}).delta],['Capacity ±50%',scenarioCost(data.scenarios,{market,contract:tc,gas:0,capacity:-50}).delta,scenarioCost(data.scenarios,{market,contract:tc,gas:0,capacity:50}).delta],['Flexible load',scenarioCost(data.scenarios,{market,contract:tc,gas:0,flex:true}).delta,0]];
 const max=Math.max(...rows.flatMap(r=>r.slice(1).map(Math.abs)),1);
 $('tornado').innerHTML=rows.map(([label,lo,hi])=>`<div class="tornado-row"><span>${label}</span><div class="tornado-side"><div class="tornado-bar" style="width:${Math.abs(lo)/max*95}%" title="${money(lo)}">${Math.abs(lo)/max>.2?short(lo):''}</div></div><div class="tornado-side positive"><div class="tornado-bar" style="width:${Math.abs(hi)/max*95}%" title="${money(hi)}">${Math.abs(hi)/max>.2?short(hi):''}</div></div></div><div class="fine">${label}: ${short(lo)} / ${short(hi)}</div>`).join('');
 $('scenario-table').innerHTML=data.scenarios.filter(r=>r.market===market).map(r=>`<tr><td>${escape(r.scenario)}</td><td>${escape(r.contract)}</td><td>${money(+r.annual_total_usd)}</td><td>${short(+r.change_from_baseline_usd)}</td></tr>`).join('');
 }
 ['market','gas','capacity','flex','tornado-contract'].forEach(id=>$(id).addEventListener('input',updateStress));updateStress();
 function renderMonthly(){
 const small=window.matchMedia('(max-width:800px)').matches;
 const w=small?600:1000,h=small?430:300,left=small?58:42,right=w-25,top=small?30:25,bottom=h-55,axisFont=small?26:15;
 const max= Math.ceil(Math.max(...data.monthly.map(r=>+r.weighted_price_usd_per_mwh))/10)*10;
 const min=Math.min(0,Math.floor(Math.min(...data.monthly.map(r=>+r.weighted_price_usd_per_mwh))/10)*10);
 const y=v=>bottom-(v-min)/(max-min)*(bottom-top),x=i=>left+i*(right-left)/11;
 let chart=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Monthly load-weighted energy price comparison, PJM and MISO, 2025">`;
 for(let t=min;t<=max;t+=10)chart+=`<line x1="${left}" y1="${y(t)}" x2="${right}" y2="${y(t)}" stroke="var(--chart-grid)"/><text x="4" y="${y(t)+4}" fill="var(--chart-text)" font-size="${axisFont}">${t}</text>`;
 for(const [market,color] of [['PJM','var(--chart-pjm)'],['MISO','var(--chart-miso)']]){
 const rows=data.monthly.filter(r=>r.market===market);
 chart+=`<polyline fill="none" stroke="${color}" stroke-width="2" points="${rows.map((r,i)=>`${x(i)},${y(+r.weighted_price_usd_per_mwh)}`).join(' ')}"/>`;
 rows.forEach((r,i)=>chart+=`<circle cx="${x(i)}" cy="${y(+r.weighted_price_usd_per_mwh)}" r="4" fill="${color}"><title>${market} ${r.month}: $${(+r.weighted_price_usd_per_mwh).toFixed(2)}/MWh</title></circle>`);
 }
 ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'].forEach((m,i)=>{if(small&&i%2)return;chart+=`<text x="${x(i)}" y="${h-16}" fill="var(--chart-text)" text-anchor="middle" font-size="${axisFont}">${m}</text>`;});
 $('monthly-chart').innerHTML=chart+'</svg>';
 }
 renderMonthly();
 window.matchMedia('(max-width:800px)').addEventListener('change',renderMonthly);
 function sources(text){return escape(text).replace(/https?:\/\/[^\s;&<>]+/g,url=>`<a href="${url}" target="_blank" rel="noreferrer">${url}</a>`);}
 function updateAssumptions(){const query=$('assumption-search').value.toLowerCase();const rows=data.assumptions.filter(r=>Object.values(r).join(' ').toLowerCase().includes(query));$('assumption-count').textContent=`${rows.length} / ${data.assumptions.length} assumptions`;$('assumptions').innerHTML=rows.map(r=>`<details class="assumption"><summary><strong>${escape(r.parameter)}</strong><span>${escape(r.current_value)} ＋</span></summary><span class="tag">${escape(r.classification)}</span><p>${escape(r.basis_or_reason)}</p><p><b>Evidence:</b> ${sources(r.source_or_evidence)}</p><p><b>Limit:</b> ${escape(r.limitation_or_replacement)}</p></details>`).join('')||'<p>No matching assumptions. Try another term.</p>';}
 $('assumption-search').addEventListener('input',updateAssumptions);updateAssumptions();
}
init().catch(error=>{$('error').hidden=false;$('error').textContent=`Model data could not load. Start the website with “npm start” and open http://127.0.0.1:4173. ${error.message}`;});
// 05 / Normal weather: loads separately so the rest of the page works without it.
const MONTHS=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const MONTH_NAMES=['January','February','March','April','May','June','July','August','September','October','November','December'];
const gw=v=>(v/1000).toFixed(1);
function niceStep(range){const raw=range/5,p=10**Math.floor(Math.log10(raw));return [1,2,2.5,5,10].map(m=>m*p).find(s=>s>=raw);}
async function initNormal(){
 const years={};
 for(const [y,url] of [['2025','data/normal_load.json'],['2026','data/normal_load_2026.json']]){try{const r=await fetch(url);if(r.ok)years[y]=await r.json();}catch{}}
 if(!years['2025']&&!years['2026']){$('nw-body').hidden=true;$('nw-pending').hidden=false;return;}
 for(const o of [...$('nw-year').options])o.disabled=!years[o.value];
 if(!years[$('nw-year').value])$('nw-year').value=Object.keys(years)[0];
 let nw,Y;
 const signed=v=>`${v>0?'+':v<0?'−':''}${Math.abs(v).toFixed(1)}`;
 function renderSummary(){
 Y=$('nw-year').value;nw=years[Y];
 const a=nw.annual,f=nw.fit,partial=nw.meta.through?` to ${new Date(nw.meta.through+'T12:00').toLocaleDateString('en-US',{month:'short',day:'numeric'})}`:'';
 $('nw-effect-label').textContent=`${Y}${partial.toUpperCase()} VS NORMAL WEATHER`;
 $('nw-legend-actual').textContent=`${Y} actual`;
 $('nw-monthly-unit').textContent=`${Y} actual − normal weather / GWh`;
 $('nw-effect').innerHTML=`${signed(a.weather_effect_pct)}<span>%</span>`;
 $('nw-effect-note').textContent=`${Math.round(a.actual_gwh).toLocaleString('en-US')} GWh actual vs ${Math.round(a.normal_gwh).toLocaleString('en-US')} GWh normal, PJM AEP zone`;
 $('nw-peak').innerHTML=`${gw(a.normal_peak_mw)}<span> GW</span>`;
 $('nw-peak-note').textContent=`${a.normal_peak_when} EPT. ${Y} actual peak: ${gw(a.actual_peak_mw)} GW, ${a.actual_peak_when}`;
 $('nw-error').innerHTML=`${f.holdout_mape_pct.toFixed(1)}<span>%</span>`;
 $('nw-error-note').textContent=`Mean absolute error on ${f.holdout_days} days kept out of the fit`;
 $('nw-fit').textContent=`Fit: ${f.fit_hours.toLocaleString('en-US')} matched hours, ${nw.meta.fit_years}; R² ${f.r2.toFixed(3)}. ${nw.meta.time}. Weather station: ${nw.meta.station}. Built ${nw.meta.created}.`;
 }
 const svgFrame=(small)=>({w:small?600:1000,h:small?430:320,left:small?70:58,top:small?30:25,font:small?26:15});
 function renderShape(){
  const small=window.matchMedia('(max-width:800px)').matches,{w,h,left,top,font}=svgFrame(small);
  const right=w-25,bottom=h-55,m=+$('nw-month').value-1,kind=$('nw-day').value;
  const normal=nw.shape[`normal_${kind}`][m],actual=nw.shape[`actual_${kind}`][m];
  const all=[...normal,...actual].filter(v=>v>0),step=niceStep((Math.max(...all)-Math.min(...all))/1000||1)*1000;
  const lo=Math.floor(Math.min(...all)/step)*step,hi=Math.ceil(Math.max(...all)/step)*step;
  const x=i=>left+i*(right-left)/23,y=v=>bottom-(v-lo)/(hi-lo||1)*(bottom-top);
  let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${MONTH_NAMES[m]} ${kind} hourly load, normal weather versus ${Y} actual">`;
  for(let t=lo;t<=hi+1;t+=step)svg+=`<line x1="${left}" y1="${y(t)}" x2="${right}" y2="${y(t)}" stroke="var(--chart-grid)"/><text x="4" y="${y(t)+5}" fill="var(--chart-text)" font-size="${font}">${gw(t)}</text>`;
  for(const [series,color,label] of [[actual,'var(--chart-actual)',`${Y} actual`],[normal,'var(--chart-normal)','Normal weather']]){
   svg+=`<polyline fill="none" stroke="${color}" stroke-width="${label==='Normal weather'?3:2}" ${label!=='Normal weather'?'stroke-dasharray="7 6"':''} points="${series.map((v,i)=>`${x(i)},${y(v)}`).join(' ')}"/>`;
   series.forEach((v,i)=>svg+=`<circle cx="${x(i)}" cy="${y(v)}" r="${small?6:4}" fill="${color}"><title>${label}, HE ${i+1}: ${Math.round(v).toLocaleString('en-US')} MW</title></circle>`);
  }
  for(let i=0;i<24;i+=small?4:2)svg+=`<text x="${x(i)}" y="${h-16}" fill="var(--chart-text)" text-anchor="middle" font-size="${font}">HE ${i+1}</text>`;
  $('nw-shape').innerHTML=svg+'</svg>';
  const peakHe=normal.indexOf(Math.max(...normal))+1,gap=actual.reduce((s,v,i)=>s+v-normal[i],0)/24;
  $('nw-shape-title').textContent=`${MONTH_NAMES[m]} ${kind==='weekday'?'weekdays':'weekends'}: peak at HE ${peakHe}.`;
  const mo=nw.monthly.find(r=>r.month===m+1);
  $('nw-shape-note').textContent=`Average ${kind==='weekday'?'weekday':'weekend and holiday'} hour in ${MONTH_NAMES[m]}${mo&&mo.hours&&mo.hours<600?` (partial month, ${mo.hours} hours)`:''}. ${Y} ran ${Math.abs(Math.round(gap)).toLocaleString('en-US')} MW ${gap>=0?'above':'below'} normal on average.${mo?` Average temperature: ${mo.actual_temp_f}°F in ${Y} vs ${mo.normal_temp_f}°F normal.`:''}`;
 }
 function renderMonthlyEffect(){
  const small=window.matchMedia('(max-width:800px)').matches,{w,h,left,top,font}=svgFrame(small);
  const right=w-25,bottom=h-55,byMonth=MONTHS.map((_,i)=>nw.monthly.find(r=>r.month===i+1)),vals=byMonth.map(r=>r?r.weather_effect_gwh:0);
  const step=niceStep(Math.max(...vals.map(Math.abs),1)*2),hi=Math.max(step,Math.ceil(Math.max(...vals)/step)*step),lo=Math.min(-step,Math.floor(Math.min(...vals)/step)*step);
  const y=v=>bottom-(v-lo)/(hi-lo)*(bottom-top),slot=(right-left)/12,bw=slot*.56;
  let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Monthly AEP zone energy, ${Y} actual minus the normal-weather estimate">`;
  for(let t=lo;t<=hi+1e-9;t+=step)svg+=`<line x1="${left}" y1="${y(t)}" x2="${right}" y2="${y(t)}" stroke="var(--chart-grid)"${Math.abs(t)<1e-9?' stroke-width="2"':''}/><text x="4" y="${y(t)+5}" fill="var(--chart-text)" font-size="${font}">${Math.round(t)}</text>`;
  vals.forEach((v,i)=>{const x0=left+i*slot+(slot-bw)/2,top0=Math.min(y(v),y(0));svg+=`<rect x="${x0}" y="${top0}" width="${bw}" height="${Math.max(Math.abs(y(v)-y(0)),1)}" fill="${v>=0?'var(--data-bar)':'var(--chart-actual)'}"><title>${MONTH_NAMES[i]}: ${v>0?'+':''}${v.toLocaleString('en-US')} GWh vs normal</title></rect>`;if(!small||i%2===0)svg+=`<text x="${left+i*slot+slot/2}" y="${h-16}" fill="var(--chart-text)" text-anchor="middle" font-size="${font}">${MONTHS[i]}</text>`;});
  $('nw-monthly').innerHTML=svg+'</svg>';
  const big=nw.monthly.reduce((b,r)=>Math.abs(r.weather_effect_gwh)>Math.abs(b.weather_effect_gwh)?r:b);
  $('nw-monthly-note').textContent=`${nw.monthly.some(r=>r.hours&&r.hours<600)?'Last month is partial. ':''}Bars above zero mean ${Y} used more than the normal-weather estimate; below zero, less. Each gap mixes temperature with load growth during the year and model error. Largest gap: ${MONTH_NAMES[big.month-1]}, ${big.weather_effect_gwh>0?'+':''}${big.weather_effect_gwh.toLocaleString('en-US')} GWh (${big.actual_temp_f}°F actual vs ${big.normal_temp_f}°F normal). This gap is the volume a hedge sized to normal weather would have missed.`;
 }
 ['nw-month','nw-day'].forEach(id=>$(id).addEventListener('input',renderShape));
 const redraw=()=>{renderSummary();renderShape();renderMonthlyEffect();};
 $('nw-year').addEventListener('input',redraw);
 redraw();window.matchMedia('(max-width:800px)').addEventListener('change',redraw);
}
initNormal();
// 06-08 / 2026 update: what happened, backtest, forward look. Loads separately like section 05.
const usd=v=>`${v<0?'−':''}$${(Math.abs(v)/1e6).toFixed(2)}M`;
const signedUsd=v=>Math.abs(v)<5e3?'$0':`${v<0?'−':'+'}$${(Math.abs(v)/1e6).toFixed(2)}M`;
const pct=(v,d=0)=>`${v>0?'+':v<0?'−':''}${Math.abs(v).toFixed(d)}%`;
function lineChart(el,series,{label,unit='$',minZero=true,narrow=false}){
 const small=narrow||window.matchMedia('(max-width:800px)').matches,w=small?600:1000,h=small?430:300,left=small?70:58,right=w-25,top=25,bottom=h-55,font=small?26:15;
 const vals=series.flatMap(s=>s.values.filter(v=>v!=null)),step=niceStep(Math.max(...vals)-(minZero?0:Math.min(...vals))||1);
 const lo=minZero?0:Math.floor(Math.min(...vals)/step)*step,hi=Math.ceil(Math.max(...vals)/step)*step;
 const x=i=>left+i*(right-left)/11,y=v=>bottom-(v-lo)/(hi-lo||1)*(bottom-top);
 let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${label}">`;
 for(let t=lo;t<=hi+1e-9;t+=step)svg+=`<line x1="${left}" y1="${y(t)}" x2="${right}" y2="${y(t)}" stroke="var(--chart-grid)"/><text x="4" y="${y(t)+5}" fill="var(--chart-text)" font-size="${font}">${unit}${Math.round(t)}</text>`;
 for(const s of series){
  const pts=s.values.map((v,i)=>v==null?null:`${x(i)},${y(v)}`).filter(Boolean).join(' ');
  svg+=`<polyline fill="none" stroke="${s.color}" stroke-width="${s.width||2}" ${s.dash?`stroke-dasharray="${s.dash}"`:''} points="${pts}"/>`;
  s.values.forEach((v,i)=>{if(v!=null)svg+=`<circle cx="${x(i)}" cy="${y(v)}" r="${small?6:4}" fill="${s.color}"><title>${s.name} ${MONTHS[i]}: ${unit}${v.toFixed(2)}/MWh</title></circle>`;});
 }
 MONTHS.forEach((m,i)=>{if(!small||i%2===0)svg+=`<text x="${x(i)}" y="${h-16}" fill="var(--chart-text)" text-anchor="middle" font-size="${font}">${m}</text>`;});
 el.innerHTML=svg+'</svg>';
}
async function initHistory(){
 let H;
 try{const r=await fetch('data/history_2026.json');if(!r.ok)throw new Error();H=await r.json();}
 catch{for(const id of ['history','backtest','next'])$(id).hidden=true;return;}
 const BT={PJM:H.backtest_pjm_2026,MISO:H.backtest_miso_2026};if(!BT.PJM)delete BT.PJM;
 let mk=BT.PJM?'PJM':'MISO',bt=BT[mk],S=bt.strategies;
 const btP=BT.PJM||BT.MISO,SP=btP.strategies,mkP=BT.PJM?'PJM':'MISO',dd=H.degree_days,ytd=H.aep_load_ytd_avg_mw,lvl=H.aep_year_effect_mw_vs_2021,F=H.forward;
 const dateLabel=d=>new Date(d+'T12:00').toLocaleDateString('en-US',{month:'short',day:'numeric'});
 const price=(m,k)=>BT[m]?.[`${m.toLowerCase()}_2026_${k}`];
 const p26=price(mkP,'weighted_price'),p25=H.weighted_price_2025[mkP],hh=F.henry_hub_usd_mmbtu;
 const loadGrowth=(ytd['2026']/ytd['2025']-1)*100,adjGrowth=lvl['2026']-lvl['2025'];
 // 06 / What happened
 const kpis=[
  ['SUMMER HEAT',pct((dd['2026'].cdd/dd['2026'].normal_cdd-1)*100),`Cooling degree days vs normal (${dd['2026'].cdd.toLocaleString()} vs ${dd['2026'].normal_cdd.toLocaleString()}). Heating ${pct((dd['2026'].hdd/dd['2026'].normal_hdd-1)*100)}: a mild winter after a cold January.`],
  ['AEP ZONE DEMAND',pct(loadGrowth,1),`Average load, Jan 1 to ${dateLabel(H.through_load)}, vs same window 2025. About +${(adjGrowth/1000).toFixed(1)} GW is growth, not weather.`],
  [`${mkP} POWER PRICE`,pct((p26/p25-1)*100),`$${p26.toFixed(2)} vs $${p25.toFixed(2)}/MWh, load-weighted. January averaged $${price(mkP,'monthly_price')[0].toFixed(2)}.${mkP==='PJM'?` MISO: ${pct((price('MISO','weighted_price')/H.weighted_price_2025.MISO-1)*100)}.`:''}`],
  ['HENRY HUB GAS',pct((hh['2026']/hh['2025']-1)*100),`$${hh['2026'].toFixed(2)} vs $${hh['2025'].toFixed(2)}/MMBtu (EIA). Fuel did not drive the 2026 increase.`]];
 $('hist-kpis').innerHTML=kpis.map(([k,v,n])=>`<div><span>${k}</span><strong>${v}</strong><small>${n}</small></div>`).join('');
 function renderHistory(){
  const w=600,h=430,left=80,right=w-25,top=40,bottom=h-55,font=24;
  const yrs=Object.keys(lvl),vals=yrs.map(y=>lvl[y]),step=niceStep(Math.max(...vals)),hi=Math.ceil(Math.max(...vals)/step)*step;
  const y=v=>bottom-v/hi*(bottom-top),slot=(right-left)/yrs.length,bw=slot*.56;
  let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="AEP zone weather-adjusted load above 2021, by year">`;
  for(let t=0;t<=hi;t+=step)svg+=`<line x1="${left}" y1="${y(t)}" x2="${right}" y2="${y(t)}" stroke="var(--chart-grid)"/><text x="4" y="${y(t)+5}" fill="var(--chart-text)" font-size="${font}">${t.toLocaleString('en-US')}</text>`;
  yrs.forEach((yr,i)=>{const v=lvl[yr],x0=left+i*slot+(slot-bw)/2;svg+=`<rect x="${x0}" y="${y(v)}" width="${bw}" height="${Math.max(bottom-y(v),1)}" fill="var(--data-bar)"><title>${yr}: +${v.toLocaleString('en-US')} MW</title></rect><text x="${x0+bw/2}" y="${y(v)-8}" fill="var(--chart-text)" text-anchor="middle" font-size="${font}">+${v.toLocaleString('en-US')}</text><text x="${x0+bw/2}" y="${h-16}" fill="var(--chart-text)" text-anchor="middle" font-size="${font}">${yr}</text>`;});
  $('hist-load').innerHTML=svg+'</svg>';
  const m25=H.in_sample_2025.MISO.monthly_price,p25m=H.in_sample_2025.PJM.monthly_price,m26=price('MISO','monthly_price'),pj26=price('PJM','monthly_price');
  const lines=[{name:'PJM 2025',color:'var(--chart-pjm)',values:p25m,dash:'3 5'},{name:'MISO 2025',color:'var(--muted)',values:m25,dash:'7 6'},{name:'MISO 2026',color:'var(--chart-miso)',values:m26,width:3}];
  if(pj26)lines.push({name:'PJM 2026',color:'var(--chart-pjm)',values:pj26,width:3});
  lineChart($('hist-price'),lines,{label:`Monthly load-weighted day-ahead price, 2025 and 2026, ${pj26?'PJM and MISO':'MISO 2026, PJM 2025'}`,narrow:true});
 }
 $('hist-load-note').textContent=`Load level after removing temperature, day type and month. Flat 2021–2023, then +${(lvl['2025']-lvl['2024']).toLocaleString('en-US')} MW in 2025 and +${adjGrowth.toLocaleString('en-US')} MW in 2026: new large loads such as data centers. Peak 2026 hour: ${(H.aep_peak_2026.mw/1000).toFixed(1)} GW, ${H.aep_peak_2026.when}.`;
 const maxHour=m=>BT[m]?`${m} $${price(m,'max_hour').toLocaleString('en-US',{minimumFractionDigits:2})}/MWh (${price(m,'max_when')})`:'';
 $('hist-price-note').textContent=`$/MWh, weighted by the data-center load. Highest 2026 day-ahead hour: ${['PJM','MISO'].map(maxHour).filter(Boolean).join('; ')}. December 2026 is partial.`;
 const v=H.validation_2025;
 $('hist-validation').textContent=`Check: rebuilding the 2025 weather study with this code gives ${v.rebuild.weather_effect_pct}% vs normal (published ${v.published.weather_effect_pct}%), R² ${v.rebuild.r2} (${v.published.r2}), hold-out error ${v.rebuild.holdout_mape_pct}% (${v.published.holdout_mape_pct}%).`;
 // 07 / Backtest
 const order=[['Fixed price','Fixed price','var(--chart-pjm)'],['70 MW block plus index','70 MW block','var(--chart-block)'],['Index plus adder','Index + adder','var(--chart-miso)']];
 function renderBlock(){
  const mw=+$('bt-block').value,r=bt.block_sweep.find(s=>s.block_mw===mw),over=r.cost_usd-bt.budget_rate*bt.mwh;
  $('bt-block-value').textContent=`${mw} MW`;
  $('bt-block-result').innerHTML=`<span><b>${Math.round(Math.min(mw*8760/H.forward.annual_mwh,1)*100)}%</b> of energy locked</span><span><b>${signedUsd(over)}</b> vs budget</span><span><b>$${r.monthly_rate_sd.toFixed(2)}</b> monthly swing</span>`;
 }
 function renderBacktest(){
 bt=BT[mk];S=bt.strategies;
 $('bt-market-name').textContent=mk==='PJM'?'PJM AEP-Dayton Hub':'MISO Indiana Hub';
 $('bt-period').textContent=`${dateLabel(bt.period[0])}–${dateLabel(bt.period[1])}, 2026 (${bt.days} days, ${Math.round(bt.mwh).toLocaleString('en-US')} MWh)`;
 $('bt-results').innerHTML=order.map(([k,n])=>{const s=S[k];return `<article class="contract-result"><h3>${n}</h3><strong>${signedUsd(s.vs_budget_usd)}</strong><small>vs budget · total ${usd(s.cost_usd)}</small><small>$${s.rate_usd_mwh.toFixed(2)}/MWh average</small></article>`;}).join('');
 $('bt-table').innerHTML=order.map(([k,n])=>{const s=S[k];return `<tr><th scope="row">${n}</th><td>${s.price_exposed_pct.toFixed(0)}%</td><td>${signedUsd(s.vs_budget_usd)} (${pct(s.vs_budget_usd/(bt.budget_rate*bt.mwh)*100)})</td><td>$${s.monthly_rate_sd.toFixed(2)}/MWh</td><td>${s.monthly_rate_sd?`${s.worst_month} $${s.worst_month_rate.toFixed(2)}`:'—'}</td><td>${signedUsd(s.gas30_stress_usd)}</td></tr>`;}).join('');
 $('bt-fixed-rate').textContent=`$${bt.budget_rate.toFixed(2)}/MWh on all energy`;$('bt-block-rate').textContent=`$${bt.block_rate.toFixed(2)}/MWh`;
 const idx=S['Index plus adder'],blk=S['70 MW block plus index'];
 $('bt-verdict').innerHTML=`<b>Result:</b> fixed price was cheapest and exactly on budget. The 70 MW block cut the overrun by ${Math.round((1-blk.vs_budget_usd/idx.vs_budget_usd)*100)}% and its monthly swing by ${Math.round((1-blk.monthly_rate_sd/idx.monthly_rate_sd)*100)}%, while keeping ${blk.price_exposed_pct.toFixed(0)}% of energy at market prices. Full index paid ${signedUsd(idx.vs_budget_usd)} over budget, most of it in ${idx.worst_month} ($${idx.worst_month_rate.toFixed(2)}/MWh). <b>Lesson:</b> the more you lock, the smaller the surprise, in either direction.`;
 renderBlock();lineChart($('bt-chart'),order.map(([k,n,c])=>({name:n,color:c,values:S[k].monthly_rate,width:k==='Fixed price'?2:3,dash:k==='Fixed price'?'7 6':''})),{label:`Monthly effective energy rate by contract, ${mk} 2026`});
 }
 $('bt-block').addEventListener('input',renderBlock);
 const btMarket=$('bt-market');
 if(!BT.PJM){btMarket.value='MISO';btMarket.disabled=true;}
 btMarket.addEventListener('input',()=>{mk=btMarket.value;renderBacktest();});
 renderBacktest();
 const ins=H.in_sample_2025;
 $('bt-2025').textContent=`2025 check (in-sample): annual totals tie by construction, so only risk differs. Monthly swing: index $${ins.PJM['Index plus adder'].monthly_rate_sd.toFixed(2)} PJM / $${ins.MISO['Index plus adder'].monthly_rate_sd.toFixed(2)} MISO; 70 MW block $${ins.PJM['Block plus index'].monthly_rate_sd.toFixed(2)} / $${ins.MISO['Block plus index'].monthly_rate_sd.toFixed(2)}; fixed $0. A 100 MW block swings more than 90 MW because surplus off-peak energy is sold back at market prices.`;
 // 08 / Forward look: PJM is AEP Ohio's market; MISO is the comparison.
 const idx=SP['Index plus adder'],blk=SP['70 MW block plus index'];
 const cap=F.pjm_capacity_usd_mw_day,capDelta=(cap['2027/2028']-F.model_capacity_usd_mw_day)*F.capacity_mw*365;
 const shift=(hh['2027']-hh['2026'])*F.heat_rate*F.gas_response,exposedBlock=F.annual_mwh-F.block_mw*8760;
 $('next-stats').innerHTML=[
  ['CAPACITY, PJM 2027/28',signedUsd(capDelta),`Per year. Auction cleared $${cap['2027/2028'].toFixed(2)}/MW-day vs the model’s $${F.model_capacity_usd_mw_day} placeholder, on 75 MW.`],
  ['GAS OUTLOOK 2027',pct((hh['2027']/hh['2026']-1)*100),`EIA: $${hh['2027'].toFixed(2)}/MMBtu. Worth ${signedUsd(shift*exposedBlock)} on the 70 MW block structure, ${signedUsd(shift*F.annual_mwh)} if fully index.`],
  ['WINTER RISK',`$${idx.worst_month_rate.toFixed(0)}`,`Per MWh, unhedged, January 2026 (${mkP==='PJM'?'PJM AEP-Dayton Hub':'MISO'}). January was the costliest index month in both years.`]
 ].map(([k,v,n])=>`<div><span>${k}</span><strong>${v}</strong><small>${n}</small></div>`).join('');
 const steps=[
  ['Lock the base load before winter',`Hedge at least 70 MW (78% of energy) for 2027. In the 2026 backtest this cut the budget overrun from ${signedUsd(idx.vs_budget_usd)} to ${signedUsd(blk.vs_budget_usd)}. Request a fixed-price quote too; compare its premium with the swing it removes.`],
  ['Buy in layers, not on one day',`Split the hedge into 3–4 purchases over the next 6–12 months. This averages out the entry price, so no single market day sets the whole budget.`],
  ['Budget capacity at auction prices',`Add ${usd(capDelta)}/year to the PJM budget from June 2027. Capacity cleared at the cap for 2027/28 ($${cap['2027/2028'].toFixed(2)}) and 2028/29 ($${cap['2028/2029'].toFixed(0)}). Energy contracts do not hedge this charge.`],
  ['Don’t bet the budget on cheaper gas',`EIA expects gas ${pct((hh['2027']/hh['2026']-1)*100)} in 2027. But in 2026 gas fell ${pct(Math.abs(hh['2026']/hh['2025']-1)*100).replace('+','')} and power rose ${pct((p26/p25-1)*100)}. Leave only the unhedged ${blk.price_exposed_pct.toFixed(0)}% to benefit if gas falls.`],
  ['Plan on normal weather, stress the extremes',`Use the normal-weather shape (section 05) for months beyond the 15-day forecast. Grid demand grew about ${(adjGrowth/1000).toFixed(1)} GW in 2026, so peak-hour prices are likely to stay high: keep the 20% flexibility option for system peaks.`],
  ['Quote against both hubs',BT.PJM&&BT.MISO?`In 2026 the PJM AEP-Dayton Hub averaged $${price('PJM','weighted_price').toFixed(2)}/MWh, against $${price('MISO','weighted_price').toFixed(2)} at MISO Indiana Hub. Full index ran ${signedUsd(SP['Index plus adder'].vs_budget_usd)} over budget in PJM and ${signedUsd(BT.MISO.strategies['Index plus adder'].vs_budget_usd)} in MISO. Ask suppliers to quote the same block at both hubs before choosing a site.`:`Load PJM AEP-Dayton Hub 2026 hourly prices and rerun this backtest for the Ohio market before contracts are signed. Until then, the 2026 result is MISO only.`]];
 $('next-list').innerHTML=steps.map(([t,p])=>`<li><h5>${t}</h5><p>${p}</p></li>`).join('');
 renderHistory();
 const redraw=()=>{renderHistory();renderBacktest();};
 redraw();window.matchMedia('(max-width:800px)').addEventListener('change',redraw);
}
initHistory();
