import unittest
from semantic_field_reader import candidates,predict,select,POLICIES,periods

def hit(line,kind="text"):
    return {"document_id":"demo","page":1,"content_type":kind,"content":"Mock record\n"+line}

def scored(score,rank=1):
    return {"key":"Retention period","value":"24 days","rank":rank,"hit":hit("Retention period: 24 days"),
            "line":"Retention period: 24 days","key_score":score,"context_score":score,"score":score}

class FieldTests(unittest.TestCase):
    def test_cross_language_intent(self):
        c=candidates("기록 보존 기간은?",[hit("Retention period: 24 days")],lambda h,l:True)
        self.assertEqual(c[0]["value"],"24 days")
        self.assertNotIn("24",c[0]["passage"])
        self.assertNotIn("24",c[0]["context"])

    def test_required_vs_actual(self):
        self.assertEqual(candidates("Required quantity?",[hit("Actual quantity: 17")],lambda h,l:True),[])

    def test_wrong_month(self):
        self.assertEqual(candidates("11월 보고 건수는?",[hit("October reports: 17")],lambda h,l:True),[])
        self.assertEqual(periods("October"),periods("10월"))

    def test_ocr_and_unverified_excluded(self):
        self.assertEqual(candidates("기록 보존 기간은?",[hit("Retention period: 24 days","ocr_text")],lambda h,l:True),[])
        self.assertEqual(candidates("기록 보존 기간은?",[hit("Retention period: 24 days")],lambda h,l:False),[])

    def test_safety_authorization_excluded(self):
        self.assertEqual(candidates("법정 하중은?",[hit("Test load: 45 kg")],lambda h,l:True),[])

    def test_margin_and_cutoff(self):
        self.assertIsNone(select([scored(.79)],POLICIES["balanced"]))
        self.assertIsNone(select([scored(.89),scored(.88,2)],POLICIES["strict"]))
        self.assertIsNotNone(select([scored(.91),scored(.82,2)],POLICIES["strict"]))

    def test_existing_answer_unchanged(self):
        p={"answer":"12"}
        self.assertIs(predict(p,[scored(.99)],POLICIES["strict"]),p)
