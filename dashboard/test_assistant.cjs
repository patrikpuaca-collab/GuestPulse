'use strict';
// DOM stub for draft approval and report behavior; not a visual browser test.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
class El{constructor(){this.value='';this.checked=false;this.disabled=false;this.handlers={};this.children=[];this.style={};this.textContent=''}addEventListener(k,f){this.handlers[k]=f}append(...v){this.children.push(...v)}replaceChildren(...v){this.children=v}querySelectorAll(q){return q==='input:checked'?topics.filter(t=>t.checked):topics}click(){}}
const ids={};for(const id of ['language','rating','engine','topics','approve','copy','draft-badge','response','draft-status','generate','download','report-metrics','report-rows','report-topics','report-source','month','source','report-status','load'])ids[id]=new El();
const topics=[Object.assign(new El(),{value:'noise',checked:true})];ids.language.value='en';ids.rating.value='2';ids.engine.value='template';ids.source.value='demo';
let copied=null, payload=null, fail=false;
const data={month:'2026-11',source:'fictional',rows:[{property_id:'fictional',feedback_count:3,average_rating:4,positive:2,escalated:1,urgent:0,cleanliness:0,noise:1,maintenance:0,service:0,wifi:0,food:0}]};
const context=vm.createContext({document:{getElementById:id=>ids[id],createElement:()=>new El()},navigator:{clipboard:{writeText:async t=>{copied=t}}},fetch:async(url,options)=>{if(options.method==='POST'){payload=JSON.parse(options.body);return {ok:true,json:async()=>({draft:'Thank you for your feedback.',source:'template'})}}return{ok:!fail,json:async()=>data}},URLSearchParams,AbortSignal,Date,Blob,URL,setTimeout,console});
vm.runInContext(fs.readFileSync(__dirname+'/assistant.js','utf8'),context);
(async()=>{
 await ids.load.handlers.click();assert.equal(ids["report-metrics"].children[0].children[1].textContent,3);assert.equal(ids.download.disabled,false);
 await ids.generate.handlers.click();assert.deepEqual(payload,{language:'en',rating:2,engine:'template',topics:['noise']});assert.equal(ids.copy.disabled,true);
 await ids.copy.handlers.click();assert.equal(copied,null);
 ids.approve.checked=true;ids.approve.handlers.change();assert.equal(ids.copy.disabled,false);
 await ids.copy.handlers.click();assert.equal(copied,'Thank you for your feedback.');
 ids.response.value='Edited reply';ids.response.handlers.input();assert.equal(ids.copy.disabled,true);assert.equal(ids.approve.checked,false);
 ids.approve.checked=true;ids.approve.handlers.change();assert.equal(ids.copy.disabled,false);
 ids.rating.value='5';ids.rating.handlers.change();assert.equal(ids.response.value,'');assert.equal(ids.approve.disabled,true);assert.equal(ids.copy.disabled,true);
 ids.source.handlers.change();assert.equal(ids.download.disabled,true);assert.equal(ids["report-metrics"].children.length,0);
 fail=true;await ids.load.handlers.click();assert.equal(ids.download.disabled,true);assert.match(ids["report-status"].textContent,/unavailable/);
 console.log('PASS review approval resets, enum-only request, manual copy, report render and unavailable state');
})().catch(err=>{console.error(err);process.exit(1)});
