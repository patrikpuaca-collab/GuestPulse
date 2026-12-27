'use strict';
const el=id=>document.getElementById(id);
let property=null, pending=null, finished=false;
function consent(){
 const on=el('invite').checked||el('contact').checked;
 el('email-block').hidden=!on;el('email').required=on;
 if(!on)el('email').value='';
}
el('invite').addEventListener('change',consent);el('contact').addEventListener('change',consent);
async function start(){
 try{
  const response=await fetch('/api/properties',{cache:'no-store'});
  if(!response.ok)throw Error();
  const data=await response.json(), id=new URLSearchParams(location.search).get('property');
  if(!id||!Object.hasOwn(data.properties,id))throw Error('Choose a known property link from the pilot guide.');
  property=id;el('property').textContent=data.properties[id].name;
  el('mode').textContent=data.mode==='synthetic-live'?'Synthetic live test — local workflow and Mailpit only.':'Demo — inputs are validated but never stored or sent.';
  el('fields').disabled=false;el('submit').disabled=false;
 }catch(error){el('property').textContent='Property not available';el('mode').textContent=error.message||'Local server unavailable.'}
}
el('form').addEventListener('submit',async e=>{
 e.preventDefault();if(!property||finished)return;
 if(!pending){
  const rating=el('form').querySelector('input[name=rating]:checked');
  if(!rating)return;
  pending={property_id:property,event_id:crypto.randomUUID(),rating:Number(rating.value),feedback_text:el('comment').value,language:el('language').value,guest_email:el('email').value,review_invite_consent:el('invite').checked,contact_consent:el('contact').checked};
 }
 el('fields').disabled=true;el('submit').disabled=true;el('status').textContent='Submitting test…';
 try{
  const r=await fetch('/api/feedback',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(pending),signal:AbortSignal.timeout(25000)});
  if(r.status===429||r.status===503){el('status').textContent='Local service busy. Wait before retrying the same submission.';el('submit').textContent='Retry same submission';return;}
  const d=await r.json();
  if(r.status===400){pending=null;el('fields').disabled=false;el('status').textContent=d.error;return;}
  if(!r.ok||!['demo','processed','duplicate_suppressed'].includes(d.status))throw Error();
  finished=true;pending=null;el('form').reset();consent();el('status').textContent=d.status==='demo'?'Demo complete. Nothing was stored or sent.':'Test accepted by the local workflow. Thank you!';el('restart').hidden=false;el('submit').textContent='Test completed';
 }catch{el('status').textContent='Outcome unknown. Retry the identical submission; this preserves its event ID.';el('submit').textContent='Retry same submission';}
 finally{el('submit').disabled=finished}
});
el('restart').addEventListener('click',()=>{finished=false;pending=null;el('form').reset();consent();el('fields').disabled=false;el('submit').disabled=false;el('submit').textContent='Submit feedback / Pošalji';el('restart').hidden=true;el('status').textContent='';});
start();
