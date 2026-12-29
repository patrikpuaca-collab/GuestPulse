'use strict';
// Browser-state contract tests with a mocked DOM and fetch; no network or real guest data.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, 'feedback.js'), 'utf8');
const html = fs.readFileSync(path.join(__dirname, 'feedback.html'), 'utf8');
const ids = [...html.matchAll(/\bid="([^"]+)"/g)].map(m => m[1]);

function makeBrowser({languages=['en'], query='?property=villa_adriatic_01', mode='demo', online=true}={}) {
 const elements = Object.fromEntries(ids.map(id => [id, {
  value:'', checked:false, disabled:false, hidden:false, textContent:'', placeholder:'', listeners:{},
  addEventListener(event, callback) { this.listeners[event] = callback; }
 }]));
 const el = id => {assert.ok(elements[id], 'Unknown DOM ID: ' + id); return elements[id];};
 let rating = {value:'1'}, serial = 0;
 el('form').querySelector = () => rating;
 el('form').reset = () => {
  el('language').value = 'en'; el('comment').value = ''; el('email').value = '';
  el('invite').checked = el('contact').checked = false; rating = null;
 };
 const calls = [], responses = [];
 const fetch = async (url, opts) => {
  if (url === '/api/properties') {
   assert.equal(opts.cache, 'no-store');
   if (!online) throw Error('private diagnostic');
   return response(200, {mode, properties:{villa_adriatic_01:{name:'Villa Adriatic'}}});
  }
  assert.equal(url, '/api/feedback');
  calls.push(JSON.parse(opts.body));
  assert.equal(opts.method, 'POST');
  assert.equal(opts.headers['Content-Type'], 'application/json');
  const next = responses.shift();
  if (next instanceof Error) throw next;
  if (typeof next === 'function') return next();
  assert.ok(next, 'Missing response fixture');
  return next;
 };
 const document = {getElementById:el,documentElement:{},title:''};
 const sandbox = {document,navigator:{languages},location:{search:query},URLSearchParams,fetch,AbortController,
  setTimeout,clearTimeout,crypto:{randomUUID:()=>`00000000-0000-4000-8000-${String(++serial).padStart(12,'0')}`}};
 vm.createContext(sandbox); vm.runInContext(source,sandbox);
 return {el,document,calls,responses,ready:vm.runInContext('ready',sandbox),
  copy:vm.runInContext('COPY',sandbox),rating(value){rating={value:String(value)};},
  change(lang){el('language').value=lang;el('language').listeners.change();},
  submit(){return el('form').listeners.submit({preventDefault(){}});},
  restart(){el('restart').listeners.click();}};
}
function response(status, data) {return {status,ok:status>=200&&status<300,json:async()=>data};}

(async()=>{
 let b=makeBrowser({languages:['xx-XX','hr-HR']}); await b.ready;
 const locales=['en','hr','de','it','es','ja'];
 assert.deepEqual(Object.keys(b.copy).sort(),locales.sort());
 const keys=Object.keys(b.copy.en).sort();
 for(const lang of locales){
  assert.deepEqual(Object.keys(b.copy[lang]).sort(),keys);
  for(const key of keys) assert.ok(b.copy[lang][key].trim());
  b.change(lang);
  assert.equal(b.document.documentElement.lang,lang);
  assert.equal(b.el('heading').textContent,b.copy[lang].heading);
  assert.equal(b.el('mode').textContent,b.copy[lang].demo);
  assert.equal(b.el('footer').textContent,b.copy[lang].footer);
  assert.equal(b.el('comment').placeholder,b.copy[lang].placeholder);
  assert.ok(b.el('email-hint').textContent.includes('@example.invalid'));
 }
 b.change('bogus'); assert.equal(b.document.documentElement.lang,'en');
 b.change('hr'); b.el('comment').value='Fictional feedback';
 b.el('invite').checked=true;b.el('invite').listeners.change();
 assert.equal(b.el('email').required,true);assert.equal(b.el('email-block').hidden,false);
 b.el('email').value='test@example.invalid';
 b.change('de');assert.equal(b.el('comment').value,'Fictional feedback');
 assert.equal(b.el('email').value,'test@example.invalid');assert.equal(b.el('invite').checked,true);
 b.el('invite').checked=false;b.el('invite').listeners.change();
 assert.equal(b.el('email').value,'');assert.equal(b.el('email').required,false);assert.equal(b.el('email-block').hidden,true);
 b.el('contact').checked=true;b.el('contact').listeners.change();b.el('email').value='guest@example.invalid';
 b.rating(1);
 b.responses.push(response(429,{}),new Error('private server detail'),response(400,{error:'private user data'}));
 await b.submit();
 assert.equal(b.el('status').textContent,b.copy.de.busy);
 assert.equal(b.el('language').disabled,true);assert.equal(b.el('fields').disabled,true);assert.equal(b.el('submit').disabled,false);
 await b.submit();assert.equal(b.el('status').textContent,b.copy.de.uncertain);
 assert.deepEqual(b.calls[1],b.calls[0]);assert.equal(b.calls[0].rating,1);
 assert.equal(b.calls[0].contact_consent,true);assert.equal(b.calls[0].review_invite_consent,false);
 await b.submit();assert.deepEqual(b.calls[2],b.calls[0]);
 assert.equal(b.el('status').textContent,b.copy.de.invalid);assert.equal(b.el('submit').textContent,b.copy.de.submit);
 assert.equal(b.el('fields').disabled,false);assert.equal(b.el('language').disabled,false);
 b.change('ja');b.rating(5);b.el('contact').checked=false;b.el('contact').listeners.change();
 b.el('invite').checked=true;b.el('invite').listeners.change();b.el('email').value='test@example.invalid';
 let release;
 b.responses.push(()=>new Promise(resolve=>{release=resolve;}));
 const waiting=b.submit(); await b.submit(); // concurrent click must not send another request
 assert.equal(b.calls.length,4);assert.notEqual(b.calls[3].event_id,b.calls[0].event_id);
 assert.equal(b.calls[3].language,'ja');assert.equal(b.calls[3].rating,5);
 assert.equal(b.calls[3].review_invite_consent,true);assert.equal(b.calls[3].contact_consent,false);
 release(response(200,{status:'demo'}));await waiting;
 assert.equal(b.el('status').textContent,b.copy.ja.demoDone);assert.equal(b.el('language').value,'ja');
 assert.equal(b.el('email').value,'');assert.equal(b.el('invite').checked,false);
 assert.equal(b.el('restart').hidden,false);assert.equal(b.el('submit').disabled,true);
 b.change('it');assert.equal(b.el('status').textContent,b.copy.it.demoDone);
 b.restart();assert.equal(b.el('language').value,'it');assert.equal(b.el('submit').disabled,false);
 assert.equal(b.el('status').textContent,'');assert.equal(b.el('restart').hidden,true);
 b=makeBrowser({languages:['es-MX'],query:'?property=unknown'});await b.ready;
 assert.equal(b.el('mode').textContent,b.copy.es.unknown);assert.equal(b.el('submit').disabled,true);
 b.change('hr');assert.equal(b.el('mode').textContent,b.copy.hr.unknown);await b.submit();assert.equal(b.calls.length,0);
 b=makeBrowser({online:false,languages:['pt','ja-JP']});await b.ready;
 assert.equal(b.el('mode').textContent,b.copy.ja.offline);assert.equal(b.el('submit').disabled,true);
 b=makeBrowser({mode:'synthetic-live',languages:['it']});await b.ready;
 assert.equal(b.el('mode').textContent,b.copy.it.live);
 b.responses.push(response(503,{}),response(200,{status:'duplicate_suppressed'}));await b.submit();await b.submit();
 assert.deepEqual(b.calls[0],b.calls[1]);assert.equal(b.el('status').textContent,b.copy.it.liveDone);
 for(const lang of locales){
  b=makeBrowser({mode:'linked-demo',languages:[lang]});await b.ready;
  assert.equal(b.el('mode').textContent,b.copy[lang].linked);
  b.responses.push(new Error('uncertain'),response(200,{status:'linked_duplicate'}));await b.submit();await b.submit();
  assert.deepEqual(b.calls[0],b.calls[1]);assert.equal(b.el('status').textContent,b.copy[lang].linkedDone);
  b.restart();b.rating(5);b.responses.push(response(201,{status:'linked_demo'}));await b.submit();
  assert.equal(b.el('status').textContent,b.copy[lang].linkedDone);
  b.restart();b.rating(3);b.responses.push(response(409,{status:'linked_full'}));await b.submit();
  assert.equal(b.el('status').textContent,b.copy[lang].linkedFull);assert.equal(b.el('submit').disabled,true);
 }
 console.log('PASS: all six locale dictionaries, language selection, neutral consent, privacy messages, retries, rejection, duplicate click and reset.');
})().catch(err=>{console.error(err);process.exitCode=1;});
