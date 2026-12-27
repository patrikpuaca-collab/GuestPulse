"""Standard library regression checks; no Docker or real guest data necessary."""
import http.client
import json
import threading
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import server

class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join()

    def request(self, path, headers=None):
        with_connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            with_connection.request("GET", path, headers=headers or {})
            response = with_connection.getresponse()
            return response.status, response.read(), dict(response.getheaders())
        finally:
            with_connection.close()

    def test_demo_assets(self):
        for path in ("/", "/style.css", "/app.js"):
            status, body, headers = self.request(path)
            self.assertEqual(status, 200)
            self.assertTrue(body)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])

    def test_live_disabled_by_default(self):
        server.Handler.live = False
        with patch.object(server, "snapshot") as mocked:
            self.assertEqual(self.request("/api/summary")[0], 503)
            mocked.assert_not_called()

    def test_denies_nonlocal_host_and_cross_site(self):
        self.assertEqual(self.request("/api/summary", {"Host": "evil.example"})[0], 403)
        self.assertEqual(self.request("/api/summary", {"Sec-Fetch-Site": "cross-site"})[0], 403)

    def test_static_path_allowlist(self):
        for path in ("/server.py", "/../.env", "/%2e%2e/.env", "/api/unknown"):
            self.assertEqual(self.request(path)[0], 404)

    def test_live_summary_mock(self):
        sample = {"as_of":"2026-12-27", "rows":[{"day":"2026-12-27","property_id":"demo","rating":5,"sentiment":"happy","urgent":False,"escalated":False,"eligible":True,"language":"en","count":1}]}
        server.Handler.live = True
        try:
            with patch.object(server, "snapshot", return_value=sample):
                status, body, _ = self.request("/api/summary")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body), sample)
            with patch.object(server, "snapshot", side_effect=OSError("private diagnostic")):
                status, body, _ = self.request("/api/summary")
                self.assertEqual(status, 503)
                self.assertNotIn(b"private diagnostic", body)
        finally:
            server.Handler.live = False

    def test_sql_read_only_and_no_explicit_guest_identifiers(self):
        sql = server.SQL.lower()
        self.assertIn("begin transaction read only", sql)
        self.assertIn("count(*)", sql)
        for column in ("guest_name", "guest_email", "booking_id", "client_event_id", "feedback_text", "idempotency_key"):
            self.assertNotIn(column, sql)
        with patch.object(server.subprocess, "run") as run:
            run.return_value.stdout = "[]"
            self.assertEqual(server.snapshot()["rows"], [])
            self.assertIn("guestpulse_app", run.call_args.args[0])
            self.assertEqual(run.call_args.kwargs["input"], server.SQL)

if __name__ == "__main__":
    unittest.main()
