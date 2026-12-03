"""Provisional strict DEV score; no DB modifications. Runtime never sees labels."""
import os
import sys
import json
import hashlib
import subprocess
import time
from datetime import datetime,timezone
from pathlib import Path
from collections import Counter

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
DATA=ROOT/"data"/"expanded-dev-v1"
REVIEW=DATA/"review-v1"


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def grade(q,p):
    from reader import matches
    expected={(e["document_id"],e["page"]) for e in q["expected_evidence"]}
    actual={(e["document_id"],e["page"]) for e in p["evidence"]}
    ranked=[(h["document_id"],h["page"]) for h in p["hits"]]
    rank=next((i for i,h in enumerate(ranked,1) if h in expected),None)
    answered=p["answer"] is not None
    correct=matches(p["answer"],q["expected_answer"]) if q["answerable"] else not answered
    evidence_correct=bool(expected) and expected<=actual
    return {"question_id":q["question_id"],"group":q["group"],"language":q["language"],
            "challenge":q["challenge"],"answerable":q["answerable"],"expected":q["expected_answer"],
            "answer":p["answer"],"correct":correct,"abstained":not answered,"evidence_correct":evidence_correct,
            "grounded_correct":correct and (evidence_correct if q["answerable"] else True),
            "first_page_rank":rank,"all_pages_at_5":bool(expected) and expected<=set(ranked),
            "failure":None if correct and (not q["answerable"] or evidence_correct) else
                ("wrong_or_unexpected_answer" if answered and not correct else "wrong_evidence" if answered else
                 "retrieval_missing_page" if not expected<=set(ranked) else "reader_or_extraction_abstention"),
            "latency_ms":p["latency_ms"],"prediction":p}


def metrics(rows):
    import numpy as np
    a=[r for r in rows if r["answerable"]]
    u=[r for r in rows if not r["answerable"]]
    answered=[r for r in rows if not r["abstained"]]
    wrong=sum(not r["correct"] for r in answered)
    rate=lambda n,d:round(n/d,4) if d else None
    return {"n":len(rows),"answerable":len(a),"unanswerable":len(u),"answered":len(answered),
            "answer_accuracy":rate(sum(r["correct"] for r in rows),len(rows)),
            "answerable_accuracy":rate(sum(r["correct"] for r in a),len(a)),
            "grounded_accuracy":rate(sum(r["grounded_correct"] for r in rows),len(rows)),
            "all_evidence_pages_accuracy":rate(sum(r["evidence_correct"] for r in a),len(a)),
            "first_page_hit_at_1":rate(sum(r["first_page_rank"]==1 for r in a),len(a)),
            "first_page_hit_at_5":rate(sum(r["first_page_rank"] is not None for r in a),len(a)),
            "all_pages_at_5":rate(sum(r["all_pages_at_5"] for r in a),len(a)),
            "first_page_mrr":rate(sum(1/r["first_page_rank"] for r in a if r["first_page_rank"]),len(a)),
            "abstention_accuracy":rate(sum(r["abstained"] for r in u),len(u)),
            "wrong_answers":wrong,"false_answer_rate_all":rate(wrong,len(rows)),
            "false_answer_rate_answered":rate(wrong,len(answered)),
            "p50_ms":round(float(np.percentile([r["latency_ms"] for r in rows],50)),2),
            "p95_ms":round(float(np.percentile([r["latency_ms"] for r in rows],95)),2),
            "failure_counts":dict(Counter(r["failure"] for r in rows if r["failure"]))}


def main():
    os.environ.update(LAB_MODE="OFFLINE",LAB_DATA="synthetic",ENABLE_PAID_CALLS="0",
                      LAB_CHUNKING="advanced",LAB_EMBEDDING_MODEL="hash-v1",
                      LAB_CHUNK_SIZE="700",LAB_CHUNK_OVERLAP="100",LAB_OCR_ANSWER_POLICY="verify",
                      LAB_OCR="rapidocr",LAB_OCR_PAD="40",LAB_OCR_UNCLIP="1.8",LAB_OCR_MIN_CONFIDENCE="0.80")
    from expanded_runtime import Engine
    audit=read(REVIEW/"review.json")
    for k,path in (("manifest_sha256",DATA/"manifest.json"),("evaluation_sha256",REVIEW/"evaluation.json"),("input_sha256",REVIEW/"questions.json")):
        if sha(path)!=audit[k]:
            raise RuntimeError("Reviewed artifact hash mismatch")
    inputs=read(REVIEW/"questions.json")
    if len(inputs)!=120 or any(set(q)!={"question_id","category","question","language"} for q in inputs):
        raise RuntimeError("Input schema mismatch")
    manifest=read(DATA/"manifest.json")
    start=time.perf_counter()
    engine=Engine(manifest,DATA)
    index_ms=round((time.perf_counter()-start)*1000,2)
    predictions={}
    for i,q in enumerate(inputs,1):
        start=time.perf_counter()
        p=engine.invoke(q["question"],q["category"])
        p["latency_ms"]=round((time.perf_counter()-start)*1000,2)
        predictions[q["question_id"]]=p
        if i%20==0:
            print(f"Evaluated {i}/120",flush=True)
    # Load labels only after producing all predictions.
    labels=read(REVIEW/"evaluation.json")["questions"]
    if [{k:q[k] for k in ("question_id","category","question","language")} for q in labels]!=inputs:
        raise RuntimeError("Labels/input mismatch")
    rows=[grade(q,predictions[q["question_id"]]) for q in labels]
    def breakdown(key):
        return {v:metrics([r for r in rows if r[key]==v]) for v in sorted({r[key] for r in rows})}
    result={"status":"MEASURED_DEV_PROVISIONAL","commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "dataset":"expanded-dev-v1-reviewed","split":"dev","profile":engine.profile,
            "index":"in_memory_float32_cosine; category-wide top5; existing empty-result fallback",
            "comparison_limit":"Not PostgreSQL timing or exact rank equivalence; strict answer strings and page evidence only; no element coordinates scoring yet",
            "visual_review_pending":True,"independent_review":False,"database_modified":False,"provider_calls":0,
            "manifest_sha256":audit["manifest_sha256"],"evaluation_sha256":audit["evaluation_sha256"],"input_sha256":audit["input_sha256"],
            "grader_sha256":sha(Path(__file__)),"runtime_sha256":sha(ROOT/"expanded_runtime.py"),
            "index_ms":index_ms,"chunks":len(engine.hits),"metrics":metrics(rows),
            "by_group":breakdown("group"),"by_language":breakdown("language"),"by_challenge":breakdown("challenge"),
            "extraction":engine.extraction,"items":rows}
    out=DATA/"results"
    out.mkdir(exist_ok=True)
    path=out/("baseline-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with path.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k not in ("items","extraction","by_challenge")}|{"saved":str(path)},ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
