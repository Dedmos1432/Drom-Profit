import argparse
from contextlib import contextmanager
import hashlib
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deploy import backup, diagnostics


ID = "drom-20261206T000000Z-123456789abc"
STAMP = "2026-12-06T00:00:00+00:00"


class BackupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_incomplete_bundle_is_not_published(self):
        published = self.root / ID
        with self.assertRaises(backup.Failure):
            with backup.stage_bundle(self.root, ID) as stage:
                (stage / backup.ARCHIVE).write_bytes(b"partial")
                self.assertFalse(published.exists())
                raise backup.Failure("encrypt_failed")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_archive_and_trusted_manifest_digest_are_checked(self):
        bundle = self.root / ID
        data = b"synthetic ciphertext"
        with backup.stage_bundle(self.root, ID) as stage:
            (stage / backup.ARCHIVE).write_bytes(data)
            backup.atomic_json(stage / backup.MANIFEST, {
                "id": ID, "format": 1, "result": "ok", "git_sha": "a" * 40, "source_project": "drom-test",
                "alembic_head": "0005_negotiation_v2", "postgres_major": 17,
                "bytes": len(data), "database_bytes": 1, "started_at": STAMP, "finished_at": STAMP,
                "images": dict.fromkeys(backup.SERVICES, "sha256:" + "b" * 64),
                "sha256": hashlib.sha256(data).hexdigest(),
            })
        with self.assertRaisesRegex(backup.Failure, "manifest_digest_mismatch"):
            with backup.verified_bundle(bundle, "c" * 64):
                self.fail("unexpectedly accepted an untrusted manifest")
        with backup.verified_bundle(bundle) as (_, expected, file):
            self.assertEqual(file.read(), data)
        (bundle / backup.ARCHIVE).write_bytes(data + b"x")
        with self.assertRaisesRegex(backup.Failure, "archive_digest_mismatch"):
            with backup.verified_bundle(bundle, expected):
                self.fail("unexpectedly accepted corrupted ciphertext")

    def test_restore_sends_commit_only_after_both_upstream_stages_succeed(self):
        class Process:
            def __init__(self, *, output=b"", status=0):
                self.stdout = BytesIO(output)
                self.stdin = BytesIO()
                self.status = status

            def wait(self):
                return self.status

        for age_status, restore_status, error in ((1, 0, "decrypt_failed"), (0, 1, "archive_decode_failed")):
            with self.subTest(stage=error):
                age = Process(status=age_status)
                pg = Process(output=b"SELECT 1;\n", status=restore_status)
                psql = Process()
                stages = iter((age, pg, psql))

                @contextmanager
                def next_process(*_args, **_kwargs):
                    yield next(stages)

                with patch.object(backup, "child", next_process), self.assertRaisesRegex(backup.Failure, error):
                    backup.restore_stream([], BytesIO(b"encrypted"), Path("key"), "0005_negotiation_v2")
                self.assertIn(b"pg_advisory_xact_lock", psql.stdin.getvalue())
                self.assertNotIn(b"COMMIT;", psql.stdin.getvalue())

    def test_rotation_stops_after_failed_backup(self):
        args = argparse.Namespace(apply=True, spool=self.root, confirmed_bundle=self.root / ID)
        keep = self.root / ID
        keep.mkdir()
        (keep / backup.ARCHIVE).write_bytes(b"last known copy")
        state = {"backup": {"id": ID, "result": "failed"},
                 "transfer": {"id": ID, "result": "ok"}}
        with self.assertRaisesRegex(backup.Failure, "rotation_requires_latest_external_copy"):
            backup.rotate(args, state)
        self.assertEqual((keep / backup.ARCHIVE).read_bytes(), b"last known copy")

    def test_monitor_reports_missing_and_failed_backup_without_payload(self):
        state = self.root / "backup-status.json"
        backup.atomic_json(state, {"backup": {"result": "failed", "error": "disk_low", "ignored": "private"}})
        report, signals = diagnostics.backup_status(state, None)
        self.assertEqual(report["backup"]["result"], "failed")
        self.assertNotIn("ignored", report["backup"])
        self.assertTrue({"backup_failed", "backup_disk_low", "backup_stale_or_missing",
                         "transfer_stale_or_missing", "restore_check_missing"} <= set(signals))


if __name__ == "__main__":
    unittest.main()
