"""Paired DEV evaluation on the unified root lab; never writes source files."""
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
LAB = ROOT
sys.path.insert(0, str(ROOT))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_sources(manifest):
    for entry in manifest["source_files"]:
        path = entry["path"]
        # Windows checkout line endings can differ from the original blob.
        if path == ".gitignore":
            continue  # unified local-state exclusions
        raw = (LAB / path).read_bytes()
        if path == "reader.py":
            raw = raw.replace(b"\r\n", b"\n").split(b"\n# --- SAFETY LAB IMPROVE 01 ---", 1)[0]
        if path == "ocr.py":
            raw = raw.replace(b"\r\n", b"\n").split(b"\n# --- SAFETY LAB IMPROVE 02 ---", 1)[0]
        variants = (raw, raw.replace(b"\r\n", b"\n"))
        hashes = {
            hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
            for data in variants
        }
        if entry["source_blob_sha"] not in hashes:
            raise RuntimeError(f"R1 source changed: {path}")


def main():
    from reader import VERSION, build_reader

    manifest = json.loads((ROOT / "docs/chapter15-source.json").read_text(encoding="utf-8"))
    check_sources(manifest)
    reference_path = ROOT / "docs/experiments/20261203/pdf-types-compare-r1-reference.json"
    reference = json.loads(reference_path.read_text(encoding="utf-8-sig"))
    os.environ.update(
        LAB_MODE="OFFLINE", LAB_DATA="synthetic", ENABLE_PAID_CALLS="0",
        LAB_CHUNKING="advanced", LAB_EMBEDDING_MODEL="hash-v1",
        LAB_CHUNK_SIZE="700", LAB_CHUNK_OVERLAP="100", LAB_OCR_ANSWER_POLICY="verify",
        LAB_DATA_DIR="data",
    )
    from dotenv import dotenv_values
    from scripts.bootstrap import MARKER, owned
    meta = json.loads(MARKER.read_text(encoding="utf-8"))
    if not owned(meta) or meta.get("port") != 55434:
        raise RuntimeError("Expected unified root DB ownership on port 55434")
    cfg = dotenv_values(ROOT / ".env")
    for key in ("DATABASE_URL", "READ_DATABASE_URL"):
        os.environ[key] = cfg[key]
    import common
    import reader
    import retrieval
    from scripts.pdf_types_lab import run_questions, metrics

    for key in ("DATABASE_URL", "READ_DATABASE_URL"):
        url = urlsplit(os.environ.get(key, ""))
        if url.hostname not in ("localhost", "127.0.0.1", "::1") or url.port != 55434:
            raise RuntimeError(f"{key}: expected local unified DB on port 55434")

    frozen = reference["results"]["advanced"]
    if reference["mode"] != "OFFLINE" or reference["embedding_model"] != "hash-v1":
        raise RuntimeError("Unexpected reference profile")
    if common.processing_version() != frozen["processing_version"]:
        raise RuntimeError("Processing version differs from the frozen reference")
    if len(frozen["items"]) != 30:
        raise RuntimeError("Expected 30 DEV questions")

    # Use identical ranked evidence for both readers; do not re-query the database.
    recorded = []
    search = retrieval.search

    def capture(*args, **kwargs):
        hits = search(*args, **kwargs)
        recorded.append((args, kwargs, hits))
        return hits

    with patch.object(retrieval, "search", capture):
        baseline = run_questions("advanced")
    replay = iter(recorded)

    def same_hits(*args, **kwargs):
        expected_args, expected_kwargs, hits = next(replay)
        if (args, kwargs) != (expected_args, expected_kwargs):
            raise RuntimeError("Question order or search settings changed")
        return hits

    with patch.object(retrieval, "search", same_hits), patch.object(reader, "read", build_reader(reader.read)):
        candidate = run_questions("advanced")
    if next(replay, None) is not None or len(recorded) != 30:
        raise RuntimeError("Search replay incomplete")

    before = {r["question_id"]: r for r in baseline}
    after = {r["question_id"]: r for r in candidate}
    old = {r["question_id"]: r for r in frozen["items"]}
    fields = ("expected", "answer", "correct", "abstained", "evidence_correct", "rank", "element_rank")
    if before.keys() != old.keys() or any(before[q][k] != old[q][k] for q in old for k in fields):
        raise RuntimeError("Frozen baseline not reproduced; no adoption decision")
    improved = [q for q in before if not before[q]["correct"] and after[q]["correct"]]
    regressions = [q for q in before if before[q]["correct"] and not after[q]["correct"]]
    bm, cm = metrics(baseline), metrics(candidate)
    # Replay search timing is not comparable to real DB search timing.
    bm.pop("mean_search_ms", None)
    cm.pop("mean_search_ms", None)
    passed = (
        "E14" in improved and not regressions
        and cm["answer_accuracy"] >= 25 / 30 - 0.0001
        and cm["false_answer_rate"] == 0
        and cm["abstention_accuracy"] == 1
        and cm["evidence_accuracy"] >= bm["evidence_accuracy"]
    )
    stamp = datetime.now(timezone.utc)
    report = {
        "experiment": VERSION, "gate": "PASS" if passed else "FAIL",
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "source_revision": manifest["revision"], "reference_sha256": digest(reference_path),
        "dataset_sha256": digest(LAB / "evaluation/extended-v1.json"),
        "profile": common.processing_version(), "evaluation_scope": "DEV; paired retrieval replay",
        "provider_calls": 0, "baseline": bm, "candidate": cm,
        "improved_questions": improved, "regressions": regressions,
        "remaining_failures": [q for q in after if not after[q]["correct"]],
        "baseline_items": baseline, "candidate_items": candidate,
    }
    output = LAB / "data/results" / f"reader-v1-{stamp.strftime('%Y%m%dT%H%M%S%fZ')}.json"
    with output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    summary = {k: v for k, v in report.items() if not k.endswith("_items")}
    print(json.dumps(dict(summary, saved=str(output)), ensure_ascii=True, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
