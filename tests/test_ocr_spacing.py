import io
import unittest
from unittest.mock import patch
from PIL import Image, ImageDraw
import ocr_spacing
import reader


class SpacingTests(unittest.TestCase):
    def fixture(self, extra_gap=0):
        im = Image.new("L", (360, 72), 235)
        d = ImageDraw.Draw(im)
        d.rectangle((6,20,20,50),fill=0)  # other label text
        d.rectangle((30,20,44,50),fill=0)
        d.rectangle((72,10,76,59),fill=0)  # opening parenthesis
        for i in range(6):
            x = 91+i*28+(extra_gap if i>=3 else 0)
            d.rectangle((x,19,x+13,51),fill=0)
        x = 91+6*28+extra_gap
        d.rectangle((x,10,x+4,59),fill=0)
        buf=io.BytesIO()
        im.save(buf,"PNG")
        return im, buf.getvalue()

    def observations(self):
        return [{"view":str(i),"status":"OK","recognition_only":True,
                 "crop_pixels":[0,0,360,72],
                 "lines":[{"text":text,"confidence":0.95,"low_confidence":False}]}
                for i,text in enumerate(("Z: 부품 (So cket)", "Z: 부품 (S o c k e t)", "Z: 부품 (Sock et)"))]

    def test_uniform_gap(self):
        self.assertIsNotNone(ocr_spacing.glyph_geometry(self.fixture()[0],6))

    def test_real_word_gap_not_erased(self):
        self.assertIsNone(ocr_spacing.glyph_geometry(self.fixture(28)[0],6))

    def test_reconstruction_retains_raw_and_shared_geometry(self):
        views=self.observations()
        with patch("ocr.locate_line",return_value=(0,0,360,72)):
            result=ocr_spacing.reconstruct_views(self.fixture()[1],"Z: 부품 (Socke t)",views)
        self.assertEqual(len(result),3)
        self.assertEqual(result[0]["lines"][0]["text"],"Z: 부품 (Socket)")
        self.assertEqual(result[0]["raw_lines"],views[0]["lines"])
        self.assertTrue(result[0]["lines"][0]["reconstruction"]["shared_geometry"])

    def test_conflicting_character_rejected(self):
        views=self.observations()
        views[2]["lines"][0]["text"]="Z: 부품 (Rocket)"
        with patch("ocr.locate_line",return_value=(0,0,360,72)):
            self.assertEqual(ocr_spacing.reconstruct_views(self.fixture()[1],"Z: 부품 (Socke t)",views),[])

    def test_crop_mismatch_rejected(self):
        views=self.observations()
        views[2]["crop_pixels"]=[1,0,360,72]
        with patch("ocr.locate_line",return_value=(0,0,360,72)):
            self.assertEqual(ocr_spacing.reconstruct_views(self.fixture()[1],"Z: 부품 (Socke t)",views),[])

    def test_reader_gate_keeps_reconstruction_metadata(self):
        with patch("ocr.locate_line",return_value=(0,0,360,72)):
            views=ocr_spacing.reconstruct_views(self.fixture()[1],"Z: 부품 (Socke t)",self.observations())
        result=reader.consensus_line("Z: 부품 (Socke t)","부품 (Socke t)","ocr_word_fragment",views)
        self.assertEqual(result["agreed_value"],"부품 (Socket)")
        self.assertEqual(result["support"][0]["reconstruction"]["method"],"latin_glyph_spacing")
