import io
import unittest
from unittest.mock import patch
from PIL import Image
import ocr
import reader


class ExtendedRecognitionTests(unittest.TestCase):
    def png(self):
        buf = io.BytesIO()
        Image.new("L", (400, 100), 255).save(buf, "PNG")
        return buf.getvalue()

    def test_four_bounded_views(self):
        observation = {"status": "OK", "lines": [{"text": "Z: 부품 (Socket)", "confidence": 0.95, "low_confidence": False}]}
        with patch.object(ocr, "locate_line", return_value=(10, 10, 350, 80)), patch.object(ocr, "recognize_crop", return_value=observation) as rec:
            runs = ocr.extended_recognition_views(self.png(), "Z: 부품 ( Socke t)")
        self.assertEqual(rec.call_count, 4)
        self.assertEqual(len({v["view"] for v in runs}), 4)
        self.assertTrue(all(v["lines"] == observation["lines"] and v["recognition_only"] for v in runs))

    def test_no_location_no_guess(self):
        with patch.object(ocr, "locate_line", return_value=None), patch.object(ocr, "recognize_crop") as rec:
            self.assertEqual(ocr.extended_recognition_views(self.png(), "Z: 부품 ( Socke t)"), [])
            rec.assert_not_called()

    def test_non_mixed_skipped(self):
        with patch.object(ocr, "locate_line") as locate:
            self.assertEqual(ocr.extended_recognition_views(self.png(), "Due date: 20 26-12-10"), [])
            locate.assert_not_called()

    def test_existing_success_not_retried(self):
        hit = {"document_id": "demo"}
        with patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"}):
            with patch("ocr.extended_recognition_views") as observe:
                result = reader.build_ocr_answer(lambda q,h,r: ("value", hit, 1), observe)("q", [hit])
        self.assertEqual(result, ("value", hit, 1))
        observe.assert_not_called()

    def test_changed_letters_not_accepted(self):
        source = "Z: 부품 ( Socke t)"
        views = [{"view": n, "status": "OK", "recognition_only": True,
                  "lines": [{"text": "Z: 부품 (Rocket)", "confidence": 0.99, "low_confidence": False}]}
                 for n in ("rec-wide", "rec-tall")]
        with patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"}):
            self.assertIsNone(reader.consensus_line(source, "부품 ( Socke t)", "ocr_word_fragment", views))
