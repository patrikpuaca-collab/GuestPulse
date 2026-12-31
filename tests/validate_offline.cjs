'use strict';
// Execute the actual n8n validator with a minimal mocked $input.
// This does not execute n8n, SQL, SMTP, Google Sheets, or Ollama.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.join(__dirname, '..');
const read = name => JSON.parse(fs.readFileSync(path.join(root, name), 'utf8'));
const workflows = fs.readdirSync(path.join(root, 'workflows')).filter(n => n.endsWith('.json'));
let codeNodes = 0;
for (const name of workflows) {
  const w = read('workflows/' + name);
  assert.equal(w.active, false, name);
  const names = new Set(w.nodes.map(n => n.name));
  assert.equal(names.size, w.nodes.length);
  for (const [source, outputs] of Object.entries(w.connections)) {
    assert(names.has(source));
    for (const groups of Object.values(outputs)) {
      for (const group of groups) for (const target of group) assert(names.has(target.node));
    }
  }
  for (const n of w.nodes) {
    for (const c of Object.values(n.credentials || {})) assert.match(c.id, /^REPLACE_WITH_/);
    if (n.parameters.jsCode) {
      new Function(n.parameters.jsCode);
      codeNodes++;
    }
  }
}
const main = read('workflows/guestpulse_main.json');
const run = new Function('$input', main.nodes.find(n => n.name === 'Validate & Normalize Payload').parameters.jsCode);
const fixtures = fs.readdirSync(path.join(root, 'fixtures')).filter(n => n.endsWith('.json')).sort();
const out = {};
const invalid = new Set([8, 9, 10, 12, 21]);
for (const name of fixtures) {
  const payload = read('fixtures/' + name);
  const nr = Number(name.slice(0, 2));
  if (nr === 19) continue; // DB concurrency must be tested separately.
  const result = run({all: () => [{json: {body: payload}}]})[0].json;
  out[nr] = result;
  assert.equal(result.is_valid, !invalid.has(nr), name);
  assert.equal(result.http_status, invalid.has(nr) ? 400 : 201, name);
  if (result.is_valid) {
    assert.equal(result.eligible_for_public_review, payload.review_invite_consent === true, name);
    if (!result.contact_consent) {
      assert.equal(result.sheet_guest_name, '[WITHHELD]', name);
      assert.equal(result.sheet_guest_email, '[WITHHELD]', name);
    }
  }
  console.log('PASS validator:', name);
}
assert.equal(out[1].idempotency_key, out[5].idempotency_key);
assert.equal(out[6].idempotency_key, out[7].idempotency_key);
assert.equal(out[20].language, 'en');
assert.equal(out[20].urgent_flag, false);
assert.equal(out[20].sentiment, 'happy');
assert.equal(out[22].sentiment, 'unhappy');
assert.equal(out[22].escalate_to_manager, true);
assert.equal(out[22].eligible_for_public_review, true);
assert.equal(out[22].sheet_guest_email, '[WITHHELD]');
assert.equal(out[22].sheet_guest_name, '[WITHHELD]');
assert.equal(out[22].manager_email_text, undefined);
assert(!main.nodes.some(node => node.name === 'Send Private Manager Escalation'));
for (const [id, lang] of [[13,'hr'],[14,'de'],[15,'it'],[16,'ja'],[17,'es']]) assert.equal(out[id].language,lang);
console.log('PASS structural checks:', workflows.length, 'workflows;', codeNodes, 'code nodes');
console.log('PASS duplicate-key, consent, multilingual, false-positive and explicit PII checks');
console.log('Not tested: live n8n, DB races, external services, free-text PII, AI inference.');
