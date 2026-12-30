import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import recovery


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def fake_run(self, args, **kwargs):
        if args[0] == "pg_dump":
            kwargs["destination"].write(b"PGDMP synthetic test")
        return b""

    def test_backup_manifest_and_permissions(self):
        with patch.object(recovery, "run", side_effect=self.fake_run):
            archive = recovery.backup(self.directory)
            self.assertEqual(recovery.verify(archive), archive)
            manifest = json.loads(recovery.manifest_path(archive).read_text())
            self.assertEqual(manifest["bytes"], archive.stat().st_size)
            if os.name == "posix":
                self.assertEqual(archive.stat().st_mode & 0o777, 0o600)

    def test_corruption_rejected_before_pg_restore(self):
        with patch.object(recovery, "run", side_effect=self.fake_run) as mock:
            archive = recovery.backup(self.directory)
            archive.write_bytes(b"corrupted")
            mock.reset_mock()
            with self.assertRaises(ValueError):
                recovery.verify(archive)
            mock.assert_not_called()

    def test_manifest_metadata_tampering_rejected_without_database_calls(self):
        with patch.object(recovery, "run", side_effect=self.fake_run) as mock:
            archive = recovery.backup(self.directory)
            manifest_path = recovery.manifest_path(archive)
            original = json.loads(manifest_path.read_text())
            for key, invalid in (
                ("format", 2), ("format", True), ("database", "other_db"),
                ("file", "other.dump"), ("bytes", 0), ("bytes", float(original["bytes"])),
                ("sha256", "0" * 64), ("created_utc", "20260230T124500Z"), ("extra", None),
            ):
                with self.subTest(field=key):
                    manifest_path.write_text(json.dumps({**original, key: invalid}))
                    mock.reset_mock()
                    with self.assertRaises(ValueError):
                        recovery.verify(archive)
                    mock.assert_not_called()
            manifest_path.write_text(json.dumps(original))
            self.assertEqual(recovery.verify(archive), archive)

    def test_malformed_or_oversized_manifest_rejected_before_restore(self):
        with patch.object(recovery, "run", side_effect=self.fake_run) as mock:
            archive = recovery.backup(self.directory)
            manifest_path = recovery.manifest_path(archive)
            valid = manifest_path.read_text()
            for invalid in ("not json", "[]", " " * 8193, '{"format":1,' + valid[1:],
                            "[" * 1700 + "]" * 1700):
                with self.subTest(length=len(invalid)):
                    manifest_path.write_text(invalid)
                    mock.reset_mock()
                    with self.assertRaises(ValueError):
                        recovery.verify(archive)
                    mock.assert_not_called()

    def test_missing_manifest_rejected_before_restore(self):
        with patch.object(recovery, "run", side_effect=self.fake_run) as mock:
            archive = recovery.backup(self.directory)
            recovery.manifest_path(archive).unlink()
            mock.reset_mock()
            with self.assertRaises(ValueError):
                recovery.verify(archive)
            mock.assert_not_called()

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_readable_manifest_rejected_before_restore(self):
        with patch.object(recovery, "run", side_effect=self.fake_run) as mock:
            archive = recovery.backup(self.directory)
            recovery.manifest_path(archive).chmod(0o644)
            mock.reset_mock()
            with self.assertRaises(ValueError):
                recovery.verify(archive)
            mock.assert_not_called()

    def test_failed_dump_removes_partial_files(self):
        with patch.object(recovery, "run", side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError):
                recovery.backup(self.directory)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_refuses_git_directory(self):
        with self.assertRaises(ValueError):
            recovery.private_dir(recovery.ROOT)

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_refuses_shared_directory(self):
        self.directory.chmod(0o755)
        with self.assertRaises(ValueError):
            recovery.private_dir(self.directory)

    def test_symlink_refused(self):
        with patch.object(recovery, "run", side_effect=self.fake_run):
            archive = recovery.backup(self.directory)
            link = self.directory / "another.dump"
            try:
                link.symlink_to(archive)
            except OSError as error:
                if getattr(error, "winerror", None) == 1314:
                    self.skipTest("Windows does not grant this process symlink creation")
                raise
            with self.assertRaises(ValueError):
                recovery.verify(link)

    def test_preview_read_only_and_validates_days(self):
        with patch.object(recovery, "sql", return_value='{"events_eligible":1}') as sql:
            self.assertEqual(recovery.retention_preview("guestpulse"), {"events_eligible":1})
            self.assertIn("BEGIN READ ONLY", sql.call_args.args[1])
            self.assertNotIn("DELETE", sql.call_args.args[1])
        for invalid in (0, 3651, "1; DROP", True, 1.5):
            with self.assertRaises(ValueError):
                recovery.retention_preview("guestpulse", invalid)

    def test_drill_drops_only_generated_db_on_failure(self):
        with patch.object(recovery, "run", side_effect=self.fake_run):
            archive = recovery.backup(self.directory)
        calls = []
        def fail_restore(args, **kwargs):
            calls.append(args)
            if args[0] == "pg_restore" and "--list" not in args:
                raise RuntimeError("synthetic restore failure")
            return b""
        with patch.object(recovery, "run", side_effect=fail_restore):
            with self.assertRaises(RuntimeError):
                recovery.drill(archive)
        name = calls[1][-1]
        self.assertRegex(name, r"^gp_restore_[0-9a-f]{32}$")
        self.assertEqual(calls[-1], ["dropdb", "-U", "postgres", name])
        self.assertNotEqual(name, recovery.DB)

    def test_create_failure_never_drops(self):
        with patch.object(recovery, "run", side_effect=self.fake_run):
            archive = recovery.backup(self.directory)
        calls=[]
        def fail_create(args, **kwargs):
            calls.append(args)
            if args[0]=="createdb":
                raise RuntimeError("already exists")
            return b""
        with patch.object(recovery, "run", side_effect=fail_create):
            with self.assertRaises(RuntimeError):
                recovery.drill(archive)
        self.assertNotIn("dropdb", [x[0] for x in calls])


if __name__ == "__main__":
    unittest.main()
