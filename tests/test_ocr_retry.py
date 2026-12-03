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


    def test_delimiter_spacing_does_not_split_consensus(self):
        rows = [observed("구역: B-03", 0.9413, "gray-small"),
                observed("구역: B -03", 0.8887, "contrast-original"),
                observed("구역:B-03", 0.9922, "contrast-large")]
        result = reader.consensus_line("구역: B -03", "B -03", "ocr_code_split", rows)
        self.assertEqual(result["agreed_value"], "B-03")
        self.assertEqual(result["observed_line"], "구역:B-03")
        self.assertEqual([item["observed_line"] for item in result["support"]],
                         ["구역: B-03", "구역:B-03"])

    def test_broken_value_spacing_is_not_normalised(self):
        rows = [observed("Zone: Q -72", view="a"), observed("Zone:Q- 72", view="b"),
                observed("Zone: Q-72", view="c")]
        self.assertIsNone(reader.consensus_line("Zone: Q -72", "Q -72", "ocr_code_split", rows))

    def test_different_field_does_not_vote(self):
        rows = [observed("Zone: Q-72", view="a"), observed("Owner: Q-72", view="b")]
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

    def test_delimiter_spacing_full_answer(self):
        answer = reader.build_ocr_answer(reader.answer, lambda *_: [
            observed("Zone: Q-72", 0.94, "a"),
            observed("Zone:Q-72", 0.99, "b")])
        review = {}
        value, hit, rank = answer("What is the zone?", [self.hit], review)
        self.assertEqual((value, rank), ("Q-72", 1))
        self.assertEqual(hit["content"], "Zone:Q-72")
        self.assertEqual(review["ocr_retry"]["agreed_value"], "Q-72")
