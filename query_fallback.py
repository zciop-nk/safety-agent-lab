"""Bounded offline query fallback. No changes to the original retrieval engine."""
import re

from reader import tokens


def normalized_query(query):
    """Use the existing Reader's Korean particle rules, not a new dictionary."""
    if not isinstance(query, str) or not re.search(r"[가-힣]", query):
        return None
    original = re.findall(r"[^\W_]+", query.casefold())
    normalized = tokens(query)
    if not normalized or normalized == original or len(normalized) != len(original):
        return None
    # Avoid a fallback on a single broad keyword or short identifier.
    if len(normalized) < 2 or not any(len(word) >= 2 for word in normalized):
        return None
    return " ".join(normalized)


def retry_empty(search, category, query, original_hits, top_k=5, candidate_version=None, *, trace_id=None, audit=None):
    """Only retry empty results once, in the same category/version and top-k."""
    if original_hits:
        return original_hits
    normalized = normalized_query(query)
    if not normalized:
        return original_hits
    hits = search(category, normalized, top_k, candidate_version=candidate_version, trace_id=trace_id)
    if audit is not None:
        audit.append({"category": category, "original_query": query,
                      "normalized_query": normalized, "original_count": 0,
                      "retry_count": len(hits),
                      "hits": [{k: h.get(k) for k in ("document_id", "page", "content_type", "chunk_index")} |
                               {"score": float(h["score"])} for h in hits]})
    return hits
