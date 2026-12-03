import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app import app
from backend import synthetic_workspace as w


class WorkspaceAPITests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_disabled_default(self):
        with patch.dict("os.environ", {"SAFETY_ENABLE_SYNTHETIC_UI":"0"}):
            self.assertFalse(self.client.get("/api/health").json()["engine_ready"])
            self.assertEqual(self.client.post("/api/ask",json={"question":"test","category":"fall"}).status_code,503)
            self.assertEqual(self.client.get("/api/documents").status_code,503)

    def test_category_required(self):
        with patch.dict("os.environ", {"SAFETY_ENABLE_SYNTHETIC_UI":"1"}):
            self.assertEqual(self.client.post("/api/ask",json={"question":"test","category":"unknown"}).status_code,422)

    def test_answer_from_engine(self):
        expected={"status":"answered","answer":"observed","evidence":[],"review_required":False}
        with patch.dict("os.environ", {"SAFETY_ENABLE_SYNTHETIC_UI":"1"}), patch.object(w,"ask",return_value=expected) as ask:
            response=self.client.post("/api/ask",json={"question":" test ","category":"fall"})
            self.assertEqual(response.json(),expected)
            ask.assert_called_once_with("test","fall")
            self.assertEqual(response.headers["Cache-Control"],"no-store")

    def test_abstain_not_fake_answer(self):
        expected={"status":"abstained","answer":None,"reason":"no_verified_evidence","evidence":[],"review_required":False}
        with patch.dict("os.environ", {"SAFETY_ENABLE_SYNTHETIC_UI":"1"}), patch.object(w,"ask",return_value=expected):
            self.assertEqual(self.client.post("/api/ask",json={"question":"test","category":"equipment"}).json(),expected)

    def test_unknown_pdf_not_served(self):
        with patch.object(w,"catalog",return_value={}):
            self.assertEqual(self.client.get("/api/documents/unknown/pdf").status_code,404)

    def test_engine_failure_safe_response(self):
        with patch.dict("os.environ", {"SAFETY_ENABLE_SYNTHETIC_UI":"1"}), patch.object(w,"ask",side_effect=RuntimeError("private")):
            response=self.client.post("/api/ask",json={"question":"test","category":"management"})
            self.assertEqual(response.status_code,503)
            self.assertNotIn("private",response.text)


class RetryEvidenceTests(unittest.TestCase):
    def test_derived_text_not_labeled_direct_observation(self):
        review = {"ocr_retry":{"original_line":"Z: 부품 (Socke t)","observed_line":"Z: 부품 (Socket)",
            "support":[{"observed_line":"Z: 부품 (Socket)","reconstruction":{"method":"latin_glyph_spacing"}}]}}
        result = w.retry_evidence(review)
        self.assertEqual(result["reconstructed_line"],"Z: 부품 (Socket)")
        self.assertEqual(result["original_ocr_line"],"Z: 부품 (Socke t)")
        self.assertNotIn("observed_line",result)

    def test_direct_observation(self):
        review = {"ocr_retry":{"original_line":"Z: 부품 (Socke t)","observed_line":"Z: 부품 (Socket)",
            "support":[{"observed_line":"Z: 부품 (Socket)"}]}}
        self.assertEqual(w.retry_evidence(review)["observed_line"],"Z: 부품 (Socket)")

    def test_no_retry(self):
        self.assertEqual(w.retry_evidence({}),{})
