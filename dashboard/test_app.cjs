'use strict';
// Exercise the real dashboard logic in a small DOM stub. This is not a browser-rendering test.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
class El{
 constructor(tag){this.tagName=tag;this.children=[];this.style={};this.textContent='';this.value='';this.handlers={};this.attrs={}}
 append(...args){this.children.push(...args);if(this.children.length&&!this.value&&this.tagName==='select')this.value=this.children[0].value}
 replaceChildren(...args){this.children=[];if(this.tagName==='select')this.value='';this.append(...args)}
 add(option){this.append(option)}
 addEventListener(name,fn){this.handlers[name]=fn}
 setAttribute(k,v){this.attrs[k]=v}
 click(){if(this.tagName==='a')downloads.push(this.download)}
}
const ids={};for(const id of ['period-label','status','property','range','asof','metrics','trend','trend-axis','ratings','attention-count','attention-rows','languages','mode','export'])ids[id]=new El(['property','range'].includes(id)?'select':'div');
ids.range.value='30';let downloads=[];let blob;let reply;
const document={getElementById:id=>ids[id],createElement:tag=>new El(tag)};
class Option extends El{constructor(label,value){super('option');this.textContent=label;this.value=value}}
const context=vm.createContext({document,Option,Date,Map,Set,Math,Number,String,Array,Object,Blob,AbortSignal,URL:{createObjectURL:b=>{blob=b;return 'blob:test'},revokeObjectURL(){}},setTimeout:fn=>fn(),fetch:async()=>reply,console});
vm.runInContext(fs.readFileSync(__dirname+'/app.js','utf8'),context);
const total=()=>Number(ids.metrics.children[0].children[1].textContent.replace(/[^0-9]/g,''));
(async()=>{
 const baseline=total();assert(baseline>0);
 ids.property.value='villa_adriatic_01';ids.property.handlers.change();const filtered=total();assert(filtered>0&&filtered<baseline);
 ids.range.value='7';ids.range.handlers.change();assert(total()<filtered);
 ids.export.handlers.click();assert.match(downloads[0],/^guestpulse-fictional-/);const csv=await blob.text();assert(csv.includes('"villa_adriatic_01"'));assert(!csv.includes('hotel_lavanda'));assert(!csv.includes('guest_email'));
 reply={ok:false};await ids.mode.handlers.click();assert.equal(ids.status.className,'notice error');
 reply={ok:true,json:async()=>({as_of:'2026-12-27',rows:[{day:'2026-12-27',property_id:'test_hotel',rating:5,sentiment:'happy',urgent:false,escalated:false,eligible:true,language:'en',count:3}]})};
 await ids.mode.handlers.click();assert.equal(total(),3);assert.equal(ids.metrics.children[1].children[1].textContent,'5.00 / 5');
 await ids.mode.handlers.click();assert(total()>3);
 console.log('PASS demo calculations, property/date filters, CSV scope, local fallback, mocked live summary, switching to demo');
})().catch(err=>{console.error(err);process.exit(1)});
