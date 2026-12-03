import unittest
from unittest.mock import patch

import reader


def observed(text, confidence=0.96, view="a"):
    return {"view": view, "status": "OK", "lines": [
        {"text": text, "confidence": confidence, "low_confidence": confidence < 0.8}]}


def two(text):
    return [observed(text), observed(text, view="b")]


class ConsensusTests(unittest.TestCase):
    def test_date_observed_twice(self):
        self.assertIsNotNone(reader.consensus_line("Due date: 20 26-12-1 0", "20 26-12-1 0", "ocr_digit_split", two("Due date: 2026-12-10")))

    def test_invalid_calendar_date(self):
        self.assertIsNone(reader.consensus_line("Due date: 20 26-02-3 0", "20 26-02-3 0", "ocr_digit_split", two("Due date: 2026-02-30")))

    def test_code_observed_twice(self):
        self.assertIsNotNone(reader.consensus_line("Zone: Q -72", "Q -72", "ocr_code_split", two("Zone: Q-72")))

    def test_latin_observed_twice(self):
        self.assertIsNotNone(reader.consensus_line("A: Switch (RE SET)", "Switch (RE SET)", "ocr_word_fragment", two("A: Switch (RESET)")))

    def test_changed_digit_denied(self):
        self.assertIsNone(reader.consensus_line("Zone: Q -72", "Q -72", "ocr_code_split", two("Zone: Q-73")))

    def test_single_view_denied(self):
        self.assertIsNone(reader.consensus_line("Zone: Q -72", "Q -72", "ocr_code_split", [observed("Zone: Q-72")]))

    def test_duplicate_view_denied(self):
        self.assertIsNone(reader.consensus_line("Zone: Q -72", "Q -72", "ocr_code_split", [observed("Zone: Q-72")] * 2))

    def test_low_confidence_denied(self):
        self.assertIsNone(reader.consensus_line("Zone: Q -72", "Q -72", "ocr_code_split", [observed("Zone: Q-72"), observed("Zone: Q-72", 0.5, "b")]))

    def test_duplicate_line_denied(self):
        rows = two("Zone: Q-72")
        rows[0]["lines"] *= 2
        self.assertIsNone(reader.consensus_line("Zone: Q -72", "Q -72", "ocr_code_split", rows))


class AnswerRetryTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.hit = {"document_id": "fixture", "page": 2, "content_type": "ocr_text",
                    "content": "Zone: Q -72", "metadata": {"low_confidence_lines": []}}

    def test_retry_preserves_source_and_original(self):
        answer = reader.build_ocr_answer(reader.answer, lambda hit, line: two("Zone: Q-72"))
        review = {}
        value, used, rank = answer("What is the zone?", [self.hit], review)
        self.assertEqual((value, used["document_id"], used["page"], rank), ("Q-72", "fixture", 2, 1))
        self.assertTrue(review["ocr_review_required"])
        self.assertEqual(self.hit["content"], "Zone: Q -72")
        self.assertEqual(review["ocr_retry"]["original_line"], self.hit["content"])

    def test_known_low_confidence_stays_withheld(self):
        self.hit["metadata"]["low_confidence_lines"] = [self.hit["content"]]
        answer = reader.build_ocr_answer(reader.answer, lambda *_: self.fail("Must not retry low confidence source"))
        self.assertIsNone(answer("What is the zone?", [self.hit])[0])

    def test_no_retry_for_correct_result(self):
        self.hit["content"] = "Zone: Q-72"
        answer = reader.build_ocr_answer(reader.answer, lambda *_: self.fail("Must not retry correct result"))
        self.assertEqual(answer("What is the zone?", [self.hit])[0], "Q-72")

    def test_unknown_question_stays_withheld(self):
        answer = reader.build_ocr_answer(reader.answer, lambda *_: self.fail("Must not retry absent field"))
        self.assertIsNone(answer("What is the phone?", [self.hit])[0])
