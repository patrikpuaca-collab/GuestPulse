'use strict';
const el=id=>document.getElementById(id);
let snapshot=null, generation=0, currentUser=null, exporting=false;
let inboxRows=[], inboxStaff=[], inboxRole=null, inboxGeneration=0;
let deliveryGeneration=0;
const FOLLOW_UP=Object.freeze({open:'Open',in_progress:'In progress',resolved:'Resolved'});
const DELIVERY_ERRORS=Object.freeze({smtp_unavailable:'Mailpit SMTP unavailable',smtp_refused:'SMTP rejected the message',
 unconfirmed:'Mailpit could not confirm one capture',worker_interrupted:'Worker interrupted before SMTP'});
function node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
const MODE_LABELS=Object.freeze({'fictional':'Fictional example dataset','synthetic-live':'Local synthetic database','linked-demo':'Connected offline demo · Rating-only triage · Resets on restart'});
function modeLabel(mode){return Object.hasOwn(MODE_LABELS,mode)?MODE_LABELS[mode]:null}
function matchesScope(data,user){return Boolean(user&&modeLabel(user.mode)&&data.mode===user.mode&&data.property_id===user.property_id&&Array.isArray(data.rows)&&data.rows.every(r=>r.property_id===user.property_id))}
function reportFilename(header,user){
 const match=(header||'').match(/^attachment; filename="([A-Za-z0-9_-]+\.csv)"$/);
 return match&&user&&modeLabel(user.mode)&&match[1].startsWith('guestpulse-'+user.property_id+'-'+user.mode+'-')?match[1]:null
}
function updateExport(){el('export').disabled=!snapshot||!currentUser||exporting||el('refresh').disabled||el('logout').disabled}
function clearAnalytics(){
 snapshot=null;
 for(const id of ['metrics','ratings','sentiment','daily'])el(id).replaceChildren();
 updateExport();
}
function propertyPath(user,path){return '/api/properties/'+encodeURIComponent(user.property_id)+path}
function showSignIn(message=''){generation++;snapshot=null;currentUser=null;clearInbox();el('inbox').hidden=true;el('dashboard').hidden=true;el('signin').hidden=false;el('boot').hidden=true;el('login-status').textContent=message;for(const id of ['metrics','ratings','sentiment','daily'])el(id).replaceChildren();el('property-name').textContent='';el('identity').textContent='';el('notice').textContent='';el('export-status').textContent='';el('refresh').disabled=false;updateExport()}
async function api(path,body){
 const options={cache:'no-store',signal:AbortSignal.timeout(20000)};
 if(body!==undefined){options.method='POST';options.headers={'Content-Type':'application/json'};options.body=JSON.stringify(body)}
 const r=await fetch(path,options);let data={};try{data=await r.json()}catch{}
 if(!r.ok){const error=new Error(data.error||'Local service unavailable');error.status=r.status;throw error}return data
}
async function initialize(){
 try{
  const user=await api('/api/me');
  if(!modeLabel(user.mode))throw Error('Unknown analytics source');
  currentUser=user;
  const picker=el('property');
  picker.replaceChildren(...user.properties.map(property=>{
   const option=node('option',property.name);
   option.value=property.id;
   return option;
  }));
  picker.value=user.property_id;
  picker.hidden=el('property-label').hidden=user.properties.length<2;
  el('signin').hidden=true;el('dashboard').hidden=false;el('boot').hidden=true;
  el('property-name').textContent=user.property_name;el('identity').textContent='Signed in as '+user.username;
  el('inbox').hidden=!user.inbox;
  el('inbox-storage').textContent={
   postgres:'Latest 100 synthetic submissions. Follow-up is saved in PostgreSQL.',
   persistent:'Saved locally between demo sessions.',
   temporary:'Feedback and status clear when this demo stops.'
  }[user.inbox]||'';
  await Promise.all([refresh(),refreshInbox()]);
 }
 catch(e){showSignIn(e.status===401?'':e.message)}
}
el('property').addEventListener('change',()=>{
 const chosen=currentUser?.properties.find(property=>property.id===el('property').value);
 if(!chosen||chosen.id===currentUser.property_id)return;
 currentUser={...currentUser,property_id:chosen.id,property_name:chosen.name};
 el('property-name').textContent=chosen.name;
 clearAnalytics();
 clearInbox();
 refresh();
 refreshInbox();
});
el('login').addEventListener('submit',async e=>{
 e.preventDefault();const button=el('login-button');button.disabled=true;el('login-status').textContent='Signing in…';
 try{await api('/api/login',{username:el('username').value,password:el('password').value});el('password').value='';await initialize()}
 catch(e){el('password').value='';el('login-status').textContent=e.message}
 finally{button.disabled=false}
});
el('logout').addEventListener('click',async()=>{
 const button=el('logout');button.disabled=true;updateExport();
 try{await api('/api/logout',{});showSignIn('Signed out.')}
 catch(e){el('notice').textContent='Unable to confirm sign-out. Retry before leaving the device.'}
 finally{button.disabled=false;updateExport()}
});
async function refresh(){
 const ticket=++generation;el('refresh').disabled=true;el('export-status').textContent='';updateExport();el('notice').textContent='Loading private analytics…';
 try{const data=await api(propertyPath(currentUser,'/summary'));if(ticket!==generation)return;if(!matchesScope(data,currentUser))throw Error('Unexpected analytics source or property');snapshot=data;render()}
 catch(e){if(ticket!==generation)return;if(e.status===401)showSignIn('Session expired. Sign in again.');else{clearAnalytics();el('notice').textContent=e.status===404?'Property unavailable. Reload to update your property list.':e.message}}
 finally{if(ticket===generation){el('refresh').disabled=false;updateExport()}}
}
function clearInbox(){
 inboxGeneration++;
 inboxRows=[];
 inboxStaff=[];
 inboxRole=null;
 el('inbox-items').replaceChildren();
 el('inbox-message').textContent='';
 el('inbox-empty').hidden=true;
 clearDeliveries();
}
function clearDeliveries(){
 deliveryGeneration++;
 el('deliveries').hidden=true;
 el('delivery-items').replaceChildren();
 el('delivery-message').textContent='';
}
async function retryDelivery(user,row,button){
 button.disabled=true;
 el('delivery-message').textContent='Queueing delivery retry…';
 try{
  await api(propertyPath(user,'/deliveries/'+row.id+'/retry'),{});
  if(currentUser===user)await refreshDeliveries(user,'Retry queued for the local worker.');
 }catch(error){
  if(currentUser!==user)return;
  if(error.status===401){showSignIn('Session expired. Sign in again.');return}
  await refreshDeliveries(user,error.message);
 }
}
async function refreshDeliveries(user,message=''){
 const ticket=++deliveryGeneration;
 el('deliveries').hidden=false;
 el('delivery-message').textContent='Loading delivery issues…';
 try{
  const data=await api(propertyPath(user,'/deliveries'));
  if(currentUser!==user||ticket!==deliveryGeneration)return;
  if(data.property_id!==user.property_id||!Array.isArray(data.rows)||!data.rows.every(row=>
   row.property_id===user.property_id&&/^[a-f0-9]{32}$/.test(row.id)&&['failed','uncertain'].includes(row.state))){
   throw Error('Unexpected complaint delivery response');
  }
  const rows=data.rows.map(row=>{
   const entry=node('li',undefined,'inbox-entry');
   const detail=node('div');
   const reason=Object.hasOwn(DELIVERY_ERRORS,row.last_error)?DELIVERY_ERRORS[row.last_error]:'No error recorded';
   detail.append(node('strong',row.state==='failed'?'Failed':'Uncertain'),
    node('p',reason+' · '+row.attempts+' attempts · Feedback received '+new Date(row.received_at).toLocaleString()),
    node('p','Inbox reference '+row.inbox_id,'delivery-reference'));
   if(row.state==='uncertain'){
    const uuid=row.id.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/,'$1-$2-$3-$4-$5');
    detail.append(node('p','Mailpit message ID guestpulse-complaint-'+uuid+'@example.invalid','delivery-reference'));
   }
   if(row.manual_retries)detail.append(node('p','Retry requested by '+row.last_retried_by+' · '+new Date(row.last_retried_at).toLocaleString()));
   if(row.state==='uncertain'||row.retryable!==true){
    detail.append(node('p',row.state==='uncertain'?'Held for review.':row.manual_retries?'Manual retry already used.':'Held for review.'));
   }
   entry.append(detail);
   if(row.state==='failed'&&row.retryable===true){
    const button=node('button','Queue retry','outline');
    button.type='button';
    button.setAttribute('aria-label','Queue retry for '+row.inbox_id);
    button.addEventListener('click',()=>retryDelivery(user,row,button));
    entry.append(button);
   }
   return entry;
  });
  el('delivery-items').replaceChildren(...rows);
  el('delivery-message').textContent=message||(!rows.length?'No failed or uncertain deliveries.':'');
 }catch(error){
  if(currentUser!==user||ticket!==deliveryGeneration)return;
  if(error.status===401){showSignIn('Session expired. Sign in again.');return}
  el('delivery-items').replaceChildren();
  el('delivery-message').textContent=error.message;
  if([403,404].includes(error.status))clearDeliveries();
 }
}
function inboxEditor(row,{field,current,options,label,button,suffix,message}){
 const form=node('form',undefined,'inbox-action');
 const select=node('select');
 select.setAttribute('aria-label',label);
 for(const [value,text,disabled] of options){
  const option=node('option',text);
  option.value=value;
  option.disabled=Boolean(disabled);
  select.append(option);
 }
 select.value=current;
 const save=node('button',button,'outline');
 save.type='submit';save.disabled=true;
 select.addEventListener('change',()=>{save.disabled=select.value===current});
 form.addEventListener('submit',async event=>{
  event.preventDefault();
  if(save.disabled)return;
  const user=currentUser;
  save.disabled=true;select.disabled=true;
  try{
   const value=field==='assignee'&&!select.value?null:select.value;
   await api(propertyPath(user,'/inbox/'+row.id+suffix),{[field]:value,revision:row.revision});
   if(currentUser===user)await refreshInbox(message);
  }catch(error){
   if(currentUser!==user)return;
   if(error.status===401)showSignIn('Session expired. Sign in again.');
   else if([400,403,404,409].includes(error.status))await refreshInbox(error.message);
   else{el('inbox-message').textContent=error.message;select.disabled=false;save.disabled=false}
  }
 });
 form.append(select,save);
 return form;
}
function inboxHistory(row,user){
 const details=node('details',undefined,'inbox-history');
 const message=node('p');
 message.setAttribute('role','status');
 const list=node('ol');
 const more=node('button','Load older changes','outline');
 more.type='button';more.hidden=true;
 let requested=false, before=null;
 async function load(){
  more.disabled=true;
  message.textContent='Loading history…';
  try{
   const query=before===null?'':'?before='+encodeURIComponent(before);
   const data=await api(propertyPath(user,'/inbox/'+row.id+'/history'+query));
   if(currentUser!==user||!details.isConnected)return;
   if(data.property_id!==user.property_id||data.id!==row.id||!Array.isArray(data.rows))throw Error('Unexpected status history');
   for(const change of data.rows){
    const time=new Date(change.changed_at).toLocaleString();
    list.append(node('li',FOLLOW_UP[change.previous_status]+' → '+FOLLOW_UP[change.status]+' · '+change.changed_by+' · '+time));
   }
   before=data.next_before;
   more.textContent='Load older changes';
   more.hidden=before===null;
   message.textContent=list.childElementCount?'':'No status changes recorded.';
  }catch(error){
   if(currentUser!==user||!details.isConnected)return;
   if(error.status===401){showSignIn('Session expired. Sign in again.');return}
   if(error.status===404){list.replaceChildren();more.hidden=true}
   else{more.textContent='Retry loading history';more.hidden=false}
   message.textContent=error.message;
  }finally{more.disabled=false}
 }
 details.addEventListener('toggle',()=>{
  if(details.open&&!requested){requested=true;load()}
 });
 more.addEventListener('click',load);
 details.append(node('summary','Status history'),message,list,more);
 return details;
}
function renderInbox(){
 const filter=el('inbox-filter').value;
 const rows=inboxRows.filter(row=>!filter||row.status===filter);
 el('inbox-empty').hidden=!inboxRows.length||!!rows.length;
 el('inbox-items').replaceChildren(...rows.map(row=>{
  const entry=node('li',undefined,'inbox-entry');
  const details=node('div');
  const rating=node('strong',row.rating+' / 5');
  const date=new Date(row.received_at).toLocaleString();
  const flagged=row.flagged??row.rating<=2;
  details.append(rating,node('p',date+' · '+row.language.toUpperCase()+(flagged?' · Flagged for follow-up':'')));
  if(row.updated_at)details.append(node('p','Updated by '+row.updated_by+' · '+new Date(row.updated_at).toLocaleString()));
  const actions=node('div',undefined,'inbox-actions');
  if(inboxRole==='editor'){
   actions.append(inboxEditor(row,{
    field:'status',current:row.status,options:Object.entries(FOLLOW_UP),
    label:'Status for '+date+', '+row.rating+' out of 5',button:'Save status',suffix:'',message:'Status saved.'
   }));
  }else{
   details.append(node('p','Follow-up status: '+FOLLOW_UP[row.status]));
  }
  if(currentUser.inbox==='postgres'){
   const assignee=row.assigned_to||'';
   if(inboxRole==='editor'){
    const options=[['','Unassigned'],...inboxStaff.map(name=>[name,name])];
    if(assignee&&!inboxStaff.includes(assignee))options.push([assignee,assignee+' (unavailable for assignment)',true]);
    actions.append(inboxEditor(row,{
     field:'assignee',current:assignee,options,label:'Assigned staff for '+date+', '+row.rating+' out of 5',
     button:'Save assignment',suffix:'/assignment',message:'Assignment saved.'
    }));
   }else{
    details.append(node('p',assignee?'Assigned to '+assignee:'Unassigned'));
   }
   details.append(inboxHistory(row,currentUser));
  }
  entry.append(details);
  if(actions.childElementCount)entry.append(actions);
  return entry;
 }));
}
async function refreshInbox(message=''){
 const user=currentUser;
 if(!user?.inbox)return;
 const ticket=++inboxGeneration;
 el('inbox-message').textContent='Loading feedback…';
 try{
  const data=await api(propertyPath(user,'/inbox'));
  if(currentUser!==user||ticket!==inboxGeneration)return;
  if(data.property_id!==user.property_id||!['editor','viewer'].includes(data.follow_up_role)||!Array.isArray(data.rows)||
     !data.rows.every(row=>row.property_id===user.property_id&&/^[a-f0-9]{32}$/.test(row.id)&&Object.hasOwn(FOLLOW_UP,row.status))){
   throw Error('Unexpected feedback inbox response');
  }
  if(user.inbox==='postgres'&&(!Array.isArray(data.assignable_staff)||!data.assignable_staff.every(
   name=>typeof name==='string'&&/^[a-z0-9][a-z0-9_.-]{2,39}$/.test(name)))){
   throw Error('Unexpected property staff list');
  }
  inboxStaff=data.assignable_staff||[];
  inboxRole=data.follow_up_role;
  inboxRows=data.rows;
  renderInbox();
  el('inbox-message').textContent=message||(!inboxRows.length?'No feedback yet. Submit a fictional rating to try the inbox.':
   inboxRole==='viewer'?'Read-only access for this property.':'');
  if(user.inbox==='postgres'&&data.delivery_operator===true)await refreshDeliveries(user);
  else clearDeliveries();
 }catch(error){
  if(currentUser!==user||ticket!==inboxGeneration)return;
  if(error.status===401){showSignIn('Session expired. Sign in again.');return}
  clearInbox();
  el('inbox-message').textContent=error.message;
 }
}
async function exportCSV(){
 if(el('export').disabled)return;
 const ticket=generation, user=currentUser, days=Number(el('range').value);
 if(![7,30,90].includes(days))return;
 const stillCurrent=()=>ticket===generation&&user===currentUser&&!el('logout').disabled;
 exporting=true;updateExport();el('export-status').textContent='Preparing aggregate CSV…';
 try{
  const response=await fetch(propertyPath(user,'/report.csv?days='+days),{cache:'no-store',signal:AbortSignal.timeout(20000)});
  if(!stillCurrent())return;
  if(response.status===401){showSignIn('Session expired. Sign in again.');return}
  if(response.status===404){clearAnalytics();el('notice').textContent='Property unavailable. Reload to update your property list.';el('export-status').textContent='';return}
  if(!response.ok||!(response.headers.get('Content-Type')||'').startsWith('text/csv;'))throw Error('Report unavailable. Try again.');
  const filename=reportFilename(response.headers.get('Content-Disposition'),user);
  if(!filename)throw Error('Unexpected report response.');
  const blob=await response.blob();
  if(!stillCurrent())return;
  if(blob.size>500000)throw Error('Unexpected report size.');
  const url=URL.createObjectURL(blob),link=node('a');
  link.href=url;link.download=filename;document.body.append(link);
  try{link.click()}finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)}
  el('export-status').textContent='CSV prepared for download. Keep it private.';
 }catch(e){if(stillCurrent())el('export-status').textContent='Unable to prepare CSV. Try again.'}
 finally{exporting=false;updateExport()}
}
function shiftDay(day,offset){
 const date=new Date(day+'T00:00:00Z');date.setUTCDate(date.getUTCDate()+offset);return date.toISOString().slice(0,10)
}
function periodStats(rows,first,last){
 const selected=rows.filter(r=>r.day>=first&&r.day<=last);
 const total=selected.reduce((n,r)=>n+r.count,0);
 return {rows:selected,total,average:total?selected.reduce((n,r)=>n+r.rating*r.count,0)/total:null,
  urgent:selected.reduce((n,r)=>n+(r.urgent?r.count:0),0),escalated:selected.reduce((n,r)=>n+(r.escalated?r.count:0),0)}
}
function periodComparison(rows,asOf,days){
 const start=shiftDay(asOf,1-days),current=periodStats(rows,start,asOf);
 // The server returns only 90 UTC days; never compare against an incomplete prior window.
 if(days*2>90)return {start,current,previous:null};
 const previousEnd=shiftDay(start,-1),previousStart=shiftDay(start,-days);
 return {start,current,previous:periodStats(rows,previousStart,previousEnd),previousStart,previousEnd}
}
function comparisonForMode(rows,asOf,days,mode){
 const result=periodComparison(rows,asOf,days);
 if(mode==='linked-demo')return {...result,previous:null,previousStart:null,previousEnd:null};
 return result
}
function changeText(current,previous,decimals=0){
 if(current===null||previous===null)return 'Previous period: '+(previous===null?'no feedback':previous.toFixed(decimals));
 const delta=Number((current-previous).toFixed(decimals));
 return 'Previous: '+previous.toFixed(decimals)+' · '+(delta>0?'+':'')+delta.toFixed(decimals)+' change'
}
function render(){
 if(!snapshot)return;
 const comparison=comparisonForMode(snapshot.rows,snapshot.as_of,Number(el('range').value),snapshot.mode);
 const {start:first,current,previous}=comparison,rows=current.rows,total=current.total,avg=current.average;
 const sum=(pred=()=>true)=>rows.reduce((n,r)=>n+(pred(r)?r.count:0),0);
 const periodLabel=snapshot.mode==='linked-demo'?' · Previous-period comparison unavailable':previous?' · Compared with '+comparison.previousStart+' to '+comparison.previousEnd+' UTC':' · Previous period unavailable (90-day data window)';
 const sourceLabel=currentUser?.inbox==='persistent'?'Connected offline demo · Rating-only triage · Saved between sessions':modeLabel(snapshot.mode);
 el('notice').textContent=sourceLabel+' · '+first+' to '+snapshot.as_of+' UTC'+periodLabel+' · Today may be partial';
 el('metrics').replaceChildren(...[
  ['Feedback',total,current.total,previous?.total,0],
  ['Average rating',avg===null?'—':avg.toFixed(2)+' / 5',avg,previous?.average,2],
  ['Urgent flags',current.urgent,current.urgent,previous?.urgent,0],
  ['Escalation flags',current.escalated,current.escalated,previous?.escalated,0]
 ].map(([label,val,now,prior,decimals])=>{const box=node('article',undefined,'metric');box.append(node('small',label),node('strong',val));if(previous)box.append(node('small',changeText(now,prior,decimals)));return box}));
 function bars(id,items){const max=Math.max(1,...items.map(x=>x[1]));el(id).replaceChildren(...items.map(([label,count])=>{const row=node('div',undefined,'bar'),progress=node('progress');progress.max=max;progress.value=count;progress.setAttribute('aria-label',label+': '+count);row.append(node('span',label),progress,node('strong',count));return row}))}
 bars('ratings',[5,4,3,2,1].map(r=>[r+' / 5',sum(x=>x.rating===r)]));
 bars('sentiment',[['Positive','happy'],['Neutral','neutral'],['Negative','unhappy']].map(([name,value])=>[name,sum(x=>x.sentiment===value)]));
 const days=new Map();for(const r of rows){const a=days.get(r.day)||[0,0,0];a[0]+=r.count;a[1]+=r.rating*r.count;a[2]+=r.urgent?r.count:0;days.set(r.day,a)}
 el('daily').replaceChildren(...[...days].sort((a,b)=>b[0].localeCompare(a[0])).slice(0,14).map(([day,a])=>{const tr=node('tr');for(const v of [day,a[0],(a[1]/a[0]).toFixed(2),a[2]])tr.append(node('td',v));return tr}));
 if(!days.size){const tr=node('tr'),td=node('td','No feedback in this period');td.colSpan=4;tr.append(td);el('daily').append(tr)}
}
el('inbox-filter').addEventListener('change',renderInbox);
el('export').addEventListener('click',exportCSV);
el('refresh').addEventListener('click',()=>{refresh();refreshInbox()});
el('range').addEventListener('change',render);
initialize();
