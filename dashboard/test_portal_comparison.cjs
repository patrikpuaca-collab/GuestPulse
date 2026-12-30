'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const stub={addEventListener(){}};
const context=vm.createContext({document:{getElementById:()=>stub},fetch:()=>new Promise(()=>{}),AbortSignal,console});
vm.runInContext(fs.readFileSync(__dirname+'/portal.js','utf8'),context);
const result=vm.runInContext(`
const mk=(day,rating,count,urgent=false,escalated=false)=>({day,rating,count,urgent,escalated});
const rows=[mk('2026-12-29',5,2),mk('2026-12-23',3,1,true,true),mk('2026-12-22',4,4),
 mk('2026-12-16',2,1,true,true),mk('2026-12-15',1,20),mk('2026-12-30',1,50)];
const c=periodComparison(rows,'2026-12-29',7);
JSON.stringify({start:c.start,priorStart:c.previousStart,priorEnd:c.previousEnd,current:c.current,previous:c.previous,
 empty:periodComparison([],'2026-12-29',30),wide:periodComparison(rows,'2026-12-29',90),
 leap:shiftDay('2028-03-01',-1),delta:changeText(3,5),positive:changeText(9,0),rating:changeText(4.333333,3.6,2),
 noPrior:changeText(4,null,2),zero:changeText(0,0)})
`,context);
const r=JSON.parse(result);
assert.equal(r.start,'2026-12-23');assert.equal(r.priorStart,'2026-12-16');assert.equal(r.priorEnd,'2026-12-22');
assert.equal(r.current.total,3);assert.equal(r.current.average,13/3);assert.equal(r.current.urgent,1);assert.equal(r.current.escalated,1);
assert.equal(r.previous.total,5);assert.equal(r.previous.average,18/5);
assert.equal(r.empty.current.average,null);assert.equal(r.empty.previous.average,null);assert.equal(r.wide.previous,null);
assert.equal(r.leap,'2028-02-29');assert.equal(r.delta,'Previous: 5 · -2 change');assert.equal(r.positive,'Previous: 0 · +9 change');
assert.equal(r.rating,'Previous: 3.60 · +0.73 change');assert.equal(r.noPrior,'Previous period: no feedback');assert.equal(r.zero,'Previous: 0 · 0 change');
console.log('18 staff-portal period comparison assertions passed.');
const modes=JSON.parse(vm.runInContext(`
const connected={property_id:'villa_adriatic_01',mode:'linked-demo'};
const linked={...connected,rows:[{property_id:connected.property_id}]};
const header='attachment; filename="guestpulse-villa_adriatic_01-linked-demo-2026-12-01-2026-12-30.csv"';
JSON.stringify({linkedLabel:modeLabel('linked-demo'),staticLabel:modeLabel('fictional'),liveLabel:modeLabel('synthetic-live'),unknown:modeLabel('constructor'),
 scope:matchesScope(linked,connected),wrongMode:matchesScope({...linked,mode:'fictional'},connected),foreign:matchesScope({...linked,rows:[{property_id:'hotel_lavanda'}]},connected),
 linkedPrior:comparisonForMode(rows,'2026-12-29',7,'linked-demo').previous,staticPrior:comparisonForMode(rows,'2026-12-29',7,'fictional').previous.total,
 filename:reportFilename(header,connected),wrongFilename:reportFilename(header.replace('linked-demo','fictional'),connected),foreignFilename:reportFilename(header.replace('villa_adriatic_01','hotel_lavanda'),connected)})
`,context));
assert.match(modes.linkedLabel,/Rating-only triage.*Resets on restart/);
assert.equal(modes.staticLabel,'Fictional example dataset');assert.equal(modes.liveLabel,'Local synthetic database');assert.equal(modes.unknown,null);
assert.equal(modes.scope,true);assert.equal(modes.wrongMode,false);assert.equal(modes.foreign,false);
assert.match(modes.filename,/-linked-demo-/);assert.equal(modes.wrongFilename,null);assert.equal(modes.foreignFilename,null);
assert.equal(modes.linkedPrior,null);assert.equal(modes.staticPrior,5);
console.log('12 source-label, scope, comparison and report-filename assertions passed.');
