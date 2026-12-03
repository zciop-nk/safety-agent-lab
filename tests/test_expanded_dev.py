import json
import unittest
from collections import Counter
from pathlib import Path
from scripts.generate_expanded_dev import SPEC, validate, COUNTS

class ExpandedDevTests(unittest.TestCase):
    def setUp(self):
        self.spec=json.loads(SPEC.read_text(encoding="utf-8"))

    def test_counts(self):
        self.assertEqual(len(validate(self.spec)),31)
        self.assertEqual(Counter(q["group"] for q in self.spec["questions"]),COUNTS)
        self.assertEqual(sum(q["answerable"] for q in self.spec["questions"]),105)

    def test_unique_questions(self):
        self.assertEqual(len({q["question_id"] for q in self.spec["questions"]}),120)

    def test_no_unanswerable_evidence(self):
        for q in self.spec["questions"]:
            if not q["answerable"]:
                self.assertIsNone(q["expected_answer"])
                self.assertEqual(q["expected_evidence"],[])

    def test_complex_requires_two_pages(self):
        docs=validate(self.spec)
        for q in self.spec["questions"]:
            if q["challenge"]=="two_page_calculation":
                self.assertEqual(len(q["expected_evidence"]),2)
                self.assertTrue(docs[q["expected_evidence"][0]["document_id"]]["separate_pages"])

    def test_invalid_group_rejected(self):
        self.spec["questions"][0]["group"]="unknown"
        with self.assertRaises(ValueError):
            validate(self.spec)
