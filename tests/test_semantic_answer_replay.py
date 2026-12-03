import unittest
from unittest.mock import Mock
from expanded_hybrid import identity
from semantic_answer_replay import validate_hits,answer_ranked


def sample():
    return {"document_id":"test","category":"fall","page":1,"chunk_index":0,"content_type":"text",
            "content":"점검 인원: 12명","sha256":"test-sha","processing_version":"test-profile",
            "version":1,"metadata":{},"score":.7}


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.hit=sample()
        self.index={identity(self.hit):self.hit}

    def test_copy_preserves_source(self):
        result=validate_hits([self.hit],"fall",self.index)
        result[0]["metadata"]["changed"]=True
        self.assertNotIn("changed",self.hit["metadata"])

    def test_reject_changed_content(self):
        with self.assertRaises(RuntimeError):
            validate_hits([dict(self.hit,content="점검 인원: 18명")],"fall",self.index)

    def test_reject_wrong_category(self):
        with self.assertRaises(RuntimeError):
            validate_hits([self.hit],"equipment",self.index)

    def test_reject_duplicate(self):
        with self.assertRaises(RuntimeError):
            validate_hits([self.hit,self.hit],"fall",self.index)

    def test_reject_nan(self):
        with self.assertRaises(RuntimeError):
            validate_hits([dict(self.hit,score=float("nan"))],"fall",self.index)

    def test_pipeline_fresh_answer(self):
        engine=Mock()
        engine.answer.return_value=("12명",self.hit,1)
        structured=Mock()
        structured.apply.side_effect=lambda q,p,mode:p
        calculation=Mock()
        calculation.apply.side_effect=lambda q,p:p
        p=answer_ranked("점검 인원은?",[self.hit],engine,structured,calculation)
        self.assertEqual(p["answer"],"12명")
        engine.answer.assert_called_once()
        self.assertEqual(structured.apply.call_count,2)
        calculation.apply.assert_called_once()

    def test_reject_unretrieved_evidence(self):
        engine=Mock()
        engine.answer.return_value=("12명",dict(self.hit,page=2),1)
        structured=Mock()
        structured.apply.side_effect=lambda q,p,mode:p
        calculation=Mock()
        calculation.apply.side_effect=lambda q,p:p
        with self.assertRaises(RuntimeError):
            answer_ranked("점검 인원은?",[self.hit],engine,structured,calculation)
