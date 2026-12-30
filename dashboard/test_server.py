"""Standard library regression checks; no Docker or real guest data necessary."""
import http.client
import json
import threading
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import server
import review
import report
import datetime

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

    def post(self, payload, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        defaults = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.port}"}
        defaults.update(headers or {})
        try:
            connection.request("POST", "/api/draft", body=json.dumps(payload), headers=defaults)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_draft_languages_and_no_send(self):
        for language in review.LANGUAGES:
            for rating in (1, 3, 5):
                status, result = self.post({"language": language,"rating": rating,"topics": ["noise"],"engine": "template"})
                self.assertEqual(status, 200)
                self.assertEqual(result["source"], "template")
                self.assertTrue(result["draft"])
                self.assertNotIn("sent", result)

    def test_draft_rejects_identity_and_cross_origin(self):
        p = {"language": "en","rating": 2,"topics": ["noise"],"engine": "template"}
        self.assertEqual(self.post(dict(p, guest_email="private@example.com"))[0], 400)
        self.assertEqual(self.post(dict(p, topics=["Jane Doe"]))[0], 400)
        self.assertEqual(self.post(dict(p, rating=True))[0], 400)
        self.assertEqual(self.post(dict(p, language=[]))[0], 400)
        self.assertEqual(self.post(p, {"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.post(p, {"Host": "evil.example"})[0], 403)
        self.assertEqual(self.post(p, {"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.post(dict(p, topics=["x"*5000]))[0], 400)

    def test_ollama_disabled_and_mocked_fallback(self):
        p = {"language": "en","rating": 2,"topics": ["noise"],"engine": "ollama"}
        with patch.object(review, "ollama") as model:
            self.assertTrue(self.post(p)[1]["fallback"])
            model.assert_not_called()
        with patch.object(review, "ollama", side_effect=OSError):
            self.assertTrue(review.generate(p, "model")["fallback"])
        with patch.object(review, "ollama", return_value="Thank you for sharing your experience.") as model:
            self.assertEqual(review.generate(p,"model")["source"],"ollama")
            model.assert_called_once_with("en", 2, ["noise"], "model", 11434)

    def test_monthly_report_validation_and_demo(self):
        status, body, _ = self.request("/api/monthly?month=2026-11&source=demo")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["source"], "fictional")
        self.assertEqual(sum(r["feedback_count"] for r in data["rows"]), 272)
        for path in ("/api/monthly?month=2026-13", "/api/monthly?month=2026-11%27", "/api/monthly?source=other", "/api/monthly?month=2026-01&month=2026-02"):
            self.assertEqual(self.request(path)[0], 400)
        self.assertEqual(self.request("/api/monthly?month=2026-11&source=local")[0], 503)

    def test_live_monthly_mock_and_query(self):
        self.assertEqual(report.previous_month(datetime.date(2026,1,1)), "2025-12")
        self.assertEqual(report.month_bounds("2024-02"), ("2024-02-01","2024-03-01"))
        query = report.query("2026-12")
        self.assertIn("BEGIN TRANSACTION READ ONLY", query)
        self.assertIn("DATE '2027-01-01'", query)
        for field in ("guest_name","guest_email","booking_id","idempotency_key"):
            self.assertNotIn(field, query)
        self.assertEqual(query.count("rating <= 3 AND feedback_text"), 6)
        with patch.object(report.subprocess, "run") as process:
            process.return_value.stdout = "[]"
            self.assertEqual(report.fetch("2026-12")["rows"], [])
            self.assertEqual(process.call_args.kwargs["encoding"], "utf-8")
            self.assertIn("騒音", process.call_args.kwargs["input"])
        server.Handler.live = True
        try:
            with patch.object(report, "fetch", return_value={"month":"2026-12","rows":[],"source":"local"}):
                self.assertEqual(json.loads(self.request("/api/monthly?source=local&month=2026-12")[1])["rows"], [])
        finally:
            server.Handler.live = False

    def test_demo_assets(self):
        for path in ("/", "/style.css", "/app.js", "/assistant.html", "/assistant.css", "/assistant.js"):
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
