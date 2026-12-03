import unittest
from raster_point_fallback import observed_labels,tick_fit,agree_points

def row(text,box,confidence=.99):
    return {"text":text,"box":box,"confidence":confidence}

class RasterPointTests(unittest.TestCase):
    def test_observed_split_label(self):
        rows=[row("7",[110,311,122,330]),row("월",[122,310,141,330])]
        self.assertEqual(observed_labels(rows,[100,100,160,300],300,400),{"7월"})

    def test_no_inferred_label(self):
        self.assertEqual(observed_labels([row("7",[110,311,122,330])],[100,100,160,300],300,400),set())

    def test_ticks_linear(self):
        rows=[row(str(v),[20,295-v*10,40,305-v*10]) for v in (0,10,20)]
        self.assertEqual(tick_fit(rows,60,300,400)["scale"],10)
        rows[-1]["box"][1]-=30
        self.assertIsNone(tick_fit(rows,60,300,400))

    def test_point_agreement_partial(self):
        p={"index":1,"label":"8월","value":12,"relative_box":[.4,.3,.5,.8]}
        q=dict(p,index=2,label="9월")
        self.assertEqual(len(agree_points({"points":[p,q]},{"points":[p]})),1)
        self.assertEqual(agree_points({"points":[p]},{"points":[dict(p,value=13)]}),[])
