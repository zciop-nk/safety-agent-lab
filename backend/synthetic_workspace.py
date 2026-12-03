"""Opt-in, synthetic-only local user workspace. No provider calls or evaluation answers."""
import hashlib
import json
import os
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "data" / "pdf_types"
PROFILE = "OFFLINE:adaptive-v1+ocr-rapidocr-pad40-unclip1.8:700:100:hash-v1:1536"
CATEGORIES = ("fall", "equipment", "management", "accidents")
EXPECTED = {
    "TYPE-TEXT-EN": ("text-en.pdf", "management"), "TYPE-TEXT-KO": ("text-ko.pdf", "management"),
    "TYPE-TEXT-MIX": ("text-mix.pdf", "management"), "TYPE-TABLE": ("table.pdf", "equipment"),
    "TYPE-CHART": ("chart.pdf", "accidents"), "TYPE-IMAGE": ("image.pdf", "equipment"),
    "TYPE-SCAN": ("scan.pdf", "management"), "TYPE-MIXED": ("mixed.pdf", "fall"),
}
LOCK = Lock()


class NotReady(RuntimeError):
    pass


def enabled():
    return os.getenv("SAFETY_ENABLE_SYNTHETIC_UI") == "1"


def catalog():
    if not enabled():
        raise NotReady("Local engine disabled")
    import common
    from dotenv import dotenv_values
    from scripts.bootstrap import MARKER, owned
    if common.current_mode() != "OFFLINE" or common.data_source() != "synthetic" or os.getenv("ENABLE_PAID_CALLS", "0") != "0":
        raise NotReady("Synthetic offline only")
    meta = json.loads(MARKER.read_text(encoding="utf-8"))
    if not owned(meta) or meta.get("port") != 55434:
        raise NotReady("Local database not owned")
    cfg = dotenv_values(ROOT / ".env")
    endpoint = urlsplit(cfg["READ_DATABASE_URL"])
    if (endpoint.scheme, endpoint.hostname, endpoint.port, endpoint.username, endpoint.path) != ("postgresql", "127.0.0.1", 55434, "safety_reader", "/safety") or endpoint.query or endpoint.fragment:
        raise NotReady("Invalid reader endpoint")
    if os.getenv("READ_DATABASE_URL") != cfg["READ_DATABASE_URL"] or common.processing_version() != PROFILE:
        raise NotReady("Profile mismatch")
    if os.getenv("LAB_OCR_ANSWER_POLICY", "verify") != "verify":
        raise NotReady("OCR guard disabled")
    rows = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
    if len(rows) != len(EXPECTED) or {r["document_id"] for r in rows} != set(EXPECTED):
        raise NotReady("Unexpected document set")
    docs = {}
    for row in rows:
        doc_id = row["document_id"]
        if (row["file"], row["category"]) != EXPECTED[doc_id]:
            raise NotReady("Unexpected document")
        path = FOLDER / row["file"]
        if path.resolve().parent != FOLDER.resolve() or hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise NotReady("PDF identity mismatch")
        docs[doc_id] = (row, path)
    # Expose only the exact synthetic versions that are active in this local profile.
    with common.db(readonly=True) as conn:
        active = conn.execute("SELECT d.id AS document_id, v.sha256 FROM documents d JOIN versions v ON v.id=d.active_version WHERE v.status='READY' AND v.processing_version=%s", (PROFILE,)).fetchall()
    if {r["document_id"]: r["sha256"] for r in active} != {k: row["sha256"] for k,(row,_) in docs.items()}:
        raise NotReady("Active documents mismatch")
    return docs


def public_docs(docs):
    return [{k: row[k] for k in ("document_id","category","language","pdf_type","pages")} for row, _ in docs.values()]


def retry_evidence(review):
    retry = review.get("ocr_retry")
    if not retry:
        return {}
    # Only the chosen line may be described as directly observed.
    chosen = [s for s in retry.get("support", []) if s.get("observed_line") == retry["observed_line"]]
    if chosen and all(s.get("reconstruction") for s in chosen):
        methods = sorted({s["reconstruction"].get("method", "structure") for s in chosen})
        return {"reconstructed_line": retry["observed_line"], "reconstruction_methods": methods,
                "original_ocr_line": retry["original_line"]}
    return {"observed_line": retry["observed_line"], "original_ocr_line": retry["original_line"]}


def ask(question, category):
    if category not in CATEGORIES:
        raise ValueError("Invalid category")
    if not LOCK.acquire(blocking=False):
        raise NotReady("Another question is running")
    try:
        docs = catalog()
        import pymupdf
        import ocr
        import ocr_spacing
        from query_fallback import retry_empty
        import reader
        import retrieval
        hits = retrieval.search(category, question, 5)
        hits = retry_empty(retrieval.search, category, question, hits, 5)
        # Validate provenance before reading or returning any content.
        for hit in hits:
            row, _ = docs[hit["document_id"]]
            if hit["category"] != category or hit["sha256"] != row["sha256"] or hit["processing_version"] != PROFILE or not 1 <= hit["page"] <= row["pages"]:
                raise NotReady("Evidence identity mismatch")
        images, adaptive, line, rec, extended, spacing = {}, {}, {}, {}, {}, {}
        def key_for(hit):
            bbox = (hit.get("metadata") or {}).get("bbox") if hit["content_type"] == "image" else None
            if hit["content_type"] == "image" and not bbox:
                return None
            return (hit["document_id"], hit["page"], tuple(bbox or ()))
        def observe(hit, source):
            key = key_for(hit)
            if key is None:
                return []
            if key not in adaptive:
                with pymupdf.open(docs[key[0]][1]) as pdf:
                    page = pdf[key[1]-1]
                    clip = pymupdf.Rect(key[2]) if key[2] else page.rect
                    if clip.is_empty or not page.rect.contains(clip):
                        return []
                    images[key] = page.get_pixmap(clip=clip, dpi=ocr.OCR_DPI).tobytes("png")
                adaptive[key] = ocr.retry_views(images[key])
            return adaptive[key]
        def observe_line(hit, source):
            if not observe(hit, source):
                return []
            key = key_for(hit)
            cache_key = (key, source)
            if cache_key not in line:
                line[cache_key] = [ocr.reconstruct_date_view(source, v) for v in ocr.line_retry_views(images[key], source)]
            return line[cache_key]
        def observe_rec(hit, source):
            if not observe(hit, source):
                return []
            key = key_for(hit)
            cache_key = (key, source)
            if cache_key not in rec:
                rec[cache_key] = ocr.recognition_retry_views(images[key], source)
            return rec[cache_key]
        def observe_extended(hit, source):
            previous = observe_rec(hit, source)
            if not observe(hit, source):
                return []
            key = key_for(hit)
            cache_key = (key, source)
            if cache_key not in extended:
                extended[cache_key] = ocr.extended_recognition_views(images[key], source)
            return previous + extended[cache_key]
        def observe_spacing(hit, source):
            observations = observe_extended(hit, source)
            if not observations:
                return []
            key = key_for(hit)
            cache_key = (key, source)
            if cache_key not in spacing:
                spacing[cache_key] = ocr_spacing.reconstruct_views(images[key], source, observations)
            return spacing[cache_key]
        answer = reader.build_ocr_answer(reader.answer, observe)
        answer = reader.build_ocr_answer(answer, observe_line)
        answer = reader.build_ocr_answer(answer, observe_rec)
        answer = reader.build_ocr_answer(answer, observe_extended)
        answer = reader.build_ocr_answer(answer, observe_spacing)
        review = {}
        with patch.object(reader, "read", reader.build_reader(reader.read)):
            value, hit, rank = answer(question, hits, review)
        # No inferred hazard classification, no fabricated safety status.
        def evidence(h):
            return {k:h[k] for k in ("document_id","page","content_type","content")}
        if value is not None:
            original = hits[rank-1]
            result = evidence(original)
            result.update(retry_evidence(review))
            return {"status":"answered","answer":value,"evidence":[result],"review_required":review.get("ocr_review_required",False)}
        withheld = review.get("withheld", [])
        related = [evidence(hits[w["rank"]-1]) for w in withheld[:3] if 1 <= w["rank"] <= len(hits)]
        return {"status":"abstained","reason":"ocr_uncertain" if withheld else "no_verified_evidence","answer":None,"evidence":related,"review_required":bool(withheld)}
    finally:
        LOCK.release()
