'use strict';

const offlinePage = '<!doctype html><html lang="en"><head><meta charset="utf-8">' +
  '<meta name="viewport" content="width=device-width,initial-scale=1"><title>GuestPulse offline</title>' +
  '</head><body><main><h1>GuestPulse is offline</h1>' +
  '<p>Reconnect to your staff portal to sign in or view feedback.</p>' +
  '<p><a href="/">Try again</a></p></main></body></html>';

self.addEventListener('activate', event => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || request.mode !== 'navigate' || url.origin !== self.location.origin ||
      url.search !== '' || !['/', '/portal.html'].includes(url.pathname)) return;

  // Only fresh page navigation and a static offline message pass through here.
  // API requests, credentials, reports and feedback are never stored or replayed.
  event.respondWith(fetch(request, {cache: 'no-store'}).catch(() => new Response(offlinePage, {
    status: 503,
    headers: {
      'Content-Type': 'text/html; charset=utf-8',
      'Cache-Control': 'no-store',
      'Content-Security-Policy': "default-src 'none'; base-uri 'none'; frame-ancestors 'none'",
      'X-Content-Type-Options': 'nosniff'
    }
  })));
});
