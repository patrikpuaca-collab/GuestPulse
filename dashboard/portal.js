'use strict';
const el=id=>document.getElementById(id);
let snapshot=null, generation=0, currentUser=null;
function node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
function showSignIn(message=''){generation++;snapshot=null;currentUser=null;el('dashboard').hidden=true;el('signin').hidden=false;el('boot').hidden=true;el('login-status').textContent=message;for(const id of ['metrics','ratings','sentiment','daily'])el(id).replaceChildren();el('property-name').textContent='';el('identity').textContent='';el('notice').textContent=''}
async function api(path,body){
 const options={cache:'no-store',signal:AbortSignal.timeout(20000)};
 if(body!==undefined){options.method='POST';options.headers={'Content-Type':'application/json'};options.body=JSON.stringify(body)}
 const r=await fetch(path,options);let data={};try{data=await r.json()}catch{}
 if(!r.ok){const error=new Error(data.error||'Local service unavailable');error.status=r.status;throw error}return data
}
async function initialize(){
 try{const user=await api('/api/me');currentUser=user;el('signin').hidden=true;el('dashboard').hidden=false;el('boot').hidden=true;el('property-name').textContent=user.property_name;el('identity').textContent='Signed in as '+user.username;await refresh()}
 catch(e){showSignIn(e.status===401?'':e.message)}
}
el('login').addEventListener('submit',async e=>{
 e.preventDefault();const button=el('login-button');button.disabled=true;el('login-status').textContent='Signing in…';
 try{await api('/api/login',{username:el('username').value,password:el('password').value});el('password').value='';await initialize()}
 catch(e){el('password').value='';el('login-status').textContent=e.message}
 finally{button.disabled=false}
});
el('logout').addEventListener('click',async()=>{
 const button=el('logout');button.disabled=true;
 try{await api('/api/logout',{});showSignIn('Signed out.')}
 catch(e){el('notice').textContent='Unable to confirm sign-out. Retry before leaving the device.'}
 finally{button.disabled=false}
});
async function refresh(){
 const ticket=++generation;el('refresh').disabled=true;el('notice').textContent='Loading private analytics…';
 try{const data=await api('/api/summary');if(ticket!==generation)return;if(!currentUser||data.property_id!==currentUser.property_id||!Array.isArray(data.rows)||data.rows.some(r=>r.property_id!==currentUser.property_id))throw Error('Unexpected property response');snapshot=data;render()}
 catch(e){if(ticket!==generation)return;if(e.status===401)showSignIn('Session expired. Sign in again.');else{snapshot=null;for(const id of ['metrics','ratings','sentiment','daily'])el(id).replaceChildren();el('notice').textContent=e.message}}
 finally{el('refresh').disabled=false}
}
function render(){
 if(!snapshot)return;
 const start=new Date(snapshot.as_of+'T00:00:00Z');start.setUTCDate(start.getUTCDate()-Number(el('range').value)+1);
 const first=start.toISOString().slice(0,10), rows=snapshot.rows.filter(r=>r.day>=first&&r.day<=snapshot.as_of);
 const sum=(pred=()=>true)=>rows.reduce((n,r)=>n+(pred(r)?r.count:0),0),total=sum(),avg=total?rows.reduce((n,r)=>n+r.rating*r.count,0)/total:0;
 el('notice').textContent=(snapshot.mode==='fictional'?'Fictional demo':'Local synthetic database')+' · '+first+' to '+snapshot.as_of+' UTC';
 el('metrics').replaceChildren(...[['Feedback',total],['Average rating',total?avg.toFixed(2)+' / 5':'—'],['Urgent flags',sum(r=>r.urgent)],['Escalation flags',sum(r=>r.escalated)]].map(([label,val])=>{const box=node('article',undefined,'metric');box.append(node('small',label),node('strong',val));return box}));
 function bars(id,items){const max=Math.max(1,...items.map(x=>x[1]));el(id).replaceChildren(...items.map(([label,count])=>{const row=node('div',undefined,'bar'),progress=node('progress');progress.max=max;progress.value=count;progress.setAttribute('aria-label',label+': '+count);row.append(node('span',label),progress,node('strong',count));return row}))}
 bars('ratings',[5,4,3,2,1].map(r=>[r+' / 5',sum(x=>x.rating===r)]));
 bars('sentiment',[['Positive','happy'],['Neutral','neutral'],['Negative','unhappy']].map(([name,value])=>[name,sum(x=>x.sentiment===value)]));
 const days=new Map();for(const r of rows){const a=days.get(r.day)||[0,0,0];a[0]+=r.count;a[1]+=r.rating*r.count;a[2]+=r.urgent?r.count:0;days.set(r.day,a)}
 el('daily').replaceChildren(...[...days].sort((a,b)=>b[0].localeCompare(a[0])).slice(0,14).map(([day,a])=>{const tr=node('tr');for(const v of [day,a[0],(a[1]/a[0]).toFixed(2),a[2]])tr.append(node('td',v));return tr}));
 if(!days.size){const tr=node('tr'),td=node('td','No feedback in this period');td.colSpan=4;tr.append(td);el('daily').append(tr)}
}
el('refresh').addEventListener('click',refresh);el('range').addEventListener('change',render);initialize();
