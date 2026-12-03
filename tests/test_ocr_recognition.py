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


    def mixed_view(self, name, text, confidence=0.96):
        return {"view": name, "status": "OK", "recognition_only": True,
                "lines": [{"text": text, "confidence": confidence, "low_confidence": False}]}

    def test_separator_variants_agree_and_preserve_observed_line(self):
        views = [self.mixed_view("rec-native", "B: 비상정지 (STOP)", 0.945),
                 self.mixed_view("rec-contrast", "B: 비상정지 (STOP)", 0.9447),
                 self.mixed_view("rec-sharp", "B: 비상정지 ( STOP)", 0.9232),
                 self.mixed_view("rec-small", "B: 비상정지(STOP)", 0.9785)]
        with patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"}):
            result = reader.consensus_line("B: 비상정지 (ST OP)", "비상정지 (ST OP)", "ocr_word_fragment", views)
        self.assertEqual(result["agreed_value"], "비상정지 (STOP)")
        self.assertEqual(result["observed_line"], "B: 비상정지 (STOP)")
        self.assertEqual(len(result["support"]), 3)

    def test_no_synthesized_space_if_not_observed(self):
        views = [self.mixed_view(name, "B: 비상정지(STOP)") for name in ("a", "b")]
        with patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"}):
            result = reader.consensus_line("B: 비상정지 (ST OP)", "비상정지 (ST OP)", "ocr_word_fragment", views)
        self.assertEqual(result["observed_line"], "B: 비상정지(STOP)")
        self.assertEqual(result["agreed_value"], "비상정지(STOP)")

    def test_internal_fragment_not_treated_as_clean(self):
        views = [self.mixed_view("a", "B: 비상정지 (STOP)"),
                 self.mixed_view("b", "B: 비상정지 (ST OP)"),
                 self.mixed_view("c", "B: 비상정지 ( STOP)")]
        with patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"}):
            self.assertIsNone(reader.consensus_line("B: 비상정지 (ST OP)", "비상정지 (ST OP)", "ocr_word_fragment", views))

    def test_mixed_label_end_to_end(self):
        hit = {"content": "Caption: 제어반 배치도\nB: 비상정지 (ST OP)",
               "content_type": "image", "document_id": "fixture", "page": 1,
               "metadata": {"low_confidence_lines": 0}}
        views = [self.mixed_view("a", "B: 비상정지 (STOP)"),
                 self.mixed_view("b", "B: 비상정지(STOP)", 0.99)]
        with patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"}):
            result = reader.build_ocr_answer(reader.answer, lambda *_: views)("제어반 배치도에서 B는?", [hit])
        self.assertEqual((result[0], result[2]), ("비상정지 (STOP)", 1))
        self.assertEqual(result[1]["document_id"], "fixture")
        self.assertIn("(ST OP)", hit["content"])
