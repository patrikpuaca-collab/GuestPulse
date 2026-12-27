'use strict';
const el=id=>document.getElementById(id);
const topicNames={cleanliness:'Cleanliness',noise:'Noise',maintenance:'Maintenance',service:'Service',wifi:'Wi-Fi',food:'Food & breakfast'};
let report=null, draftReady=false;
function resetApproval(){el('approve').checked=false;el('copy').disabled=true;el('draft-badge').textContent='Not reviewed'}
function invalidateDraft(){draftReady=false;resetApproval();el('approve').disabled=true;el('response').value='';el('draft-status').textContent='Details changed. Generate a new draft.'}
for(const id of ['language','rating','engine','topics'])el(id).addEventListener('change',invalidateDraft);
el('response').addEventListener('input',()=>{resetApproval();el('approve').disabled=!draftReady||!el('response').value.trim()});
el('approve').addEventListener('change',()=>{const approved=draftReady&&el('approve').checked&&!!el('response').value.trim();el('copy').disabled=!approved;el('draft-badge').textContent=approved?'Approved to copy':'Not reviewed'});
el('generate').addEventListener('click',async()=>{
 const button=el('generate');button.disabled=true;invalidateDraft();el('draft-status').textContent='Generating…';
 const controls=[el('language'),el('rating'),el('engine'),...el('topics').querySelectorAll('input')];controls.forEach(c=>c.disabled=true);
 try{
  const parameters={language:el('language').value,rating:Number(el('rating').value),engine:el('engine').value,topics:[...el('topics').querySelectorAll('input:checked')].map(c=>c.value)};
  const res=await fetch('/api/draft',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(parameters),signal:AbortSignal.timeout(45000)});
  if(!res.ok)throw Error('Generation failed');
  const data=await res.json();if(typeof data.draft!=='string'||!data.draft.trim())throw Error('Empty draft');
  el('response').value=data.draft;draftReady=true;el('approve').disabled=false;
  el('draft-status').textContent=data.source==='ollama'?'Local AI draft — check every claim.':data.fallback?'Local model unavailable; translated template used.':'Translated template draft — edit as needed.';
 }catch{el('draft-status').textContent='Unable to generate. Start the local dashboard server and retry.'}
 finally{controls.forEach(c=>c.disabled=false);button.disabled=false}
});
el('copy').addEventListener('click',async()=>{if(!draftReady||!el('approve').checked||!el('response').value.trim())return;try{await navigator.clipboard.writeText(el('response').value);el('draft-status').textContent='Approved draft copied. No message sent.'}catch{el('draft-status').textContent='Clipboard unavailable. Select and copy the approved text manually.'}});
function node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
function clearReport(){report=null;el('download').disabled=true;el('report-metrics').replaceChildren();el('report-rows').replaceChildren();el('report-topics').replaceChildren();el('report-source').textContent=''}
for(const id of ['month','source'])el(id).addEventListener('change',()=>{clearReport();el('report-status').textContent='Selections changed. Generate a report.'});
function renderReport(data){
 const rows=data.rows,total=rows.reduce((n,r)=>n+r.feedback_count,0),rating=total?rows.reduce((n,r)=>n+r.feedback_count*Number(r.average_rating),0)/total:0;
 const metrics=[['Feedback',total],['Approx. average rating',total?rating.toFixed(2)+' / 5':'—'],['Escalation flags',rows.reduce((n,r)=>n+r.escalated,0)],['Urgent flags',rows.reduce((n,r)=>n+r.urgent,0)]];
 el('report-metrics').replaceChildren(...metrics.map(([label,value])=>{const box=node('article',undefined,'metric');box.append(node('div',label,'metric-label'),node('div',value,'metric-value'));return box}));
 const topics=Object.keys(topicNames).map(key=>[key,rows.reduce((n,r)=>n+r[key],0)]).sort((a,b)=>b[1]-a[1]);const max=Math.max(1,...topics.map(x=>x[1]));el('report-topics').replaceChildren(...topics.map(([key,n])=>{const row=node('div',undefined,'language-row'),track=node('div',undefined,'track'),fill=node('span');fill.style.width=100*n/max+'%';track.append(fill);row.append(node('span',topicNames[key]),track,node('strong',n));return row}));
 el('report-rows').replaceChildren(...rows.map(r=>{const tr=node('tr');for(const v of [r.property_id,r.feedback_count,r.average_rating,r.urgent])tr.append(node('td',v));return tr}));
 el('report-source').textContent=data.source==='local'?'Local aggregate data':'Fictional sample';el('report-status').textContent=data.month+' UTC · '+(total?'Topic matches are not verified complaints. Current month may be partial.':'No feedback in this period.');el('download').disabled=false;
}
async function loadReport(){
 clearReport();const button=el('load');button.disabled=true;el('month').disabled=true;el('source').disabled=true;el('report-status').textContent='Loading…';
 try{const params=new URLSearchParams({month:el('month').value,source:el('source').value});const res=await fetch('/api/monthly?'+params,{signal:AbortSignal.timeout(20000),cache:'no-store'});if(!res.ok)throw Error('Unavailable');const data=await res.json();if(!Array.isArray(data.rows))throw Error('Invalid report');renderReport(data);report=data}
 catch{clearReport();el('report-status').textContent='Report unavailable. For local data, start server.py --live and Docker Compose.'}
 finally{button.disabled=false;el('month').disabled=false;el('source').disabled=false}
}
el('load').addEventListener('click',loadReport);
el('download').addEventListener('click',()=>{if(!report)return;const lines=['GuestPulse monthly report — '+report.month+' UTC ('+report.source+')','Topic counts are keyword mentions in ratings 1–3, not verified complaints. Categories may overlap.'];for(const r of report.rows){lines.push('',r.property_id+': '+r.feedback_count+' feedback, '+r.average_rating+'/5 average; '+r.escalated+' escalations; '+r.urgent+' urgent',Object.keys(topicNames).map(k=>topicNames[k]+': '+r[k]).join('; '))}const url=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/plain;charset=utf-8'}));const a=node('a');a.href=url;a.download='guestpulse-'+report.source+'-'+report.month+'.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)});
const now=new Date();el('month').value=new Date(Date.UTC(now.getUTCFullYear(),now.getUTCMonth()-1,1)).toISOString().slice(0,7);loadReport();
