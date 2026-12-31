'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const origin = 'https://127.0.0.1:8767';
const worker = fs.readFileSync(path.join(__dirname, 'staff-sw.js'), 'utf8');
const handlers = new Map();
let networkMode = 'online';
let fetches = 0;
const self = { location: { origin }, addEventListener: (event, handler) => handlers.set(event, handler) };
vm.runInNewContext(worker, {
  self, URL, Response,
  fetch: async (request, options) => {
    fetches++;
    assert.equal(options.cache, 'no-store');
    if (networkMode === 'offline') throw new TypeError('Network unavailable');
    if (networkMode === 'forbidden') return new Response('Access denied', {status:403});
    return new Response('Fresh staff page');
  },
});

function visit(url, method='GET', mode='navigate') {
  let result;
  handlers.get('fetch')({
    request: {url, method, mode},
    respondWith: response => { result = response; },
  });
  return result;
}

(async () => {
  for (const route of ['/api/me', '/api/report.csv?days=7', '/portal.html?preview=1', '/feedback']) {
    assert.equal(visit(origin + route), undefined, route);
  }
  assert.equal(visit(origin + '/', 'POST'), undefined);
  assert.equal(visit(origin + '/', 'GET', 'cors'), undefined);
  assert.equal(visit('https://another.example.invalid/'), undefined);
  assert.equal(fetches, 0);

  assert.equal(await (await visit(origin + '/')).text(), 'Fresh staff page');
  networkMode = 'forbidden';
  assert.equal((await visit(origin + '/portal.html')).status, 403);
  networkMode = 'offline';
  const offline = await visit(origin + '/');
  assert.equal(offline.status, 503);
  assert.equal(offline.headers.get('Cache-Control'), 'no-store');
  const body = await offline.text();
  assert.match(body, /GuestPulse is offline/);
  assert.doesNotMatch(body, /staff page|feedback inbox|\/api\/|type="password"/i);
  console.log('PASS staff PWA: network-only navigation, private routes bypass service worker, access denial and generic offline page');
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
