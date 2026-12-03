import unittest
from PIL import Image,ImageDraw
from raster_label_fallback import label_crop,agree_reads,retry_label

def run(view,text,confidence=.97):
    return {"view":view,"status":"OK","lines":[{"text":text,"confidence":confidence}]}

class LabelRetryTests(unittest.TestCase):
    def test_consensus(self):
        self.assertEqual(agree_reads([run("a","7 월"),run("b","7월")])["text"],"7월")
        self.assertIsNone(agree_reads([run("a","7월")]))
        self.assertIsNone(agree_reads([run("a","7월"),run("b","7월"),run("c","9월")]))

    def test_no_guess(self):
        self.assertIsNone(agree_reads([run("a","7"),run("b","월")]))
        self.assertIsNone(agree_reads([run("a","7월",.85),run("b","7월",.85)]))

    def test_crop_local_pixels(self):
        im=Image.new("RGB",(500,400),"white")
        d=ImageDraw.Draw(im)
        bars=[[100,150,160,300],[220,100,280,300]]
        d.rectangle((110,312,140,330),fill="black")
        d.rectangle((230,312,260,330),fill="black")
        self.assertEqual(label_crop(im,bars,0),[110,312,141,331])
        self.assertEqual(label_crop(im,bars,1),[230,312,261,331])

    def test_fixed_views(self):
        im=Image.new("RGB",(100,100),"white")
        result=retry_label(im,[10,10,40,30],lambda _:{"status":"NO_TEXT","lines":[]})
        self.assertEqual(len(result),4)
        self.assertIsNone(agree_reads(result))
