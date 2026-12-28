'use strict';
const byId=id=>document.getElementById(id);
const labels={en:'English',hr:'Croatian',de:'German',it:'Italian',es:'Spanish',ja:'Japanese'};
const names={villa_adriatic_01:'Villa Adriatic',hotel_lavanda:'Hotel Lavanda',marina_boutique:'Marina Boutique'};
const dateKey=d=>d.toISOString().slice(0,10);
const offset=(d,n)=>new Date(d.getTime()+n*86400000);
let rows=[], live=false, anchor='';
// The deterministic sample is fictional and never sent to any backend.
function demo(){
 const end=new Date(); end.setUTCHours(0,0,0,0);
 const result=[]; let i=0;
 for(let d=89;d>=0;d--) for(const property of Object.keys(names)){
  for(let j=0;j<2+(d+i)%5;j++){
   const k=(i*17+d*13+j*3)%100; const rating=k<6?1:k<13?2:k<26?3:k<60?4:5;
   const sentiment=rating<=2?'unhappy':rating===3?'neutral':'happy';
   result.push({day:dateKey(offset(end,-d)),property_id:property,rating,sentiment,urgent:rating===1&&i%3===0,escalated:rating<=2,eligible:i%8!==0,language:['en','en','de','hr','it','en','es','ja'][i%8],count:1});i++;
  }
 }return {rows:result,as_of:dateKey(end)};
}
function sum(list,predicate=()=>true){return list.reduce((n,r)=>n+(predicate(r)?r.count:0),0)}
function propertyName(v){return names[v]||v.replace(/[_-]/g,' ')}
function setStatus(title,detail,error=false){
 const el=byId('status');el.replaceChildren();el.className='notice'+(error?' error':'');
 const dot=document.createElement('span');dot.className='dot';const strong=document.createElement('strong');strong.textContent=title;const span=document.createElement('span');span.textContent=detail;el.append(dot,strong,span)
}
function updateDataset(data,mode){
 rows=data.rows;anchor=data.as_of;live=mode;
 const property=byId('property'); property.replaceChildren(new Option('All properties','all'));
 [...new Set(rows.map(r=>r.property_id))].sort().forEach(p=>property.add(new Option(propertyName(p),p)));
 byId('mode').textContent=live?'Use demo data':'Connect local data';
 render();
}
function selected(){
 const property=byId('property').value, range=byId('range').value;
 const start=range==='all'?'':dateKey(offset(new Date(anchor+'T00:00:00Z'),-Number(range)+1));
 return rows.filter(r=>(property==='all'||r.property_id===property)&&(!start||r.day>=start)&&r.day<=anchor);
}
function metric(label,value,detail,icon){
 const item=document.createElement('article');item.className='metric';const head=document.createElement('div');head.className='metric-label';head.textContent=label;
 const mark=document.createElement('span');mark.className='metric-icon';mark.textContent=icon;head.append(mark);
 const v=document.createElement('div');v.className='metric-value';v.textContent=value;
 const d=document.createElement('div');d.className='metric-detail';d.textContent=detail;item.append(head,v,d);return item;
}
function barRow(title,count,max,cls){
 const row=document.createElement('div');row.className=cls;const label=document.createElement('span');label.textContent=title;
 const track=document.createElement('div');track.className='track';const fill=document.createElement('span');fill.style.width=(max?100*count/max:0)+'%';track.append(fill);
 const val=document.createElement('strong');val.textContent=count;row.append(label,track,val);return row;
}
function render(){
 const data=selected(), total=sum(data), positives=sum(data,r=>r.sentiment==='happy'), urgent=sum(data,r=>r.urgent), escalated=sum(data,r=>r.escalated), eligible=sum(data,r=>r.eligible);
 const avg=total?data.reduce((n,r)=>n+r.rating*r.count,0)/total:0;
 const pct=n=>total?Math.round(n/total*100)+'%':'—';
 byId('metrics').replaceChildren(metric('Guest feedback',total.toLocaleString(),'Unique stored feedback events','◫'),metric('Average rating',total?avg.toFixed(2)+' / 5':'—',pct(positives)+' positive sentiment','★'),metric('Review eligible',pct(eligible),eligible+' consented review invitations','✓'),metric('Urgent feedback',urgent,escalated+' manager escalation flags','!'));
 byId('asof').textContent=(live?'Database snapshot':'Fictional snapshot')+' · '+anchor+' UTC';
 const range=byId('range').value;
 const first=range==='all'?(data.map(r=>r.day).sort()[0]||anchor):dateKey(offset(new Date(anchor+'T00:00:00Z'),-Number(range)+1));
 const days=Math.max(1,Math.round((new Date(anchor)-new Date(first))/86400000)+1),step=Math.max(1,Math.ceil(days/45));
 const bins=Array.from({length:Math.ceil(days/step)},(_,i)=>({day:dateKey(offset(new Date(first+'T00:00:00Z'),i*step)),happy:0,neutral:0,unhappy:0}));
 for(const r of data){const idx=Math.floor((new Date(r.day)-new Date(first))/86400000/step);if(bins[idx])bins[idx][r.sentiment]+=r.count}
 const max=Math.max(1,...bins.map(b=>b.happy+b.neutral+b.unhappy));const graph=byId('trend');graph.replaceChildren();graph.setAttribute('aria-label',total+' feedback events: '+positives+' positive, '+sum(data,r=>r.sentiment==='neutral')+' neutral, '+sum(data,r=>r.sentiment==='unhappy')+' negative.');
 for(const b of bins){const bar=document.createElement('div');bar.className='bar';bar.title=b.day+': '+(b.happy+b.neutral+b.unhappy)+' events';for(const cls of ['unhappy','neutral','happy']){const part=document.createElement('span');part.className=cls;part.style.height=(100*b[cls]/max)+'%';bar.append(part)}graph.append(bar)}
 byId('trend-axis').replaceChildren(...[first,anchor].map(d=>{const s=document.createElement('span');s.textContent=d;return s}));
 const ratingCounts=[5,4,3,2,1].map(r=>[r,sum(data,x=>x.rating===r)]);byId('ratings').replaceChildren(...ratingCounts.map(([r,n])=>barRow(r+' ★',n,Math.max(1,...ratingCounts.map(x=>x[1])),'rating-row')));
 byId('attention-count').textContent=escalated+' flagged';
 const props=[...new Set(data.map(r=>r.property_id))].map(p=>{const a=data.filter(r=>r.property_id===p);return[p,sum(a,r=>r.escalated),sum(a,r=>r.urgent),sum(a)]}).sort((a,b)=>b[2]-a[2]||b[1]-a[1]);
 const tbody=byId('attention-rows');tbody.replaceChildren();
 for(const [p,e,u,t] of props){const tr=document.createElement('tr');[propertyName(p),e,u,t].forEach((value,i)=>{const td=document.createElement('td');td.textContent=value;if(i===2&&u)td.className='urgent';tr.append(td)});tbody.append(tr)}
 if(!props.length){const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=4;td.className='empty';td.textContent='No feedback in this period';tr.append(td);tbody.append(tr)}
 const langs=Object.keys(labels).map(l=>[l,sum(data,r=>r.language===l)]).filter(x=>x[1]).sort((a,b)=>b[1]-a[1]);
 byId('languages').replaceChildren(...langs.map(([l,n])=>barRow(labels[l],n,Math.max(1,...langs.map(x=>x[1])),'language-row')));
 if(!langs.length){const p=document.createElement('p');p.className='empty';p.textContent='No language data in this period';byId('languages').append(p)}
}
async function toggleMode(){
 if(live){updateDataset(demo(),false);setStatus('Demo mode','All sample data is fictional.');return}
 const btn=byId('mode');btn.disabled=true;btn.textContent='Connecting…';
 try{
  const res=await fetch('/api/summary',{cache:'no-store',signal:AbortSignal.timeout(20000)});
  if(!res.ok)throw Error('Local database unavailable');
  const data=await res.json();
  if(!Array.isArray(data.rows)||!/^\d{4}-\d{2}-\d{2}$/.test(data.as_of))throw Error('Unexpected response');
  updateDataset(data,true);setStatus('Local data','Connected to the locally running PostgreSQL database. Aggregated counts only.');
 }catch{setStatus('Demo mode','Local database unavailable. Start dashboard/server.py with --live and Docker Compose.',true);btn.textContent='Connect local data'}
 finally{btn.disabled=false}
}
function exportCsv(){
 const field=v=>'"'+String(v).replace(/^[\s]*[=+@-]/,m=>"'"+m).replace(/"/g,'""')+'"';
 const aggregate=new Map();
 for(const r of selected()){const key=r.day+'|'+r.property_id;const a=aggregate.get(key)||[r.day,r.property_id,0,0,0,0,0,0];a[2]+=r.count;a[3]+=r.count*r.rating;a[4]+=r.sentiment==='happy'?r.count:0;a[5]+=r.eligible?r.count:0;a[6]+=r.escalated?r.count:0;a[7]+=r.urgent?r.count:0;aggregate.set(key,a)}
 const lines=[['day','property','feedback_count','average_rating','positive','review_eligible','escalated','urgent'],...[...aggregate.values()].sort((a,b)=>a[0].localeCompare(b[0])||a[1].localeCompare(b[1])).map(a=>[a[0],a[1],a[2],(a[3]/a[2]).toFixed(2),...a.slice(4)])];
 const blob=new Blob([lines.map(a=>a.map(field).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'});const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download='guestpulse-'+(live?'local':'fictional')+'-'+anchor+'.csv';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
}
byId('property').addEventListener('change',render);byId('range').addEventListener('change',render);byId('mode').addEventListener('click',toggleMode);byId('export').addEventListener('click',exportCsv);updateDataset(demo(),false);
