import unittest
from unittest.mock import Mock
from PIL import Image, ImageDraw
import raster_chart as rc


def fixture():
    # Deliberately different chart data from the course fixture.
    im=Image.new("RGB",(600,400),"white")
    d=ImageDraw.Draw(im)
    d.line((90,40,90,300),fill="black",width=2)
    d.line((90,300,530,300),fill="black",width=2)
    bars=[[130,228,180,300],[250,156,300,300],[370,204,420,300]]
    for x,y,r,b in bars:
        d.rectangle((x,y,r-1,b-1),fill=(40,140,70))
    def row(t,b):
        return {"text":t,"box":b,"confidence":.96}
    rows=[row("월별 점검 (건)",[35,8,190,30]),
          row("0",[50,290,65,310]),row("5",[50,170,65,190]),
          row("1 0",[40,50,65,70]),
          row("1월",[135,310,170,333]),row("2월",[255,310,290,333]),
          row("3월",[375,310,410,333])]
    # Tick spacing is 24 px/unit; top tick center is 60.
    return im,bars,rows


class RasterChartTests(unittest.TestCase):
    def test_detect_bars(self):
        im,bars,_=fixture()
        self.assertEqual(rc.detect_bars(im),bars)

    def test_geometry_values(self):
        _,bars,rows=fixture()
        p=rc.parse_geometry(bars,rows,600,400)
        self.assertIsNotNone(p)
        self.assertEqual([x["value"] for x in p["points"]],[3,6,4])

    def test_missing_zero_abstains(self):
        _,bars,rows=fixture()
        self.assertIsNone(rc.parse_geometry(bars,[r for r in rows if r["text"]!="0"],600,400))

    def test_inconsistent_scale_abstains(self):
        _,bars,rows=fixture()
        rows[2]["box"]=[50,180,65,200]
        self.assertIsNone(rc.parse_geometry(bars,rows,600,400))

    def test_ambiguous_label_abstains(self):
        _,bars,rows=fixture()
        rows[-1]["text"]="2월"
        self.assertIsNone(rc.parse_geometry(bars,rows,600,400))

    def test_original_success_preserved(self):
        observe=Mock()
        f=rc.build_answer(lambda q,h,r:("observed",h[0],1),observe)
        self.assertEqual(f("2월 점검 건수는?",[{}])[0],"observed")
        observe.assert_not_called()

    def test_unsupported_query_not_examined(self):
        observe=Mock()
        f=rc.build_answer(lambda q,h,r:(None,None,None),observe)
        self.assertEqual(f("2월과 3월 비교해 줘",[]),(None,None,None))
        observe.assert_not_called()

    def test_disagreement_abstains(self):
        observe=Mock(return_value=[{"status":"OK","parsed":{"title":"월별 점검 (건)","points":[{"label":"2월","value":3}]}},{"status":"OK","parsed":{"title":"월별 점검 (건)","points":[{"label":"2월","value":4}]}}])
        hit={"content_type":"image","content":"차트","metadata":{"bbox":[0,0,100,100]}}
        f=rc.build_answer(lambda q,h,r:(None,None,None),observe)
        self.assertEqual(f("2월 점검 건수는?",[hit]),(None,None,None))
