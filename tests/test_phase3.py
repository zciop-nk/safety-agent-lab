import unittest
from scripts.run_phase3 import check_inputs,overlap
from scripts.generate_phase3_challenge import COUNTS,MULTI,TEXT,TABLE,CHART,SCAN,COMPLEX,ABSENT

class Phase3Tests(unittest.TestCase):
    def test_source_disjointness(self):
        a=[{"document_id":"a","sha256":"one"}]
        self.assertTrue(overlap(a,[{"document_id":"b","sha256":"one"}]))
        self.assertTrue(overlap(a,[{"document_id":"a","sha256":"two"}]))
        self.assertFalse(overlap(a,[{"document_id":"b","sha256":"two"}]))
    def test_only_input_fields(self):
        q={"question_id":"Q1","category":"fall","question":"Test?","language":"en"}
        check_inputs([q],1)
        with self.assertRaises(RuntimeError):
            check_inputs([dict(q,expected_answer="1")],1)
    def test_authored_counts(self):
        self.assertEqual(sum(COUNTS.values()),120)
        self.assertEqual(sum(len(x[2]) for x in MULTI),30)
        self.assertEqual(sum(len(x[3]) for x in TEXT),10)
        self.assertEqual(sum(len(x[4]) for x in TABLE),15)
        self.assertEqual(sum(len(x[2]) for x in CHART),15)
        self.assertEqual(sum(len(x[3]) for x in SCAN),20)
        self.assertEqual(sum(len(x[3]) for x in COMPLEX),15)
        self.assertEqual(len(ABSENT),15)
