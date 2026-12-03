import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import ocr
import reader


class Boxes(list):
    def tolist(self):
        return list(self)


def png():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("L", (300, 100), 255).save(buf, "PNG")
    return buf.getvalue()


def detection(texts):
    return SimpleNamespace(txts=texts, scores=[0.95]*len(texts),
                           boxes=Boxes([[[60, 50], [200, 50], [200, 80], [60, 80]]] * len(texts)))


class LineCropTests(unittest.TestCase):
    def locate(self, texts):
        with patch.object(ocr, "engine_name", return_value="rapidocr"), patch.object(ocr, "preprocess_settings", return_value=(40, 1.8)), patch.object(ocr, "_engine", return_value=lambda _: detection(texts)):
            return ocr.locate_line(png(), "Zone: Q -72")

    def test_crop_unpads_coordinates(self):
        self.assertEqual(self.locate(["Zone: Q -72"]), (16, 6, 164, 44))

    def test_no_matching_line(self):
        self.assertIsNone(self.locate(["Zone: Q -73"]))

    def test_duplicate_line_refused(self):
        self.assertIsNone(self.locate(["Zone: Q -72", "Zone:Q -72"]))

    def test_no_crop_no_retry(self):
        with patch.object(ocr, "locate_line", return_value=None), patch.object(ocr, "ocr_png") as run:
            self.assertEqual(ocr.line_retry_views(png(), "Zone: Q -72"), [])
            run.assert_not_called()

    def test_four_bounded_views_keep_raw_observation(self):
        result = {"status": "OK", "lines": [{"text": "Zone: Q-72", "confidence": 0.95, "low_confidence": False}]}
        with patch.object(ocr, "locate_line", return_value=(10, 10, 110, 50)), patch.object(ocr, "ocr_png", return_value=result) as run:
            views = ocr.line_retry_views(png(), "Zone: Q -72")
        self.assertEqual(run.call_count, 4)
        self.assertEqual(len({row["view"] for row in views}), 4)
        self.assertTrue(all(row["crop_pixels"] == [10, 10, 110, 50] for row in views))
        self.assertEqual(views[0]["lines"][0]["text"], "Zone: Q-72")

    def test_prior_success_does_not_invoke_line_retry(self):
        hit = {"content": "Zone: Q -72", "content_type": "ocr_text", "metadata": {}}
        views = [{"view": v, "status": "OK", "lines": [{"text": "Zone: Q-72", "confidence": 0.95, "low_confidence": False}]} for v in ("a", "b")]
        with patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"}):
            previous = reader.build_ocr_answer(reader.answer, lambda *_: views)
            candidate = reader.build_ocr_answer(previous, lambda *_: self.fail("unnecessary retry"))
            self.assertEqual(candidate("What is the zone?", [hit])[0], "Q-72")

    def test_crop_consensus_preserves_original_evidence(self):
        hit = {"document_id": "test", "page": 1, "content": "Zone: Q -72", "content_type": "ocr_text", "metadata": {}}
        views = [{"view": v, "status": "OK", "lines": [{"text": "Zone: Q-72", "confidence": 0.95, "low_confidence": False}]} for v in ("line-native", "line-double")]
        with patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"}):
            previous = reader.build_ocr_answer(reader.answer, lambda *_: [])
            candidate = reader.build_ocr_answer(previous, lambda *_: views)
            value, used, rank = candidate("What is the zone?", [hit])
        self.assertEqual((value, used["document_id"], used["page"], rank), ("Q-72", "test", 1, 1))
        self.assertEqual(hit["content"], "Zone: Q -72")
