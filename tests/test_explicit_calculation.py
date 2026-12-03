import unittest
from explicit_calculation import solve,CalculationFallback

def hit(page,line,doc="demo"):
    return {"document_id":doc,"page":page,"chunk_index":0,"content_type":"text",
            "content":"모의 집계\n"+line}

class CalculationTests(unittest.TestCase):
    def setUp(self):
        self.hits=[hit(1,"입고 수량: 29개"),hit(2,"출고 수량: 11개")]
        self.verify=lambda operand:True

    def test_explicit_sum(self):
        r=solve("모의 집계에서 입고 수량과 출고 수량의 합은?",self.hits,self.verify)
        self.assertEqual(r["answer"],"40개")
        self.assertEqual(len(r["evidence"]),2)
        self.assertEqual(r["review"]["operation"],"add")

    def test_ordered_subtract(self):
        self.assertEqual(solve("입고 수량에서 출고 수량을 뺀 수는?",self.hits,self.verify)["answer"],"18개")
        self.assertIsNone(solve("출고 수량에서 입고 수량을 뺀 수는?",self.hits,self.verify))

    def test_ambiguous_question(self):
        self.assertIsNone(solve("총 수량은?",self.hits,self.verify))

    def test_wrong_scope(self):
        self.assertIsNone(solve("다른 보고서에서 입고 수량과 출고 수량의 합은?",self.hits,self.verify))

    def test_mixed_units(self):
        self.assertIsNone(solve("입고 수량과 출고 수량의 합은?",[self.hits[0],hit(2,"출고 수량: 11건")],self.verify))

    def test_different_docs(self):
        self.assertIsNone(solve("입고 수량과 출고 수량의 합은?",[self.hits[0],hit(2,"출고 수량: 11개","other")],self.verify))

    def test_unverified(self):
        self.assertIsNone(solve("입고 수량과 출고 수량의 합은?",self.hits,lambda _:False))

    def test_english(self):
        self.assertEqual(solve("What is the sum of received parts and returned parts?",
            [hit(1,"Received parts: 28"),hit(2,"Returned parts: 6")],self.verify)["answer"],"34")

    def test_existing_answer_not_modified(self):
        runtime=object.__new__(CalculationFallback)
        original={"answer":"42","hits":[]}
        self.assertIs(runtime.apply("question",original),original)
