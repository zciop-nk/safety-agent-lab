import importlib.util
import unittest
from pathlib import Path

from improvements.reader_v1 import build_reader

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("r1_reader", ROOT / "engine/chapter15/reader.py")
original = importlib.util.module_from_spec(spec)
spec.loader.exec_module(original)


def chart(label="Apr", value="5", title="Monthly safety incidents (건)"):
    return {"content_type": "chart_point", "content": f"{title} | {label}: {value}"}


class ReaderV1Test(unittest.TestCase):
    def setUp(self):
        self.read = build_reader(original.read)

    def test_dev_case(self):
        hit = chart()
        self.assertIsNone(original.read("Apr 안전사고 건수는?", hit))
        self.assertEqual(self.read("Apr 안전사고 건수는?", hit), "5")

    def test_new_value_not_hardcoded(self):
        self.assertEqual(self.read("May 안전사고 건수는?", chart("May", "42")), "42")

    def test_wrong_month(self):
        self.assertIsNone(self.read("May 안전사고 건수는?", chart()))

    def test_wrong_subject(self):
        self.assertIsNone(self.read("Apr 아차사고 건수는?", chart()))

    def test_wrong_chart_title(self):
        self.assertIsNone(self.read("Apr 안전사고 건수는?", chart(title="Weekly near-miss (건)")))

    def test_unknown_property(self):
        self.assertIsNone(self.read("Apr 안전사고 원인은?", chart()))

    def test_non_chart_unchanged(self):
        hit = {"content_type": "image", "content": "Monthly safety incidents (건) | Apr: 5"}
        question = "Apr 안전사고 건수는?"
        self.assertEqual(self.read(question, hit), original.read(question, hit))

    def test_preserve_original_result(self):
        hit = chart()
        question = "What is Apr safety incidents?"
        self.assertEqual(self.read(question, hit), original.read(question, hit))

    def test_missing_separator(self):
        hit = {"content_type": "chart_point", "content": "Monthly safety incidents (건) Apr: 5"}
        question = "Apr 안전사고 건수는?"
        self.assertEqual(self.read(question, hit), original.read(question, hit))

    def test_original_ocr_guard_still_applies(self):
        hit = {"content_type": "ocr_text", "content": "구역: B -03"}
        self.assertEqual(self.read("구역은?", hit), original.read("구역은?", hit))
        self.assertEqual(original.ocr_value_issue("B -03", hit), "ocr_code_split")
