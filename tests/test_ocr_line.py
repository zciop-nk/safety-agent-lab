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


class DateFragmentTests(unittest.TestCase):
    def view(self, texts=None, name="line-native", scale=1.0):
        texts = texts or ["Du e", "date:", "2026-", "12-", "10"]
        lines = [{"text": text, "confidence": 0.94, "low_confidence": False,
                  "x": 40 + i*100, "y": 45+i} for i, text in enumerate(texts)]
        return {"view": name, "status": "OK", "lines": lines[::-1],
                "crop_pixels": [10, 10, 650, 100], "scale": scale}
    source = "Due dat e: 20 26-12-1 0"

    def test_date_reassembled_in_spatial_order(self):
        run = self.view()
        result = ocr.reconstruct_date_view(self.source, run)
        self.assertEqual(result["lines"][0]["text"], "Du e date: 2026-12-10")
        self.assertEqual(result["raw_lines"], run["lines"])
        self.assertEqual(result["lines"][0]["reconstruction"]["method"], "same_row_iso_date_fragments")

    def test_duplicate_hyphens_rejected(self):
        run = self.view(["Du e", "date:", "2026-", "-12-", "-10"])
        self.assertIs(ocr.reconstruct_date_view(self.source, run), run)

    def test_changed_digit_rejected(self):
        run = self.view(["Du e", "date:", "2026-", "12-", "11"])
        self.assertIs(ocr.reconstruct_date_view(self.source, run), run)

    def test_cross_row_rejected(self):
        run = self.view()
        run["lines"][0]["y"] += 50
        self.assertIs(ocr.reconstruct_date_view(self.source, run), run)

    def test_low_confidence_rejected(self):
        run = self.view()
        run["lines"][0]["confidence"] = 0.7
        self.assertIs(ocr.reconstruct_date_view(self.source, run), run)

    def test_invalid_calendar_rejected(self):
        run = self.view(["Du e", "date:", "2026-", "02-", "30"])
        self.assertIs(ocr.reconstruct_date_view("Due date: 20 26-02-3 0", run), run)

    def test_non_date_not_reconstructed(self):
        run = self.view(["B:", "비상정지", "ST", "OP"])
        self.assertIs(ocr.reconstruct_date_view("B: 비상정지 (ST OP)", run), run)

    def test_two_views_and_reader_gate(self):
        hit = {"document_id": "fixture", "page": 2, "content_type": "ocr_text",
               "content": "Co rre c t i v e a c ti o n: r epl a ce c l a mp\\n" + self.source,
               "metadata": {"low_confidence_lines": []}}
        # Actual separate lines, not a literal backslash-n.
        hit["content"] = hit["content"].replace("\\n", "\n")
        runs = [ocr.reconstruct_date_view(self.source, self.view(name=name)) for name in ("line-native", "line-small")]
        with patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"}):
            candidate = reader.build_ocr_answer(reader.answer, lambda *_: runs)
            review = {}
            value, used, rank = candidate("What is the corrective action due date?", [hit], review)
        self.assertEqual((value, used["page"], rank), ("2026-12-10", 2, 1))
        self.assertEqual(review["ocr_retry"]["support"][0]["reconstruction"]["method"], "same_row_iso_date_fragments")

    def test_one_reconstructed_view_not_enough(self):
        runs = [ocr.reconstruct_date_view(self.source, self.view())]
        with patch.dict("os.environ", {"LAB_OCR_ANSWER_POLICY": "verify"}):
            self.assertIsNone(reader.consensus_line(self.source, "20 26-12-1 0", "ocr_digit_split", runs))
