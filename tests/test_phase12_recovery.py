import unittest
from PIL import Image,ImageDraw
from phase12_projection_ocr import row_boxes,consensus_reads,match_views,parse_observed
from phase12_recovery import match,append_source
from phase12_reasoning import expanded_operation

def run(name,text,confidence=.98):
    return {"view":name,"status":"OK","lines":[{"text":text,"confidence":confidence}]}

class RecoveryTests(unittest.TestCase):
    def test_pixel_rows(self):
        im=Image.new("L",(400,500),"white")
        d=ImageDraw.Draw(im)
        for y in (60,120):
            for x in (30,50,70):
                d.rectangle((x,y,x+8,y+15),fill=0)
        d.line((20,200,380,200),fill=0,width=2)
        self.assertEqual(len(row_boxes(im)),2)

    def test_observed_format(self):
        self.assertEqual(parse_observed("Code: AB - 12"),("Code","AB-12"))
        self.assertEqual(parse_observed("완료: 9 건"),("완료","9건"))
        self.assertIsNone(parse_observed("Code AB-12"))

    def test_read_consensus(self):
        self.assertEqual(consensus_reads([run("a","Code: AB-12"),run("b","Code: AB - 12")])["value"],"AB-12")
        self.assertIsNone(consensus_reads([run("a","Code: AB-12"),run("b","Code: AB-13")]))
        self.assertIsNone(consensus_reads([run("a","Code: AB-12")]))

    def test_geometry_consensus(self):
        f={"key":"Code","value":"AB-12"}
        a={"accepted":f,"relative_box":[.1,.1,.3,.2]}
        b={"accepted":f,"relative_box":[.1,.11,.3,.21]}
        self.assertEqual(len(match_views([a],[b])[0]),1)
        self.assertEqual(match_views([a],[dict(b,relative_box=[.1,.4,.3,.5])])[0],[])

    def test_explicit_title_and_label(self):
        self.assertTrue(match("모의 장비 라벨에서 B는?",{"key":"B","titles":["모의 장비 라벨"]}))
        self.assertFalse(match("모의 장비 라벨에서 E는?",{"key":"B","titles":["모의 장비 라벨"]}))
        self.assertFalse(match("북관 완료 수량은?",{"key":"완료 수량","titles":["남관 점검표"]}))
        self.assertTrue(match("모의 회전 스캔의 구역은?",{"key":"구역","titles":["모의 회전 스캔"]}))

    def test_source_ranking(self):
        hits=[{"document_id":"a","page":i} for i in range(1,6)]
        new={"document_id":"b","page":1}
        ranked,source=append_source(hits,new)
        self.assertEqual(len(ranked),5)
        self.assertEqual(source,new)
        self.assertEqual(append_source(hits,hits[2]),(hits,hits[2]))

    def test_role_sum(self):
        self.assertEqual(expanded_operation("How many bolts are counted in receipts plus returns?","Received bolts","Returned bolts",True),"add")
        self.assertIsNone(expanded_operation("How many bolts are counted in receipts plus returns?","Received bolts","Returned bolts",False))
