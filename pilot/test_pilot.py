import http.client
import json
import threading
import shutil
import subprocess
from pathlib import Path
import unittest
import uuid
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import server
import qr_cards

def sample(**changes):
    data = dict(property_id="villa_adriatic_01",event_id=str(uuid.uuid4()),rating=2,
                feedback_text="Fictional noisy room",language="en",guest_email="",
                review_invite_consent=False,contact_consent=False)
    data.update(changes)
    return data

class TestPilot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        cls.port = cls.http.server_address[1]
        cls.thread = threading.Thread(target=cls.http.serve_forever,daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()

    def request(self, method, path, data=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1",self.port,timeout=5)
        h = {"Origin":f"http://127.0.0.1:{self.port}", "Content-Type":"application/json"}
        h.update(headers or {})
        try:
            conn.request(method,path,body=json.dumps(data) if data is not None else None,headers=h)
            res=conn.getresponse()
            return res.status,res.read()
        finally:
            conn.close()

    def post(self,data,headers=None):
        return self.request("POST","/api/feedback",data,headers)

    @unittest.skipUnless(shutil.which("node"), "Node.js not installed")
    def test_localized_browser_contract(self):
        subprocess.run(["node", str(Path(__file__).with_name("test_feedback.cjs"))],
                       check=True, timeout=15)

    def test_assets_and_private_paths(self):
        for p in ("/feedback?property=villa_adriatic_01","/feedback.css","/feedback.js","/api/properties"):
            self.assertEqual(self.request("GET",p)[0],200)
        for p in ("/server.py","/.env","/properties.json"):
            self.assertEqual(self.request("GET",p)[0],404)

    def test_all_supported_feedback_languages(self):
        for language in ("en", "hr", "de", "it", "es", "ja"):
            with self.subTest(language=language):
                self.assertEqual(self.post(sample(language=language))[0], 200)

    def test_demo_no_forward(self):
        with patch.object(server,"forward") as forward:
            status, body=self.post(sample())
            self.assertEqual(status,200)
            self.assertEqual(json.loads(body)["status"],"demo")
            forward.assert_not_called()

    def test_validation(self):
        for change in (dict(property_id="unknown"),dict(rating=True),dict(rating=6),dict(event_id="bad"),dict(language="zz"),dict(feedback_text="x"*4001),dict(feedback_text="😀"*2001),dict(guest_email="actual@example.com"),dict(contact_consent=True),dict(review_invite_consent="false"),dict(review_url="https://evil.example")):
            with self.subTest(change=str(change)[:60]):
                self.assertEqual(self.post(sample(**change))[0],400)
        self.assertEqual(self.post(sample(contact_consent=True,guest_email="fictional@example.invalid"))[0],200)
        self.assertEqual(self.post(sample(review_invite_consent=True,guest_email="real@example.com"))[0],400)

    def test_consents_and_rating_independence(self):
        for rating in range(1,6):
            p=server.payload(sample(rating=rating,review_invite_consent=True,guest_email="test@example.invalid"))
            self.assertTrue(p["review_invite_consent"])
            self.assertFalse(p["contact_consent"])
        data=sample()
        p=server.payload(data)
        self.assertEqual(p["event_id"],"pilot-"+data["event_id"])
        self.assertEqual(server.payload(data)["guest_email"],p["guest_email"])
        self.assertTrue(p["guest_email"].endswith("@example.invalid"))
        self.assertFalse(p["review_invite_consent"])
        self.assertFalse(p["contact_consent"])
        self.assertNotIn("review_url",p)

    def test_host_origin_and_oversize(self):
        for h in ({"Host":"evil.example"},{"Origin":"https://evil.example"},{"Sec-Fetch-Site":"cross-site"}):
            self.assertEqual(self.post(sample(),h)[0],403)
        self.assertEqual(self.post(sample(feedback_text="x"*33000))[0],400)

    def test_mocked_live_retry_same_event(self):
        server.Handler.token="fictional-ci-token"
        try:
            data=sample()
            with patch.object(server,"forward",side_effect=[OSError("secret diagnostic"),"processed","duplicate_suppressed"]) as f:
                status,body=self.post(data)
                self.assertEqual(status,502)
                self.assertNotIn(b"secret diagnostic",body)
                self.assertEqual(self.post(data)[0],201)
                self.assertEqual(self.post(data)[0],200)
                keys={call.args[0]["event_id"] for call in f.call_args_list}
                self.assertEqual(len(keys),1)
                self.assertNotIn("token",json.dumps(f.call_args.args[0]))
        finally:
            server.Handler.token=None

    def test_qr_links(self):
        self.assertEqual(qr_cards.link("http://127.0.0.1:8766","villa_adriatic_01"),"http://127.0.0.1:8766/feedback?property=villa_adriatic_01")
        for value in ("http://example.com","https://user:pass@example.com","https://example.com/path","https://example.com?token=secret"):
            with self.assertRaises(ValueError):
                qr_cards.origin(value)
        with self.assertRaises(ValueError):
            qr_cards.link("https://example.com","unknown")

    def test_qr_matrix_and_print_card(self):
        try:
            import reportlab
        except ImportError:
            self.skipTest("Optional ReportLab QR dependency not installed")
        url=qr_cards.link("http://127.0.0.1:8766","villa_adriatic_01")
        modules=qr_cards.matrix(url)
        self.assertTrue(len(modules)>=21)
        self.assertTrue(all(len(row)==len(modules) for row in modules))
        self.assertTrue(all(modules[0][:7])) # finder symbol
        markup=qr_cards.cards("http://127.0.0.1:8766",["villa_adriatic_01"])
        self.assertIn(url,markup)
        self.assertIn("NOT FOR GUEST DISTRIBUTION",markup)
        self.assertIn(f'viewBox="0 0 {len(modules)+8} {len(modules)+8}"',markup)

if __name__=="__main__":
    unittest.main()
