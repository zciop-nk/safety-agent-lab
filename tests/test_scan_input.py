import io
import unittest
from PIL import Image
import pymupdf
from scan_input import select_image,prepare,native_pixels
from phase12_reasoning import slot_match

def info(bbox=(0,0,595,842),xref=0,width=1240,height=1755):
    return {"bbox":bbox,"xref":xref,"width":width,"height":height}

class ScanInputTests(unittest.TestCase):
    def test_boundary_tolerance(self):
        i,r,why=select_image([info((-.02,0,595.01,842.02))],(0,0,595,842),"")
        self.assertIsNone(why)
        self.assertEqual(list(r),[0,0,595,842])
        self.assertEqual(select_image([info((-4,0,595,842))],(0,0,595,842),"")[2],"IMAGE_OUTSIDE_PAGE")

    def test_pixel_limit_and_ambiguity(self):
        self.assertEqual(select_image([info(width=5000,height=5000)],(0,0,595,842),"")[2],"IMAGE_PIXEL_LIMIT")
        self.assertEqual(select_image([info(),info((10,10,200,200))],(0,0,595,842),"")[2],"AMBIGUOUS_IMAGES")

    def test_actual_pdf_scan(self):
        buf=io.BytesIO()
        Image.new("RGB",(240,340),"white").save(buf,format="PNG")
        with pymupdf.open() as pdf:
            p=pdf.new_page(width=595,height=842)
            p.insert_image(p.rect,stream=buf.getvalue(),keep_proportion=False)
            native,render,rect,diag=prepare(pdf,p)
            self.assertIsNone(diag["reason"])
            self.assertEqual(native.size,render.size)
            i=dict(p.get_image_info(xrefs=True)[0],xref=0)
            native,method=native_pixels(pdf,p,i)
            self.assertEqual(method,"image_block")
            self.assertEqual(native.size,(240,340))

    def test_question_suffix(self):
        self.assertTrue(slot_match("안전대 검사 간격은 얼마인가요?","Harness inspection interval"))
        self.assertFalse(slot_match("법정 하중은 얼마인가요?","maximum test load"))
