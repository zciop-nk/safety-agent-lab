"""DEV paired empty-result query fallback against the merged OCR candidate."""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    os.environ.update(LAB_MODE="OFFLINE", LAB_DATA="synthetic", ENABLE_PAID_CALLS="0",
                      LAB_CHUNKING="advanced", LAB_EMBEDDING_MODEL="hash-v1",
                      LAB_CHUNK_SIZE="700", LAB_CHUNK_OVERLAP="100",
                      LAB_OCR_ANSWER_POLICY="verify", LAB_DATA_DIR="data")
    from dotenv import dotenv_values
    from scripts.bootstrap import MARKER, owned
    meta = json.loads(MARKER.read_text(encoding="utf-8"))
    if not owned(meta) or meta.get("port") != 55434:
        raise RuntimeError("Expected owned local unified DB on port 55434")
    cfg = dotenv_values(ROOT / ".env")
    for key in ("DATABASE_URL", "READ_DATABASE_URL"):
        endpoint = urlsplit(cfg[key])
        if endpoint.hostname != "127.0.0.1" or endpoint.port != 55434:
            raise RuntimeError("Expected local unified DB")
        os.environ[key] = cfg[key]

    import pymupdf
    import common
    import ocr
    import ocr_spacing
    import raster_chart
    import reader
    import retrieval
    from query_fallback import retry_empty
    from scripts.evaluate_reader_v1 import check_sources, digest
    from scripts.pdf_types_lab import FOLDER, RESULTS, DATASET, manifest, metrics, run_questions

    provenance = json.loads((ROOT / "docs/chapter15-source.json").read_text(encoding="utf-8"))
    check_sources(provenance)
    reports = sorted(RESULTS.glob("query-v5-*.json"), reverse=True)
    reference = next((p for p in reports if json.loads(p.read_text(encoding="utf-8"))["gate"] == "PASS"), None)
    if reference is None:
        raise RuntimeError("Run scripts/evaluate_query_v5.py first")
    frozen = json.loads(reference.read_text(encoding="utf-8"))
    if frozen["dataset_sha256"] != digest(DATASET) or frozen["profile"] != common.processing_version():
        raise RuntimeError("Frozen query baseline profile mismatch")

    docs = {}
    for row in manifest():
        path = FOLDER / row["file"]
        if path.resolve().parent != FOLDER.resolve() or digest(path) != row["sha256"]:
            raise RuntimeError("Synthetic PDF identity mismatch")
        docs[row["document_id"]] = (path, row["sha256"])
    cache = {}
    images = {}
    line_cache = {}
    rec_cache = {}
    extended_cache = {}
    spacing_cache = {}
    def observe(hit, source):
        doc = docs.get(hit["document_id"])
        if doc is None or hit.get("sha256") != doc[1] or hit.get("processing_version") != frozen["profile"]:
            return []
        bbox = (hit.get("metadata") or {}).get("bbox") if hit["content_type"] == "image" else None
        if hit["content_type"] == "image" and not bbox:
            return []
        key = (hit["document_id"], hit["page"], tuple(bbox or ()))
        if key not in cache:
            with pymupdf.open(doc[0]) as pdf:
                page = pdf[hit["page"] - 1]
                clip = pymupdf.Rect(bbox) if bbox else page.rect
                if clip.is_empty or not page.rect.contains(clip):
                    return []
                # Re-read only the original retrieved page/region, not other documents.
                png = page.get_pixmap(clip=clip, dpi=ocr.OCR_DPI).tobytes("png")
                images[key] = png
                cache[key] = ocr.retry_views(png)
        return cache[key]

    def observe_line(hit, source):
        original = observe(hit, source)
        if not original:
            return []
        bbox = (hit.get("metadata") or {}).get("bbox") if hit["content_type"] == "image" else None
        key = (hit["document_id"], hit["page"], tuple(bbox or ()))
        line_key = (key, source)
        if line_key not in line_cache:
            line_cache[line_key] = ocr.line_retry_views(images[key], source)
        return [ocr.reconstruct_date_view(source, run) for run in line_cache[line_key]]

    def observe_recognition(hit, source):
        if not observe(hit, source):
            return []
        bbox = (hit.get("metadata") or {}).get("bbox") if hit["content_type"] == "image" else None
        key = (hit["document_id"], hit["page"], tuple(bbox or ()))
        rec_key = (key, source)
        if rec_key not in rec_cache:
            rec_cache[rec_key] = ocr.recognition_retry_views(images[key], source)
        return rec_cache[rec_key]

    def observe_extended(hit, source):
        previous = observe_recognition(hit, source)
        if not observe(hit, source):
            return []
        bbox = (hit.get("metadata") or {}).get("bbox") if hit["content_type"] == "image" else None
        key = (hit["document_id"], hit["page"], tuple(bbox or ()))
        rec_key = (key, source)
        if rec_key not in extended_cache:
            extended_cache[rec_key] = ocr.extended_recognition_views(images[key], source)
        return previous + extended_cache[rec_key]

    def observe_spacing(hit, source):
        observations = observe_extended(hit, source)
        if not observations:
            return []
        bbox = (hit.get("metadata") or {}).get("bbox") if hit["content_type"] == "image" else None
        key = (hit["document_id"], hit["page"], tuple(bbox or ()))
        cache_key = (key, source)
        if cache_key not in spacing_cache:
            spacing_cache[cache_key] = ocr_spacing.reconstruct_views(images[key], source, observations)
        return spacing_cache[cache_key]

    chart_cache = {}
    def observe_chart(hit):
        doc = docs.get(hit["document_id"])
        bbox = (hit.get("metadata") or {}).get("bbox")
        if doc is None or hit.get("sha256") != doc[1] or hit.get("processing_version") != frozen["profile"] or not bbox:
            return []
        key=(hit["document_id"],hit["page"],tuple(bbox))
        if key not in chart_cache:
            with pymupdf.open(doc[0]) as pdf:
                page=pdf[hit["page"]-1]
                clip=pymupdf.Rect(bbox)
                if clip.is_empty or not page.rect.contains(clip):
                    return []
                chart_cache[key]=[dict(raster_chart.analyze(page.get_pixmap(clip=clip,dpi=dpi).tobytes("png")),dpi=dpi) for dpi in (300,240)]
        return chart_cache[key]

    recorded = []
    search = retrieval.search
    def capture(*args, **kwargs):
        hits = retry_empty(search, args[0], args[1], search(*args, **kwargs), args[2])
        recorded.append((args, kwargs, hits))
        return hits

    original_answer = reader.answer
    adaptive_answer = reader.build_ocr_answer(original_answer, observe)
    line_answer = reader.build_ocr_answer(adaptive_answer, observe_line)
    rec_answer = reader.build_ocr_answer(line_answer, observe_recognition)
    extended_answer = reader.build_ocr_answer(rec_answer, observe_extended)
    baseline_answer = reader.build_ocr_answer(extended_answer, observe_spacing)
    with patch.object(reader, "read", reader.build_reader(reader.read)), patch.object(reader, "answer", baseline_answer), patch.object(retrieval, "search", capture):
        baseline = run_questions("advanced")

    fields = ("expected", "answer", "correct", "abstained", "evidence_correct", "rank", "element_rank")
    old = {row["question_id"]: row for row in frozen["candidate_items"]}
    before = {row["question_id"]: row for row in baseline}
    if before.keys() != old.keys() or any(before[q][k] != old[q][k] for q in old for k in fields):
        raise RuntimeError("Query baseline not reproduced")
    replay = iter(recorded)
    search_audit = []
    def candidate_search(*args, **kwargs):
        a, k, hits = next(replay)
        if (a, k) != (args, kwargs):
            raise RuntimeError("Search replay mismatch")
        return hits
    audit = []
    # Preserve all baseline successes, and only extend recognition on abstention.
    improved_answer = raster_chart.build_answer(baseline_answer, observe_chart)
    def audited_answer(question, hits, review=None):
        result = improved_answer(question, hits, review)
        if review is not None and ("ocr_retry" in review or review.get("ocr_retry_attempts") or review.get("chart_reconstruction")):
            audit.append({"question": question, "review": review,
                          "document_id": result[1]["document_id"] if result[1] else None,
                          "page": result[1]["page"] if result[1] else None})
        return result

    with patch.object(reader, "read", reader.build_reader(reader.read)), patch.object(reader, "answer", audited_answer), patch.object(retrieval, "search", candidate_search):
        candidate = run_questions("advanced")
    if len(recorded) != 30 or next(replay, None) is not None:
        raise RuntimeError("Incomplete replay")
    after = {row["question_id"]: row for row in candidate}
    improved = [q for q in before if not before[q]["correct"] and after[q]["correct"]]
    regressions = [q for q in before if before[q]["correct"] and not after[q]["correct"]]
    bm, cm = metrics(baseline), metrics(candidate)
    bm.pop("mean_search_ms", None)
    cm.pop("mean_search_ms", None)
    retrieval_regressions = [q for q in before if any(before[q][field] is not None and (after[q][field] is None or after[q][field] > before[q][field]) for field in ("rank", "element_rank"))]
    passed = not retrieval_regressions and bool(improved) and not regressions and cm["false_answer_rate"] == 0 and cm["abstention_accuracy"] == 1 and cm["evidence_accuracy"] >= bm["evidence_accuracy"] and all(after[q]["evidence_correct"] for q in improved)
    stamp = datetime.now(timezone.utc)
    report = {"experiment": "raster-chart-v6", "gate": "PASS" if passed else "FAIL",
              "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
              "reference": reference.name, "reference_sha256": digest(reference),
              "dataset_sha256": digest(DATASET), "profile": common.processing_version(),
              "provider_calls": 0, "evaluation_scope": "DEV; same ranked hits; two-resolution raster bar geometry",
              "baseline": bm, "candidate": cm, "improved_questions": improved,
              "regressions": regressions, "remaining_failures": [q for q in after if not after[q]["correct"]],
              "retrieval_regressions": retrieval_regressions, "chart_regions_checked": len(chart_cache),
              "retry_audit": audit, "chart_observations":[{"document_id":key[0],"page":key[1],"bbox":key[2],"views":views} for key,views in chart_cache.items()], "spacing_observations": [{"document_id": key[0][0], "page": key[0][1], "source": key[1], "views": views} for key, views in spacing_cache.items()], "extended_observations": [{"document_id": key[0][0], "page": key[0][1], "source": key[1], "views": views} for key, views in extended_cache.items()], "recognition_observations": [{"document_id": key[0][0], "page": key[0][1], "source": key[1], "views": views} for key, views in rec_cache.items()], "line_observations": [{"document_id": key[0][0], "page": key[0][1], "source": key[1], "views": views} for key, views in line_cache.items()], "baseline_items": baseline, "candidate_items": candidate}
    out = RESULTS / f"chart-v6-{stamp.strftime('%Y%m%dT%H%M%S%fZ')}.json"
    with out.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(json.dumps({**{k: v for k, v in report.items() if k not in ("baseline_items", "candidate_items", "retry_audit", "line_observations", "recognition_observations", "search_audit", "extended_observations", "spacing_observations", "chart_observations")}, "saved": str(out)}, ensure_ascii=True, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
