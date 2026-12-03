import unittest
from PIL import Image,ImageDraw
from raster_layout_fallback import axis_x,crop_rows,consistent,RasterLayoutFallback

class RasterLayoutTests(unittest.TestCase):
    def test_vertical_axis(self):
        im=Image.new("RGB",(500,400),"white")
        d=ImageDraw.Draw(im)
        d.line((80,50,80,300),fill="black",width=3)
        d.line((80,300,450,300),fill="black",width=3)
        bars=[[120,200,170,300],[220,100,270,300]]
        self.assertEqual(axis_x(im,bars),80)
        d.line((80,50,80,295),fill="white",width=5)
        self.assertIsNone(axis_x(im,bars))

    def test_crop_translation(self):
        im=Image.new("RGB",(100,100),"white")
        rows=crop_rows(im,(10,20,80,80),lambda _: [{"text":"5","confidence":.9,"box":[2,3,8,10]}])
        self.assertEqual(rows[0]["box"],[12,23,18,30])

    def test_same_source_views(self):
        a={"status":"OK","parsed":{"title":"월별 시험 (건)","points":[{"label":"1월","value":3}]}}
        b={"status":"OK","parsed":{"title":"월별 시험(건)","points":[{"label":"1월","value":4}]}}
        self.assertTrue(consistent([a,a]))
        self.assertFalse(consistent([a,b]))
        self.assertFalse(consistent([a]))

    def test_existing_answer_preserved(self):
        runtime=object.__new__(RasterLayoutFallback)
        p={"answer":"5","hits":[]}
        self.assertIs(runtime.apply("시험 건수는?",p),p)
