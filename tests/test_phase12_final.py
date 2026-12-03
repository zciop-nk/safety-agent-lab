import io
import unittest
from PIL import Image
import pymupdf
from phase12_scan_source import inspect_image,source_views
from phase12_question_normalization import formatting,one_edit,typo_variant

class ScanSourceTests(unittest.TestCase):
    def test_full_scan_tolerant_clip(self):
        with pymupdf.open() as pdf:
            p=pdf.new_page(width=595,height=842)
            info={"bbox":[-.01,0,595.01,842],"width":1240,"height":1755,"xref":0}
            selection,reason,diag=inspect_image(p,[info])
            self.assertEqual(reason,"OK")
            self.assertTrue(diag["full_scan"])
            self.assertEqual(list(selection[1]),list(p.rect))
    def test_partial_no_xref(self):
        with pymupdf.open() as pdf:
            p=pdf.new_page(width=595,height=842)
            info={"bbox":[30,40,400,500],"width":1240,"height":1755,"xref":0}
            self.assertEqual(inspect_image(p,[info])[1],"NO_XREF_FOR_PARTIAL_IMAGE")
    def test_real_embedded_page(self):
        with pymupdf.open() as pdf:
            p=pdf.new_page(width=595,height=842)
            buf=io.BytesIO()
            Image.new("RGB",(400,600),"white").save(buf,format="PNG")
            p.insert_image(p.rect,stream=buf.getvalue(),keep_proportion=False)
            views,reason,diag=source_views(pdf,p)
            self.assertEqual(reason,"OK")
            self.assertEqual(views[0].size,views[1].size)
            self.assertFalse(diag["independent"])
    def test_question_formatting(self):
        self.assertEqual(formatting("안전대 검사 간격은 얼마인가요?"),"안전대 검사 간격은?")
        self.assertEqual(formatting("Platform 허용 법정 하중은?"),"Platform 허용 법정 하중은?")
    def test_typos(self):
        self.assertTrue(one_edit("검샤","검사"))
        self.assertFalse(one_edit("검사","검사"))
        self.assertIsNone(typo_variant("A와 B 합계는?"))
        self.assertIsNone(typo_variant("법정 검샤 간격은?"))
        self.assertIsNone(typo_variant("장비 코드 AB-12는?"))
