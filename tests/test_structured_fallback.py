import unittest
import pymupdf
from structured_fallback import unit_table,chart_geometry,count_point

class StructuredTests(unittest.TestCase):
    def row(self):
        return {"document_id":"demo","page":1,"chunk_index":0,"content_type":"table_row",
                "content":"Parts | Group: J8 | Length (cm): 172 | Cycle (days): 18"}

    def test_unit_header(self):
        self.assertEqual(unit_table("Group J8 Length는?",[self.row()])["answer"],"172")

    def test_wrong_entity(self):
        self.assertIsNone(unit_table("Group J9 Length는?",[self.row()]))

    def test_unknown_field(self):
        self.assertIsNone(unit_table("Group J8 Weight는?",[self.row()]))

    def test_ambiguous_rows(self):
        self.assertIsNone(unit_table("Group J8 Length는?",[self.row(),self.row()]))

    def test_vector_actual_geometry(self):
        with pymupdf.open() as pdf:
            page=pdf.new_page(width=595,height=842)
            page.draw_line((90,135),(90,415),color=(0,0,0),width=1)
            page.draw_line((90,415),(535,415),color=(0,0,0),width=1)
            for t in (0,5,10,15):
                page.insert_text((45,415-t*280/15+4),str(t),fontname="korea",fontsize=12)
            page.insert_text((40,105),"월별 모의 교육 (건)",fontname="korea",fontsize=14)
            for i,(label,value) in enumerate(zip(("7월","8월","9월"),(8,11,4))):
                x=130+i*125
                page.draw_rect(pymupdf.Rect(x,415-value*280/15,x+65,415),color=None,fill=(.2,.55,.4))
                page.insert_text((x,439),label,fontname="korea",fontsize=13)
            charts=chart_geometry(page)
            self.assertEqual(len(charts),1)
            self.assertEqual([p["value"] for p in charts[0]["points"]],[8,11,4])
            self.assertEqual(count_point("8월 모의 교육 건수는?",charts[0])["value"],11)
            self.assertIsNone(count_point("8월 모의 사고 건수는?",charts[0]))
            self.assertIsNone(count_point("6월 모의 교육 건수는?",charts[0]))
            self.assertIsNone(count_point("8월 모의 교육 담당자는?",charts[0]))

    def test_no_axes(self):
        with pymupdf.open() as pdf:
            page=pdf.new_page()
            page.draw_rect(pymupdf.Rect(100,100,150,300),fill=(.2,.5,.3))
            self.assertEqual(chart_geometry(page),[])
