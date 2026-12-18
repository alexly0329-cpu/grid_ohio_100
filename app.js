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
 for(const [name,coords] of [['Cleveland',[-81.6944,41.4993]],['Columbus',[-82.9988,39.9612]],['Cincinnati',[-84.512,39.1031]]]){
 const [x,y]=project(coords);map+=`<g><circle cx="${x}" cy="${y}" r="${name==='Cleveland'?14:8}" fill="none" stroke="#f4f2e9"/><circle cx="${x}" cy="${y}" r="3" fill="#e9fc82"/><text x="${x+20}" y="${y+4}" fill="#f4f2e9" font-family="Arial,sans-serif" font-size="16" letter-spacing="1">${name.toUpperCase()}</text>${name==='Cleveland'?`<text x="${x+20}" y="${y+25}" fill="#f4f2e9" font-family="monospace" font-size="11">GEOGRAPHIC FOCUS</text>`:''}</g>`;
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
 let nw;
 try{const r=await fetch('data/normal_load.json');if(!r.ok)throw new Error();nw=await r.json();}
 catch{$('nw-body').hidden=true;$('nw-pending').hidden=false;return;}
 const a=nw.annual,f=nw.fit,signed=v=>`${v>0?'+':v<0?'−':''}${Math.abs(v).toFixed(1)}`;
 $('nw-effect').innerHTML=`${signed(a.weather_effect_pct)}<span>%</span>`;
 $('nw-effect-note').textContent=`${Math.round(a.actual_gwh).toLocaleString('en-US')} GWh actual vs ${Math.round(a.normal_gwh).toLocaleString('en-US')} GWh normal, PJM AEP zone`;
 $('nw-peak').innerHTML=`${gw(a.normal_peak_mw)}<span> GW</span>`;
 $('nw-peak-note').textContent=`${a.normal_peak_when} EPT. 2025 actual peak: ${gw(a.actual_peak_mw)} GW, ${a.actual_peak_when}`;
 $('nw-error').innerHTML=`${f.holdout_mape_pct.toFixed(1)}<span>%</span>`;
 $('nw-error-note').textContent=`Mean absolute error on ${f.holdout_days} days kept out of the fit`;
 $('nw-fit').textContent=`Fit: ${f.fit_hours.toLocaleString('en-US')} matched hours, ${nw.meta.fit_years}; R² ${f.r2.toFixed(3)}. ${nw.meta.time}. Weather station: ${nw.meta.station}. Built ${nw.meta.created}.`;
 const svgFrame=(small)=>({w:small?600:1000,h:small?430:320,left:small?70:58,top:small?30:25,font:small?26:15});
 function renderShape(){
  const small=window.matchMedia('(max-width:800px)').matches,{w,h,left,top,font}=svgFrame(small);
  const right=w-25,bottom=h-55,m=+$('nw-month').value-1,kind=$('nw-day').value;
  const normal=nw.shape[`normal_${kind}`][m],actual=nw.shape[`actual_${kind}`][m];
  const all=[...normal,...actual].filter(v=>v>0),step=niceStep((Math.max(...all)-Math.min(...all))/1000||1)*1000;
  const lo=Math.floor(Math.min(...all)/step)*step,hi=Math.ceil(Math.max(...all)/step)*step;
  const x=i=>left+i*(right-left)/23,y=v=>bottom-(v-lo)/(hi-lo||1)*(bottom-top);
  let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${MONTH_NAMES[m]} ${kind} hourly load, normal weather versus 2025 actual">`;
  for(let t=lo;t<=hi+1;t+=step)svg+=`<line x1="${left}" y1="${y(t)}" x2="${right}" y2="${y(t)}" stroke="var(--chart-grid)"/><text x="4" y="${y(t)+5}" fill="var(--chart-text)" font-size="${font}">${gw(t)}</text>`;
  for(const [series,color,label] of [[actual,'var(--chart-actual)','2025 actual'],[normal,'var(--chart-normal)','Normal weather']]){
   svg+=`<polyline fill="none" stroke="${color}" stroke-width="${label==='Normal weather'?3:2}" ${label==='2025 actual'?'stroke-dasharray="7 6"':''} points="${series.map((v,i)=>`${x(i)},${y(v)}`).join(' ')}"/>`;
   series.forEach((v,i)=>svg+=`<circle cx="${x(i)}" cy="${y(v)}" r="${small?6:4}" fill="${color}"><title>${label}, HE ${i+1}: ${Math.round(v).toLocaleString('en-US')} MW</title></circle>`);
  }
  for(let i=0;i<24;i+=small?4:2)svg+=`<text x="${x(i)}" y="${h-16}" fill="var(--chart-text)" text-anchor="middle" font-size="${font}">HE ${i+1}</text>`;
  $('nw-shape').innerHTML=svg+'</svg>';
  const peakHe=normal.indexOf(Math.max(...normal))+1,gap=actual.reduce((s,v,i)=>s+v-normal[i],0)/24;
  $('nw-shape-title').textContent=`${MONTH_NAMES[m]} ${kind==='weekday'?'weekdays':'weekends'}: peak at HE ${peakHe}.`;
  const mo=nw.monthly[m];
  $('nw-shape-note').textContent=`Average ${kind==='weekday'?'weekday':'weekend and holiday'} hour in ${MONTH_NAMES[m]}. 2025 ran ${Math.abs(Math.round(gap)).toLocaleString('en-US')} MW ${gap>=0?'above':'below'} normal on average. Average temperature: ${mo.actual_temp_f}°F in 2025 vs ${mo.normal_temp_f}°F normal.`;
 }
 function renderMonthlyEffect(){
  const small=window.matchMedia('(max-width:800px)').matches,{w,h,left,top,font}=svgFrame(small);
  const right=w-25,bottom=h-55,vals=nw.monthly.map(r=>r.weather_effect_gwh);
  const step=niceStep(Math.max(...vals.map(Math.abs),1)*2),hi=Math.max(step,Math.ceil(Math.max(...vals)/step)*step),lo=Math.min(-step,Math.floor(Math.min(...vals)/step)*step);
  const y=v=>bottom-(v-lo)/(hi-lo)*(bottom-top),slot=(right-left)/12,bw=slot*.56;
  let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Monthly AEP zone energy, 2025 actual minus the normal-weather estimate">`;
  for(let t=lo;t<=hi+1e-9;t+=step)svg+=`<line x1="${left}" y1="${y(t)}" x2="${right}" y2="${y(t)}" stroke="var(--chart-grid)"${Math.abs(t)<1e-9?' stroke-width="2"':''}/><text x="4" y="${y(t)+5}" fill="var(--chart-text)" font-size="${font}">${Math.round(t)}</text>`;
  vals.forEach((v,i)=>{const x0=left+i*slot+(slot-bw)/2,top0=Math.min(y(v),y(0));svg+=`<rect x="${x0}" y="${top0}" width="${bw}" height="${Math.max(Math.abs(y(v)-y(0)),1)}" fill="${v>=0?'var(--data-bar)':'var(--chart-actual)'}"><title>${MONTH_NAMES[i]}: ${v>0?'+':''}${v.toLocaleString('en-US')} GWh vs normal</title></rect>`;if(!small||i%2===0)svg+=`<text x="${left+i*slot+slot/2}" y="${h-16}" fill="var(--chart-text)" text-anchor="middle" font-size="${font}">${MONTHS[i]}</text>`;});
  $('nw-monthly').innerHTML=svg+'</svg>';
  const big=nw.monthly.reduce((b,r)=>Math.abs(r.weather_effect_gwh)>Math.abs(b.weather_effect_gwh)?r:b);
  $('nw-monthly-note').textContent=`Bars above zero mean 2025 used more than the normal-weather estimate; below zero, less. Each gap mixes temperature with load growth during the year and model error. Largest gap: ${MONTH_NAMES[big.month-1]}, ${big.weather_effect_gwh>0?'+':''}${big.weather_effect_gwh.toLocaleString('en-US')} GWh (${big.actual_temp_f}°F actual vs ${big.normal_temp_f}°F normal). This gap is the volume a hedge sized to normal weather would have missed.`;
 }
 ['nw-month','nw-day'].forEach(id=>$(id).addEventListener('input',renderShape));
 const redraw=()=>{renderShape();renderMonthlyEffect();};
 redraw();window.matchMedia('(max-width:800px)').addEventListener('change',redraw);
}
initNormal();
