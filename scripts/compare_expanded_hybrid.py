"""Paired expanded DEV retrieval experiment; same extracted chunks and Reader."""
import os
import sys
import json
import time
import subprocess
from pathlib import Path
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.evaluate_expanded_dev import DATA, REVIEW, read, sha, grade, metrics

BASELINE=DATA/"results"/"baseline-20261203T153657290877Z.json"
BASE_COMMIT="8c894bfc4a9ca37751b7ebaef500e12fef8d05eb"
BASE_EVALUATION="ea557c41d92f15b2fa93fd7ae1c1a78f17a7a27a5f213e2896ce0f68ea3ef3de"
BASE_INPUT="41dfa5c1696cad3f31b6358961c447107ef26c2e023fe17e57781308ca39971c"
BASE_MANIFEST="4c0b42fb89f9780f135c2a8e0915f7b5589d88d89ddefee28f9cbd1393f6e327"


def identity(hit):
    return tuple(hit[k] for k in ("document_id","page","chunk_index","content_type"))


def comparable_row(row):
    p=row["prediction"]
    return (row["question_id"],row["answer"],row["grounded_correct"],row["correct"],
            row["abstained"],row["evidence_correct"],row["first_page_rank"],row["all_pages_at_5"],
            tuple(identity(h) for h in p["hits"]),tuple(identity(h) for h in p["evidence"]))


def transitions(before,after):
    b={r["question_id"]:r for r in before}
    a={r["question_id"]:r for r in after}
    if b.keys()!=a.keys() or len(b)!=len(before) or len(a)!=len(after):
        raise ValueError("Question identity mismatch")
    gain=[q for q in b if not b[q]["grounded_correct"] and a[q]["grounded_correct"]]
    loss=[q for q in b if b[q]["grounded_correct"] and not a[q]["grounded_correct"]]
    pages_gain=[q for q in b if not b[q]["all_pages_at_5"] and a[q]["all_pages_at_5"]]
    pages_loss=[q for q in b if b[q]["all_pages_at_5"] and not a[q]["all_pages_at_5"]]
    wrong=[q for q in a if not a[q]["correct"] and not a[q]["abstained"]]
    gate=not loss and not pages_loss and not wrong and bool(gain or pages_gain)
    return {"gate":"PASS" if gate else "FAIL","grounded_improved":gain,"grounded_regressed":loss,
            "all_pages_improved":pages_gain,"all_pages_regressed":pages_loss,"wrong_answers":wrong,
            "answer_improvement":bool(gain)}


def select_model(engine,model):
    import common
    import numpy as np
    if model not in ("hash-v1","hash-ko-v1"):
        raise ValueError("Unsupported comparison model")
    engine.model=model
    engine.vectors=np.asarray([common.offline_vector(h["content"],model) for h in engine.hits],dtype=np.float32)
    engine.vectors/=np.linalg.norm(engine.vectors,axis=1,keepdims=True)


def run(engine,inputs,label):
    predictions=[]
    for i,q in enumerate(inputs,1):
        start=time.perf_counter()
        p=engine.invoke(q["question"],q["category"])
        p["latency_ms"]=round((time.perf_counter()-start)*1000,2)
        predictions.append(p)
        if i%30==0:
            print(f"{label} {i}/{len(inputs)}",flush=True)
    return predictions


def main():
    os.environ.update(LAB_MODE="OFFLINE",LAB_DATA="synthetic",ENABLE_PAID_CALLS="0",
                      LAB_CHUNKING="advanced",LAB_EMBEDDING_MODEL="hash-v1",
                      LAB_CHUNK_SIZE="700",LAB_CHUNK_OVERLAP="100",LAB_OCR_ANSWER_POLICY="verify",
                      LAB_OCR="rapidocr",LAB_OCR_PAD="40",LAB_OCR_UNCLIP="1.8",LAB_OCR_MIN_CONFIDENCE="0.80")
    from expanded_runtime import Engine
    for path,digest in ((DATA/"manifest.json",BASE_MANIFEST),(REVIEW/"evaluation.json",BASE_EVALUATION),
                        (REVIEW/"questions.json",BASE_INPUT)):
        if sha(path)!=digest:
            raise RuntimeError("Frozen artifact differs: "+str(path))
    # Only input records and the manifest are passed into the runtime.
    inputs=read(REVIEW/"questions.json")
    if len(inputs)!=120 or any(set(q)!={"question_id","category","question","language"} for q in inputs):
        raise RuntimeError("Input schema mismatch")
    engine=Engine(read(DATA/"manifest.json"),DATA)
    if len(engine.hits)!=57:
        raise RuntimeError("Baseline extraction chunk count differs")
    base_predictions=run(engine,inputs,"hash-v1")
    start=time.perf_counter()
    from expanded_hybrid import Hybrid
    hybrid=Hybrid(engine)
    engine.search=hybrid.search
    rebuild_ms=round((time.perf_counter()-start)*1000,2)
    candidate_predictions=run(engine,inputs,"BM25+RRF")
    # Same grader; open reference and labels only after both prediction passes.
    frozen=read(BASELINE)
    if (frozen["commit"]!=BASE_COMMIT or frozen["evaluation_sha256"]!=BASE_EVALUATION or
        frozen["input_sha256"]!=BASE_INPUT or frozen["manifest_sha256"]!=BASE_MANIFEST or
        frozen["runtime_sha256"]!=sha(ROOT/"expanded_runtime.py") or
        frozen["grader_sha256"]!=sha(ROOT/"scripts"/"evaluate_expanded_dev.py") or
        frozen["profile"]!=engine.profile):
        raise RuntimeError("Frozen baseline identity mismatch")
    labels=read(REVIEW/"evaluation.json")["questions"]
    if [{k:q[k] for k in ("question_id","category","question","language")} for q in labels]!=inputs:
        raise RuntimeError("Input/label mismatch")
    before=[grade(q,p) for q,p in zip(labels,base_predictions)]
    after=[grade(q,p) for q,p in zip(labels,candidate_predictions)]
    if [comparable_row(r) for r in before]!=[comparable_row(r) for r in frozen["items"]]:
        raise RuntimeError("Baseline predictions/ranks were not reproduced")
    def by_group(rows,key):
        return {g:metrics([r for r in rows if r[key]==g]) for g in sorted({r[key] for r in rows})}
    result={"experiment":"expanded-hybrid-rrf-v1","commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "reference":BASELINE.name,"reference_sha256":sha(BASELINE),"evaluation_sha256":BASE_EVALUATION,
            "manifest_sha256":BASE_MANIFEST,"input_sha256":BASE_INPUT,"baseline_model":"hash-v1","candidate_model":"hash-v1+hash-ko-v1+BM25; RRF k=60",
            "extraction_profile":engine.profile,"chunks":len(engine.hits),"reindex_ms":rebuild_ms,
            "scope":"DEV provisional; unchanged extraction and reader; in-memory cosine top5; three ranked lists, depth 10, fixed RRF k=60",
            "latency_limit":"Shared warm OCR caches in candidate pass; no fair end-to-end latency comparison",
            "baseline":metrics(before),"candidate":metrics(after),"candidate_by_language":by_group(after,"language"),
            "candidate_by_group":by_group(after,"group"),**transitions(before,after),
            "visual_review_pending":True,"independent_review":False,"database_modified":False,"provider_calls":0,
            "baseline_items":before,"candidate_items":after}
    path=DATA/"results"/("hybrid-rrf-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with path.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k not in ("baseline_items","candidate_items")}|{"saved":str(path)},ensure_ascii=False,indent=2))
    return 0 if result["gate"]=="PASS" else 1


if __name__=="__main__":
    raise SystemExit(main())
