#!/usr/bin/env python3
"""GuestPulse local-only, synthetic feedback pilot. No production hosting."""
import argparse
from collections import deque
import math
import threading
import time
import datetime as dt
import json
import os
import re
import ssl
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
PROPERTIES = json.loads((ROOT / "properties.json").read_text(encoding="utf-8"))
LANGUAGES = {"en", "hr", "de", "it", "es", "ja"}
FIELDS = {"property_id", "event_id", "rating", "feedback_text", "language",
          "guest_email", "review_invite_consent", "contact_consent"}
ASSETS = {"/feedback": ("feedback.html", "text/html; charset=utf-8"),
          "/": ("feedback.html", "text/html; charset=utf-8"),
          "/feedback.js": ("feedback.js", "application/javascript; charset=utf-8"),
          "/feedback.css": ("feedback.css", "text/css; charset=utf-8")}

def payload(data):
    if not isinstance(data, dict) or set(data) != FIELDS:
        raise ValueError("Invalid request fields")
    prop, event, rating, comment, language, email, invite, contact = (
        data[k] for k in ("property_id", "event_id", "rating", "feedback_text", "language",
                         "guest_email", "review_invite_consent", "contact_consent"))
    if not isinstance(prop, str) or prop not in PROPERTIES:
        raise ValueError("Unknown property")
    if not isinstance(event, str) or not re.fullmatch(r"[a-f0-9-]{36}", event):
        raise ValueError("Invalid event")
    parsed = uuid.UUID(event)
    if parsed.version != 4 or str(parsed) != event:
        raise ValueError("Invalid event")
    if type(rating) is not int or not 1 <= rating <= 5:
        raise ValueError("Rating must be 1–5")
    if not isinstance(comment, str) or len(comment.encode("utf-16-le")) // 2 > 4000:
        raise ValueError("Feedback is too long")
    if not isinstance(language, str) or language not in LANGUAGES:
        raise ValueError("Unsupported language")
    if type(invite) is not bool or type(contact) is not bool or not isinstance(email, str):
        raise ValueError("Invalid consent or email")
    if invite or contact:
        # This is deliberately a synthetic pilot, not a live guest collection service.
        email = email.strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9._+-]{0,62}@example\.invalid", email) or ".." in email:
            raise ValueError("Use a fictional @example.invalid email with consent")
    else:
        if email.strip():
            raise ValueError("Email not permitted without consent")
        # Existing n8n/DB schema requires an email. Reserved, non-routable synthetic alias.
        email = f"pilot-{parsed.hex}@example.invalid"
    return {"property_id": prop, "event_id": "pilot-" + event, "rating": rating,
            "feedback_text": comment.strip(), "language": language, "guest_email": email,
            "guest_name": "Guest", "channel": "qr", "review_invite_consent": invite,
            "contact_consent": contact, "submitted_at": dt.datetime.now(dt.timezone.utc).isoformat()}

MAX_BODY = 32768
MAX_UPSTREAM = 65536

def strict_json(raw):
    """Reject duplicate keys, nonstandard numeric values and non-object input."""
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result
    def invalid_constant(value):
        raise ValueError("Invalid JSON constant")
    try:
        result = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid_constant)
    except RecursionError:
        raise ValueError("JSON too deeply nested") from None
    if not isinstance(result, dict):
        raise ValueError("Expected object")
    pending = [(result, 0)]
    while pending:
        node, depth = pending.pop()
        if depth > 12:
            raise ValueError("JSON too deeply nested")
        if isinstance(node, dict):
            pending.extend((v, depth + 1) for v in node.values())
        elif isinstance(node, list):
            pending.extend((v, depth + 1) for v in node)
    return result

class RateBudget:
    """Bounded sliding window for this local-only server; never trusts forwarded IPs."""
    def __init__(self, limit=60, window=60, clock=time.monotonic):
        if type(limit) is not int or limit < 1 or window <= 0:
            raise ValueError("Invalid rate limit")
        self.limit, self.window, self.clock = limit, window, clock
        self.hits = deque()
        self.lock = threading.Lock()

    def acquire(self):
        with self.lock:
            now = self.clock()
            while self.hits and self.hits[0] <= now - self.window:
                self.hits.popleft()
            if len(self.hits) >= self.limit:
                return max(1, math.ceil(self.hits[0] + self.window - now))
            self.hits.append(now)
            return 0

class BoundedServer(ThreadingHTTPServer):
    """Local admission cap; no unbounded thread creation on concurrent connections."""
    daemon_threads = True
    request_queue_size = 16
    def __init__(self, address, handler, *, max_workers=8, rate_limit=60, tls_context=None):
        if not 1 <= max_workers <= 64:
            raise ValueError("Invalid worker count")
        self.slots = threading.BoundedSemaphore(max_workers)
        self.budget = RateBudget(rate_limit)
        self.tls_context = tls_context
        super().__init__(address, handler)

    def handle_error(self, request, client_address):
        # Avoid dumping request-related exception details to local logs.
        return

    def get_request(self):
        connection, address = super().get_request()
        # Inactivity timeout, including initial request headers. Not a total deadline.
        connection.settimeout(5)
        return connection, address

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            try:
                if self.tls_context is None:
                    request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nRetry-After: 2\r\nCache-Control: no-store\r\nContent-Length: 0\r\n\r\n")
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            if self.tls_context is not None:
                # The worker cap and socket timeout also apply to TLS handshakes.
                try:
                    request = self.tls_context.wrap_socket(request, server_side=True)
                except OSError:
                    self.shutdown_request(request)
                    return
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def forward(event, token, port):
    # Fixed loopback path. Token never reaches browser; no redirect or proxy.
    req = urllib.request.Request(f"http://127.0.0.1:{port}/webhook/guestpulse-feedback",
        json.dumps(event).encode(), {"Content-Type": "application/json", "X-GuestPulse-Token": token})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(req, timeout=20) as res:
        status = res.status
        raw = res.read(MAX_UPSTREAM + 1)
        if len(raw) > MAX_UPSTREAM:
            raise ValueError("Upstream response too large")
        body = strict_json(raw)
    if status == 201 and body.get("status") == "processed":
        return "processed"
    if status == 200 and body.get("status") == "duplicate_suppressed":
        return "duplicate_suppressed"
    raise ValueError("Unexpected upstream response")

class Handler(BaseHTTPRequestHandler):
    token = None
    demo_mode = "demo"
    n8n_port = 5678
    # No query strings or payloads are written to access logs.
    def log_message(self, fmt, *args):
        return

    def version_string(self):
        return "GuestPulse-local"

    @property
    def is_https(self):
        return isinstance(self.connection, ssl.SSLSocket)

    def send(self, code, body, content_type="application/json", retry_after=None):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.close_connection = True
        if retry_after is not None:
            self.send_header("Retry-After", str(retry_after))
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        port = self.server.server_address[1]
        hosts = self.headers.get_all("Host", [])
        fetch_sites = self.headers.get_all("Sec-Fetch-Site", [])
        forwarded = any(k.lower() == "forwarded" or k.lower().startswith("x-forwarded-") for k in self.headers.keys())
        allowed_hosts = getattr(self.server, "allowed_hosts", (f"127.0.0.1:{port}", f"localhost:{port}"))
        if len(hosts) != 1 or hosts[0] not in allowed_hosts or len(fetch_sites) > 1 or "cross-site" in fetch_sites or forwarded:
            self.send(403, {"error": "Local access only"})
            return False
        return True

    def do_GET(self):
        if not self.local():
            return
        try:
            path = urlsplit(self.path).path
        except ValueError:
            self.send(400, {"error": "Invalid path"})
            return
        if path == "/api/properties":
            self.send(200, {"properties": PROPERTIES, "mode": "synthetic-live" if self.token else self.demo_mode})
        elif path in ASSETS:
            name, kind = ASSETS[path]
            self.send(200, (ROOT / name).read_bytes(), kind)
        else:
            self.send(404, {"error": "Not found"})

    def demo_feedback(self, event):
        self.send(200, {"status": "demo", "message": "Demo validated; nothing stored or sent."})

    def do_POST(self):
        if not self.local():
            return
        if self.path != "/api/feedback":
            self.send(404, {"error": "Not found"})
            return
        scheme = "https" if self.is_https else "http"
        if self.headers.get_all("Origin", []) != [scheme + "://" + self.headers["Host"]]:
            self.send(403, {"error": "Same-origin POST only"})
            return
        budget = getattr(self.server, "budget", None)
        retry = budget.acquire() if budget else 0
        if retry:
            self.send(429, {"error": "Local request limit reached. Retry the same submission later."}, retry_after=retry)
            return
        try:
            lengths = self.headers.get_all("Content-Length", [])
            types = self.headers.get_all("Content-Type", [])
            if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,5}", lengths[0]) or self.headers.get_all("Transfer-Encoding") or self.headers.get_all("Content-Encoding") or len(types) != 1 or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid body framing")
            length = int(lengths[0])
            if not 0 < length <= MAX_BODY:
                raise ValueError("Invalid body size")
            self.connection.settimeout(5)
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError("Truncated body")
            event = payload(strict_json(raw))
        except (ValueError, TypeError, OSError):
            self.send(400, {"error": "Invalid feedback. Check property, rating, length, consent and fictional email."})
            return
        if not self.token:
            self.demo_feedback(event)
            return
        try:
            status = forward(event, self.token, self.n8n_port)
        except (ValueError, TypeError, AttributeError, OSError):
            self.send(502, {"error": "Local workflow unavailable or outcome unknown. Retry the same submission."})
            return
        self.send(201 if status == "processed" else 200, {"status": status, "message": "Synthetic feedback accepted by the local workflow."})

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--n8n-port", type=int, default=5678)
    parser.add_argument("--live-test", action="store_true", help="forward fictional data to local Mailpit-backed n8n")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not 1 <= args.n8n_port <= 65535:
        parser.error("Invalid port")
    if args.live_test:
        token = os.environ.get("GUESTPULSE_WEBHOOK_TOKEN", "")
        if len(token) < 16 or token.startswith("REPLACE_WITH_"):
            parser.error("Set the actual local webhook token in the environment first")
        Handler.token = token
    Handler.n8n_port = args.n8n_port
    with BoundedServer(("127.0.0.1", args.port), Handler) as server:
        print(f"GuestPulse local pilot: http://127.0.0.1:{args.port}/feedback (synthetic only)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
