import unittest
from scripts.compare_expanded_semantic import compare,grade

def row(q,pages,protected=True):
    return {"question_id":q,"all_pages":pages,"protected_evidence_retained":protected}

class SemanticGateTests(unittest.TestCase):
    def test_gain(self):
        self.assertEqual(compare([row("a",False)],[row("a",True)])["retrieval_gate"],"PASS")
    def test_regression(self):
        self.assertEqual(compare([row("a",True),row("b",False)],[row("a",False),row("b",True)])["retrieval_gate"],"FAIL")
    def test_accepted_evidence_lost(self):
        self.assertEqual(compare([row("a",False)],[row("a",True,False)])["retrieval_gate"],"FAIL")
    def test_no_gain(self):
        self.assertEqual(compare([row("a",True)],[row("a",True)])["retrieval_gate"],"FAIL")
    def test_all_pages(self):
        q={"question_id":"a","language":"ko","group":"complex","answerable":True,"expected_evidence":[{"document_id":"d","page":1},{"document_id":"d","page":2}]}
        h={"document_id":"d","page":1,"chunk_index":0,"content_type":"text"}
        r=grade(q,[h],[("d",2,0,"text")])
        self.assertEqual(r["rank"],1)
        self.assertFalse(r["all_pages"])
        self.assertFalse(r["protected_evidence_retained"])
