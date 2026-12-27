#!/usr/bin/env python3
"""Loopback-only dashboard. Demo is default; --live enables aggregate read queries."""
import argparse
import datetime
import json
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import review
import report

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
SQL = """
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '10s';
SET LOCAL TIME ZONE 'UTC';
SELECT COALESCE(json_agg(row_to_json(a)), '[]'::json)
FROM (
 SELECT (submitted_at AT TIME ZONE 'UTC')::date AS day, property_id, rating, sentiment,
        urgent_flag AS urgent, escalate_to_manager AS escalated,
        eligible_for_public_review AS eligible, language, COUNT(*)::int AS count
 FROM guestpulse.events
 WHERE submitted_at >= (CURRENT_DATE - INTERVAL '89 days')
   AND submitted_at < (CURRENT_DATE + INTERVAL '1 day')
 GROUP BY 1,2,3,4,5,6,7,8
 ORDER BY 1,2,3,4,5,6,7,8
) a;
ROLLBACK;
"""
# Only explicitly enumerated static assets can be read.
ASSETS = {"/": ("index.html", "text/html; charset=utf-8"),
          "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          "/app.js": ("app.js", "application/javascript; charset=utf-8"),
          "/assistant.html": ("assistant.html", "text/html; charset=utf-8"),
          "/assistant.js": ("assistant.js", "application/javascript; charset=utf-8"),
          "/assistant.css": ("assistant.css", "text/css; charset=utf-8")}

def snapshot():
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-X", "-qAt",
         "-v", "ON_ERROR_STOP=1", "-U", "guestpulse_app", "-d", "guestpulse"],
        cwd=PROJECT, input=SQL, text=True, capture_output=True, timeout=15, check=True)
    records = json.loads(result.stdout)
    if not isinstance(records, list):
        raise ValueError("Unexpected database response")
    return {"as_of": datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
            "rows": records}

class Handler(BaseHTTPRequestHandler):
    live = False
    ollama_model = None
    ollama_port = 11434
    def send_content(self, code, body, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, code, data):
        self.send_content(code, json.dumps(data).encode(), "application/json")

    def local_request(self):
        # Reject foreign Host values (including DNS rebinding) and cross-origin
        # requests rather than exposing the local database through a browser.
        port = self.server.server_address[1]
        host = self.headers.get("Host", "")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.json_response(403, {"error": "local host only"})
            return False
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.json_response(403, {"error": "same-origin only"})
            return False
        return True

    def do_POST(self):
        if not self.local_request():
            return
        if urlsplit(self.path).path != "/api/draft":
            self.json_response(404, {"error": "not found"})
            return
        # A browser POST must originate from the exact local site. No CORS.
        if self.headers.get("Origin") != "http://" + self.headers["Host"]:
            self.json_response(403, {"error": "same-origin POST only"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096 or self.headers.get("Transfer-Encoding") or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid request body")
            self.connection.settimeout(5)
            payload = json.loads(self.rfile.read(length))
            # Strict enum input rejects review text, contact data and extra fields.
            self.json_response(200, review.generate(payload, self.ollama_model, self.ollama_port))
        except (ValueError, TypeError, OSError):
            self.json_response(400, {"error": "invalid draft request"})

    def do_GET(self):
        if not self.local_request():
            return
        parsed = urlsplit(self.path)
        path = parsed.path
        if path == "/api/monthly":
            try:
                params = parse_qs(parsed.query, strict_parsing=True)
                if set(params) - {"month", "source"} or any(len(v) != 1 for v in params.values()):
                    raise ValueError("Invalid query")
                month = params.get("month", [report.previous_month()])[0]
                source = params.get("source", ["demo"])[0]
                report.month_bounds(month)
                if source not in ("demo", "local"):
                    raise ValueError("Invalid source")
                if source == "local" and not self.live:
                    self.json_response(503, {"error": "live mode disabled"})
                    return
            except ValueError:
                self.json_response(400, {"error": "invalid monthly report request"})
                return
            try:
                self.json_response(200, report.fetch(month) if source == "local" else report.demo(month))
            except (ValueError, OSError, subprocess.SubprocessError):
                self.json_response(503, {"error": "monthly report unavailable"})
            return
        if path == "/api/summary":
            if not self.live:
                self.json_response(503, {"error": "live mode disabled"})
                return
            try:
                self.json_response(200, snapshot())
            except (OSError, ValueError, subprocess.SubprocessError):
                self.json_response(503, {"error": "local database unavailable"})
            return
        if path in ASSETS:
            filename, content_type = ASSETS[path]
            self.send_content(200, (ROOT / filename).read_bytes(), content_type)
            return
        self.json_response(404, {"error": "not found"})

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="enable local DB aggregation")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--ollama-model", help="explicitly enable local Ollama model (e.g. qwen3:4b)")
    parser.add_argument("--ollama-port", type=int, default=11434)
    args = parser.parse_args()
    if not 1 <= args.ollama_port <= 65535:
        parser.error("invalid Ollama port")
    Handler.live = args.live
    Handler.ollama_model = args.ollama_model
    Handler.ollama_port = args.ollama_port
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"GuestPulse dashboard: http://127.0.0.1:{args.port} ({'live enabled' if args.live else 'demo only'})", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
