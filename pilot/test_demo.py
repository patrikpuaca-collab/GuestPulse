"""Offline demo launcher regression tests."""
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
from pathlib import Path
import socket
import tempfile
import unittest
import uuid
from unittest.mock import patch

import demo

class DemoTests(unittest.TestCase):
    def test_all_properties_offline(self):
        for prop in demo.guest.PROPERTIES:
            with self.subTest(property=prop), patch.object(demo.guest,"forward") as forward:
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    demo.check(prop)
                self.assertIn("DEMO CHECK PASSED",out.getvalue())
                forward.assert_not_called()

    def test_bounded_store_dedup_and_no_raw_feedback(self):
        store=demo.DemoStore(capacity=2)
        def event(prop="villa_adriatic_01",rating=1,invite=True):
            return demo.guest.payload(dict(property_id=prop,event_id=str(uuid.uuid4()),rating=rating,
                feedback_text="Fictional marker DO_NOT_RETAIN",language="en",guest_email="marker@example.invalid" if invite else "",
                review_invite_consent=invite,contact_consent=False))
        first=event()
        with ThreadPoolExecutor(max_workers=10) as pool:
            outcomes=list(pool.map(store.accept,[first]*20))
        self.assertEqual(outcomes.count("linked_demo"),1)
        self.assertEqual(outcomes.count("linked_duplicate"),19)
        other=dict(first,property_id="hotel_lavanda",rating=5)
        self.assertEqual(store.accept(other),"linked_demo")
        self.assertEqual(store.accept(event()),"full")
        self.assertEqual(store.accept(first),"linked_duplicate")
        for prop,rating,escalated in (("villa_adriatic_01",1,True),("hotel_lavanda",5,False)):
            rows=store.snapshot(prop)["rows"]
            self.assertEqual(sum(r["count"] for r in rows),1)
            self.assertEqual(rows[0]["rating"],rating)
            self.assertEqual(rows[0]["escalated"],escalated)
            self.assertTrue(rows[0]["eligible"])
            self.assertFalse(rows[0]["urgent"])
        self.assertEqual(store.snapshot("marina_boutique")["rows"],[])
        payload=repr(store.counts)+repr(store.seen)
        for marker in ("DO_NOT_RETAIN","marker@example.invalid",first["event_id"]):
            self.assertNotIn(marker,payload)

    def test_cleanup_and_no_operator_store(self):
        with tempfile.TemporaryDirectory() as parent:
            created=[]
            real=demo.tempfile.TemporaryDirectory
            def temp(*args,**kwargs):
                obj=real(*args,dir=parent,**kwargs)
                created.append(Path(obj.name))
                return obj
            with patch.object(demo.tempfile,"TemporaryDirectory",side_effect=temp), patch.object(demo.portal,"DEFAULT_ACCOUNTS",Path(parent)/"operator.sqlite3"):
                with demo.preview("villa_adriatic_01","fictional-password-123") as (gp,sp):
                    self.assertNotEqual(gp,sp)
                    self.assertTrue((created[0]/"staff.sqlite3").exists())
                    self.assertFalse((Path(parent)/"operator.sqlite3").exists())
                self.assertFalse(created[0].exists())
                for port in (gp,sp):
                    with self.assertRaises(OSError):
                        demo.request(port,"/")

    def test_port_conflict_cleans_up(self):
        with socket.socket() as busy:
            busy.bind(("127.0.0.1",0))
            busy.listen()
            with self.assertRaises(OSError):
                with demo.preview("villa_adriatic_01","fictional-password-123",staff_port=busy.getsockname()[1]):
                    self.fail("Never start a partially bound preview")

    def test_invalid_inputs(self):
        for prop,password in (("unknown","fictional-password-123"),("villa_adriatic_01","short")):
            with self.assertRaises(ValueError):
                with demo.preview(prop,password):
                    self.fail("Invalid preview must not start")

if __name__=="__main__":
    unittest.main()
