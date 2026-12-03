import unittest
from scripts.compare_expanded_hash import transitions

def row(q,grounded,pages,correct=False,abstained=True):
    return {"question_id":q,"grounded_correct":grounded,"all_pages_at_5":pages,
            "correct":correct,"abstained":abstained}

class HashComparisonTests(unittest.TestCase):
    def test_retrieval_only_gain(self):
        result=transitions([row("a",False,False)],[row("a",False,True)])
        self.assertEqual(result["gate"],"PASS")
        self.assertFalse(result["answer_improvement"])

    def test_grounded_gain(self):
        result=transitions([row("a",False,True)],[row("a",True,True,True,False)])
        self.assertEqual(result["gate"],"PASS")
        self.assertTrue(result["answer_improvement"])

    def test_page_regression(self):
        result=transitions([row("a",False,True),row("b",False,False)],
                           [row("a",False,False),row("b",True,True,True,False)])
        self.assertEqual(result["gate"],"FAIL")

    def test_wrong_answer(self):
        result=transitions([row("a",False,False)],[row("a",False,True,False,False)])
        self.assertEqual(result["gate"],"FAIL")

    def test_answer_regression(self):
        result=transitions([row("a",True,True,True,False)],[row("a",False,True)])
        self.assertEqual(result["gate"],"FAIL")
