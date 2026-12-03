import unittest
from scripts.review_expanded_dev import revise, question_language
from scripts.evaluate_expanded_dev import grade, metrics

class ExpandedReviewTests(unittest.TestCase):
    def test_revision_preserves_labels(self):
        q={"question_id":"a","question":"old","language":"en","expected_answer":"x"}
        new=revise(q,{"a":{"question":"새 질문"}})
        self.assertEqual(new["expected_answer"],"x")
        self.assertEqual(new["language"],"ko")
        self.assertEqual(q["question"],"old")

    def test_language(self):
        self.assertEqual(question_language("Harness 점검"),"mixed")
        self.assertEqual(question_language("2월 점검"),"ko")

    def test_multi_page_evidence(self):
        q={"question_id":"a","group":"complex","language":"en","challenge":"sum","answerable":True,"expected_answer":"12",
           "expected_evidence":[{"document_id":"d","page":1},{"document_id":"d","page":2}]}
        p={"answer":"12","evidence":[{"document_id":"d","page":1}],
           "hits":[{"document_id":"d","page":1},{"document_id":"d","page":2}],"latency_ms":1}
        row=grade(q,p)
        self.assertTrue(row["correct"])
        self.assertFalse(row["grounded_correct"])
        self.assertTrue(row["all_pages_at_5"])

    def test_wrong_answer_count(self):
        q={"question_id":"a","group":"abstention","language":"en","challenge":"absent","answerable":False,"expected_answer":None,"expected_evidence":[]}
        row=grade(q,{"answer":"x","hits":[],"evidence":[],"latency_ms":2})
        self.assertEqual(metrics([row])["wrong_answers"],1)
        self.assertEqual(metrics([row])["abstention_accuracy"],0)


class EvidenceBoxTests(unittest.TestCase):
    def test_long_line_repair_uses_actual_geometry(self):
        import pymupdf
        from scripts.review_expanded_dev import repair_line_box, compact
        text="Protective goggles actual quantity: 37"
        with pymupdf.open() as pdf:
            page=pdf.new_page(width=595,height=842)
            page.insert_text((45,120),text,fontname="korea",fontsize=14)
            box=pymupdf.Rect(45,100,550,127)
            self.assertNotEqual(compact(page.get_text(clip=box)),compact(text))
            repaired=repair_line_box(page,box,text)
            self.assertIsNotNone(repaired)
            self.assertEqual(compact(page.get_text(clip=repaired)),compact(text))
            self.assertGreater(repaired.x1,box.x1)
            self.assertEqual(repaired.y0,box.y0)
            self.assertEqual(repaired.y1,box.y1)
            self.assertIsNone(repair_line_box(page,box,text[:-1]+"9"))

    def test_other_row_is_not_used(self):
        import pymupdf
        from scripts.review_expanded_dev import repair_line_box
        text="Protective goggles actual quantity: 37"
        with pymupdf.open() as pdf:
            page=pdf.new_page(width=595,height=842)
            page.insert_text((45,160),text,fontname="korea",fontsize=14)
            self.assertIsNone(repair_line_box(page,pymupdf.Rect(45,100,550,127),text))
