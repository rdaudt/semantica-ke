from pathlib import Path
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from semantica_ke.publication import RunStore


class PublicationTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = RunStore(self.root / "store")

    def candidate(self, name):
        run = self.root / name
        for directory in ("input", "knowledge-base", "pipeline-run-report"):
            folder = run / directory
            folder.mkdir(parents=True)
            (folder / "artifact").write_text(name, encoding="utf-8")
        return run

    def test_first_publish_and_rotation(self):
        for directory in ("input", "knowledge-base", "pipeline-run-report"):
            (self.store.active / directory).mkdir(parents=True)
        self.store.publish(self.candidate("first"))
        self.assertEqual(list(self.store.archives.iterdir()), [])
        self.store.publish(self.candidate("second"))
        archive, = self.store.archives.iterdir()
        self.assertTrue(archive.name.startswith("pipeline-run-"))
        for directory in ("input", "knowledge-base", "pipeline-run-report"):
            self.assertEqual((archive / directory / "artifact").read_text(), "first")
            self.assertEqual((self.store.active / directory / "artifact").read_text(), "second")

    def test_incomplete_candidate_keeps_previous_run(self):
        self.store.publish(self.candidate("first"))
        candidate = self.candidate("second")
        (candidate / "knowledge-base" / "artifact").unlink()
        with self.assertRaises(ValueError):
            self.store.publish(candidate)
        self.assertEqual((self.store.knowledge_base / "artifact").read_text(), "first")

    def test_failed_install_restores_previous_run(self):
        self.store.publish(self.candidate("first"))
        rename = Path.rename

        def fail_install(path, destination):
            if path.name == "candidate":
                raise OSError("simulated install failure")
            return rename(path, destination)

        with patch.object(Path, "rename", fail_install), self.assertRaises(OSError):
            self.store.publish(self.candidate("second"))
        self.assertEqual((self.store.knowledge_base / "artifact").read_text(), "first")

    def test_startup_recovers_interrupted_rotation(self):
        self.store.publish(self.candidate("first"))
        self.store.active.rename(self.store.root / ".previous-run-pending")
        self.assertEqual((self.store.knowledge_base / "artifact").read_text(), "first")

    def test_archival_recovery_preserves_an_archive_with_same_timestamp(self):
        self.store.publish(self.candidate("first"))
        stamp = self.store.active.stat().st_mtime
        self.store.publish(self.candidate("second"))
        self.store.active.rename(self.store.pending)
        os.utime(self.store.pending, (stamp, stamp))
        self.candidate("third").rename(self.store.active)

        with self.store.open_snapshot() as knowledge_base:
            self.assertEqual((knowledge_base / "artifact").read_text(), "third")
        archives = sorted(self.store.archives.iterdir())
        self.assertEqual(
            {(path / "knowledge-base" / "artifact").read_text() for path in archives},
            {"first", "second"},
        )
        self.assertTrue(any(path.name.endswith("-2") for path in archives))
