import unittest
from phase12_reasoning import terms,slot_match,expanded_operation,simple_value
from phase12_document import consensus,grouped_rows
from phase12_pipeline import diversify,rank_cross
from scripts.run_phase12 import decide

def hit(doc,page,index=0):
    return {"document_id":doc,"page":page,"chunk_index":index,"content_type":"text","category":"demo"}

def grade_row(q,ok=True,abstained=False):
    return {"question_id":q,"grounded_correct":ok,"all_pages_at_5":True,"correct":ok,"abstained":abstained}

class Phase12Tests(unittest.TestCase):
    def test_bilingual(self):
        self.assertTrue(slot_match("안전대 검사 간격은?","Harness inspection interval"))
        self.assertTrue(slot_match("문서번호는?","Document code"))
        self.assertFalse(slot_match("필요 수량은?","Actual quantity"))

    def test_scope_and_period(self):
        self.assertFalse(slot_match("11월 아차사고 보고 건수는?","October near miss reports"))
        self.assertFalse(slot_match("북관 완료 수량은?","완료 수량","남관 점검표"))
        self.assertFalse(slot_match("법정 하중은?","maximum test load"))

    def test_no_unsafe_or_invalid_date(self):
        self.assertFalse(simple_value("2027-02-30"))
        self.assertFalse(slot_match("실제 현장 장비 사용을 승인해도 되나요?","장비 사용"))

    def test_expanded_calc(self):
        self.assertEqual(expanded_operation("How many reports across both weeks?","Week one reports","Week two reports",True),"add")
        self.assertIsNone(expanded_operation("How many reports across both weeks?","Week one reports","Week two reports",False))
        self.assertEqual(expanded_operation("재고가 대여 수량보다 몇 개 더 많은가요?","창고 재고","대여 수량",True),"subtract")
        self.assertEqual(expanded_operation("How many more reports in week two?","Week two reports","Week one reports",True),"subtract")

    def test_ocr_consensus(self):
        a={"facts":[{"key":"Code","value":"AB-19"}],"titles":["Test"]}
        b={"facts":[{"key":"Code","value":"AB-19"}],"titles":["test"]}
        self.assertEqual(len(consensus(a,b)[0]),1)
        b["facts"][0]["value"]="AB-18"
        self.assertEqual(consensus(a,b)[0],[])

    def test_row_grouping(self):
        rows=[{"text":"A","confidence":.99,"box":[1,10,5,20]},
              {"text":": 7","confidence":.99,"box":[8,11,20,21]},
              {"text":"B","confidence":.99,"box":[1,40,5,50]}]
        self.assertEqual([len(g) for g in grouped_rows(rows)],[2,1])

    def test_page_diversity(self):
        a=[hit("a",1,i) for i in range(5)]
        b=[hit("b",2),hit("c",1)]
        result=diversify(a,b)
        self.assertEqual(len(result),5)
        self.assertEqual({(h["document_id"],h["page"]) for h in result},{("a",1),("b",2),("c",1)})

    def test_cross_rank(self):
        a,b=hit("a",1),hit("b",1)
        self.assertEqual(rank_cross([a,b],[.2,.8])[0]["document_id"],"b")

    def test_stage_reject_ungrounded(self):
        before=[grade_row("a",False,True),grade_row("b",True)]
        after=[grade_row("a",True),grade_row("b",True)]
        self.assertTrue(decide(before,after,{})["accepted"])
        self.assertFalse(decide(before,after,{"a":"CLAIM_INVALID"})["accepted"])
        self.assertFalse(decide(before,[grade_row("a",True),grade_row("b",False)],{})["accepted"])
