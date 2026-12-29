"""Offline demo launcher regression tests."""
import contextlib
import io
from pathlib import Path
import socket
import tempfile
import unittest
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
