import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import ocr
import reader


def png():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("L", (300, 100), 255).save(buf, "PNG")
    return buf.getvalue()


class FakeEngine:
    def __init__(self, fail=False):
        self.use_det = self.use_cls = self.use_rec = True
        self.fail = fail
        self.calls = []

    def __call__(self, image, **kwargs):
        self.calls.append(kwargs)
        for key, value in kwargs.items():
            setattr(self, key, value)
        if self.fail:
            raise RuntimeError("fixture")
        return SimpleNamespace(txts=("A: 표시부 (DISPLAY)",), scores=(0.96,))


class RecognitionOnlyTests(unittest.TestCase):
    def run_engine(self, fail=False):
        engine = FakeEngine(fail)
        with patch.object(ocr, "_engine", return_value=engine), patch.object(ocr, "engine_name", return_value="rapidocr"):
            result = ocr.recognize_crop(png())
        self.assertEqual(engine.calls, [{"use_det": False, "use_cls": False, "use_rec": True}])
        self.assertTrue(engine.use_det and engine.use_cls and engine.use_rec)
        return result

    def test_direct_recognition_and_restore(self):
        result = self.run_engine()
        self.assertEqual(result["lines"][0]["text"], "A: 표시부 (DISPLAY)")
        self.assertEqual(result["status"], "OK")

    def test_restore_flags_on_failure(self):
        self.assertEqual(self.run_engine(fail=True)["status"], "ERROR")

    def test_non_mixed_label_not_retried(self):
        with patch.object(ocr, "locate_line") as locate:
            self.assertEqual(ocr.recognition_retry_views(png(), "Zone: Q -72"), [])
            locate.assert_not_called()

    def test_unknown_region_not_retried(self):
        with patch.object(ocr, "locate_line", return_value=None), patch.object(ocr, "recognize_crop") as rec:
            self.assertEqual(ocr.recognition_retry_views(png(), "A: 표시부 (DIS PLAY)"), [])
            rec.assert_not_called()

    def test_four_views_same_crop_and_raw_text(self):
        result = {"status": "OK", "lines": [{"text": "A: 표시부 (DISPLAY)", "confidence": 0.96, "low_confidence": False}]}
        with patch.object(ocr, "locate_line", return_value=(10, 10, 250, 75)), patch.object(ocr, "recognize_crop", return_value=result) as rec:
            views = ocr.recognition_retry_views(png(), "A: 표시부 (DIS PLAY)")
        self.assertEqual(rec.call_count, 4)
        self.assertEqual(len({v["view"] for v in views}), 4)
        self.assertTrue(all(v["recognition_only"] and v["crop_pixels"] == [10, 10, 250, 75] for v in views))

    def test_clean_mixed_label_needs_two_views(self):
        source = "A: 표시부 (DIS PLAY)"
        # Use a fragment short enough to trigger the original withholding rule.
        source = "A: 표시부 (DI SPLAY)"
        view = {"view": "rec-native", "status": "OK", "lines": [{"text": "A: 표시부 (DISPLAY)", "confidence": 0.96, "low_confidence": False}]}
        with patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"}):
            self.assertIsNone(reader.consensus_line(source, "표시부 (DI SPLAY)", "ocr_word_fragment", [view]))
            result = reader.consensus_line(source, "표시부 (DI SPLAY)", "ocr_word_fragment", [view, dict(view, view="rec-sharp")])
        self.assertEqual(result["agreed_value"], "표시부 (DISPLAY)")

    def test_no_punctuation_invention(self):
        views = [{"view": name, "status": "OK", "lines": [{"text": "A: 표시부 DISPLAY)", "confidence": 0.99, "low_confidence": False}]} for name in ("a", "b")]
        with patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"}):
            self.assertIsNone(reader.consensus_line("A: 표시부 (DI SPLAY)", "표시부 (DI SPLAY)", "ocr_word_fragment", views))
