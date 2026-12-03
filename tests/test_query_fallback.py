import unittest
from unittest.mock import Mock

from query_fallback import normalized_query, retry_empty


class QueryFallbackTests(unittest.TestCase):
    def test_korean_mixed_question(self):
        self.assertEqual(normalized_query("배치도에서 D는?"), "배치도 d")

    def test_english_unchanged(self):
        self.assertIsNone(normalized_query("What is the due date?"))

    def test_no_particle_unchanged(self):
        self.assertIsNone(normalized_query("안전 점검"))

    def test_single_word_not_retried(self):
        self.assertIsNone(normalized_query("배치도에서"))

    def test_existing_hits_preserved(self):
        search = Mock()
        hits = [{"document_id": "existing"}]
        self.assertIs(retry_empty(search, "equipment", "배치도에서 D는?", hits), hits)
        search.assert_not_called()

    def test_empty_search_retries_once_with_same_scope(self):
        hits = [{"document_id": "fixture", "page": 1, "content_type": "image", "chunk_index": 0, "score": 0.22}]
        search = Mock(return_value=hits)
        audit = []
        result = retry_empty(search, "equipment", "배치도에서 D는?", [], 5, 42, trace_id="trace", audit=audit)
        self.assertIs(result, hits)
        search.assert_called_once_with("equipment", "배치도 d", 5, candidate_version=42, trace_id="trace")
        self.assertEqual(audit[0]["retry_count"], 1)
        self.assertEqual(audit[0]["original_count"], 0)

    def test_failed_retry_not_recursive(self):
        search = Mock(return_value=[])
        self.assertEqual(retry_empty(search, "equipment", "배치도에서 D는?", []), [])
        self.assertEqual(search.call_count, 1)

    def test_no_normalized_query_no_retry(self):
        search = Mock()
        self.assertEqual(retry_empty(search, "equipment", "What is the date?", []), [])
        search.assert_not_called()
