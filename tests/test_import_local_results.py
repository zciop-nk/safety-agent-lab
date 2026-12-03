import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import import_local_results as migration


class ImportLocalResultsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = Path(self.tmp.name) / "old"
        self.new = Path(self.tmp.name) / "new"
        self.folder = self.old / "data/pdf_types"
        self.folder.mkdir(parents=True)
        rows = []
        for i in range(8):
            name = f"doc-{i}.pdf"
            data = f"synthetic fixture {i}".encode()
            (self.folder / name).write_bytes(data)
            rows.append({"file": name, "pages": 1 if i == 0 else 2,
                         "sha256": hashlib.sha256(data).hexdigest()})
        (self.folder / "manifest.json").write_text(json.dumps(rows), encoding="utf-8")
        (self.folder / "ground_truth.json").write_text("{}", encoding="utf-8")
        results = self.old / "data/results"
        results.mkdir()
        (results / "reference.json").write_text("{}", encoding="utf-8")
        (self.old / ".env").write_text("LOCAL_ONLY=1", encoding="utf-8")
        (self.old / ".lab").mkdir()
        (self.old / ".lab/db.json").write_text("{}", encoding="utf-8")
        self.patch = patch.multiple(migration, OLD=self.old, NEW=self.new)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def run_import(self):
        with contextlib.redirect_stdout(io.StringIO()):
            migration.main()

    def test_copy_preserves_sources_and_is_idempotent(self):
        self.run_import()
        self.run_import()
        self.assertEqual(len(list((self.new / "pdf_types").glob("*.pdf"))), 8)
        self.assertEqual((self.new / "results/reference.json").read_text(), "{}")
        self.assertTrue((self.old / ".lab/db.json").exists())
        self.assertTrue((self.old / ".env").exists())
        self.assertFalse((self.new / ".env").exists())
        self.assertFalse((self.new / ".lab").exists())

    def test_corrupted_pdf_stops_before_copy(self):
        (self.folder / "doc-0.pdf").write_bytes(b"changed")
        with self.assertRaisesRegex(RuntimeError, "PDF SHA mismatch"):
            self.run_import()
        self.assertFalse(self.new.exists())

    def test_conflict_does_not_overwrite(self):
        dst = self.new / "results/reference.json"
        dst.parent.mkdir(parents=True)
        dst.write_text("keep this", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "Conflicting destination"):
            self.run_import()
        self.assertEqual(dst.read_text(), "keep this")
        self.assertFalse((self.new / "pdf_types").exists())
