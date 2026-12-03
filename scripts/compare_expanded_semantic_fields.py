"""Use the installed E5 model to compare field-level DEV reader candidates."""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.compare_expanded_hash import BASE_MANIFEST,BASE_EVALUATION,BASE_INPUT,transitions
from scripts.compare_expanded_semantic_answers import MODEL_HASHES,summary
from scripts.evaluate_expanded_dev import DATA,REVIEW,read,sha,grade
from semantic_field_reader import candidates,predict,POLICIES

REFERENCE=DATA/"results"/"semantic-answer-20261203T165445657533Z.json"
SEMANTIC_SHA="fdd65be9085896cd9cb55cfef2dba22e3773508476b79963b96860668b919a5f"


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python",type=Path,required=True)
    parser.add_argument("--model-path",type=Path,required=True)
    args=parser.parse_args()
    os.environ.update(LAB_MODE="OFFLINE",LAB_DATA="synthetic",ENABLE_PAID_CALLS="0")
    import numpy as np
    import pymupdf
    from structured_fallback import StructuredFallback
    for path,digest in ((DATA/"manifest.json",BASE_MANIFEST),(REVIEW/"evaluation.json",BASE_EVALUATION),
                        (REVIEW/"questions.json",BASE_INPUT)):
        if sha(path)!=digest:
            raise RuntimeError("Frozen artifact mismatch")
    report=read(REFERENCE)
    if (report["commit"]!="bfec84c400b2a57e730c84b1de039454ecf44883" or
        report["semantic_reference_sha256"]!=SEMANTIC_SHA or report["evaluation_sha256"]!=BASE_EVALUATION or
        report["manifest_sha256"]!=BASE_MANIFEST or report["input_sha256"]!=BASE_INPUT or
        report["model_files_sha256"]!=MODEL_HASHES or report["gates"]["e5"]["gate"]!="PASS"):
        raise RuntimeError("Wrong semantic answer reference")
    inputs=read(REVIEW/"questions.json")
    if len(inputs)!=120 or len({q["question_id"] for q in inputs})!=120 or any(set(q)!={"question_id","category","question","language"} for q in inputs):
        raise RuntimeError("Input schema mismatch")
    old={r["question_id"]:r["prediction"] for r in report["items"]["e5"]}
    if set(old)!={q["question_id"] for q in inputs}:
        raise RuntimeError("Question identity mismatch")
    docs=StructuredFallback(read(DATA/"manifest.json"),DATA).docs
    pages={}
    def verify(hit,line):
        path,digest,category=docs[hit["document_id"]]
        if hit["sha256"]!=digest or hit["category"]!=category:
            raise RuntimeError("Evidence identity mismatch")
        key=(hit["document_id"],hit["page"])
        if key not in pages:
            with pymupdf.open(path) as pdf:
                if not 1<=key[1]<=len(pdf):
                    raise RuntimeError("Invalid source page")
                pages[key]=[s.strip() for s in pdf[key[1]-1].get_text().splitlines()]
        return pages[key].count(line)==1
    requests={}
    for q in inputs:
        p=old[q["question_id"]]
        if any(h["category"]!=q["category"] for h in p["hits"]):
            raise RuntimeError("Category mismatch")
        if p["answer"] is None:
            cs=candidates(q["question"],p["hits"],verify)
            if cs:
                requests[q["question_id"]]=cs
    queries=sorted({q["question"] for q in inputs if q["question_id"] in requests})
    passages=sorted({c[k] for cs in requests.values() for c in cs for k in ("passage","context")})
    scores={}
    if queries:
        for name,digest in MODEL_HASHES.items():
            if sha(args.model_path/name)!=digest:
                raise RuntimeError("Model hash mismatch: "+name)
        payload={"model_path":str(args.model_path.resolve()),"passages":passages,"queries":queries}
        proc=subprocess.run([str(args.python.resolve()),str(ROOT/"scripts"/"local_e5_worker.py")],
                            input=json.dumps(payload,ensure_ascii=True),encoding="utf-8",capture_output=True,check=True)
        vectors=json.loads(proc.stdout)
        if vectors["files_sha256"]!=MODEL_HASHES:
            raise RuntimeError("Worker model hash mismatch")
        pvec=np.asarray(vectors["passages"],dtype=np.float32)
        qvec=np.asarray(vectors["queries"],dtype=np.float32)
        for arr,n in ((pvec,len(passages)),(qvec,len(queries))):
            if arr.shape!=(n,384) or not np.isfinite(arr).all() or not np.allclose(np.linalg.norm(arr,axis=1),1,atol=.001):
                raise RuntimeError("Invalid embedding matrix")
        pmap=dict(zip(passages,pvec));qmap=dict(zip(queries,qvec))
        for q in inputs:
            if q["question_id"] not in requests:
                continue
            v=qmap[q["question"]]
            items=[]
            for c in requests[q["question_id"]]:
                a=float(v@pmap[c["passage"]]);b=float(v@pmap[c["context"]])
                items.append(dict(c,key_score=a,context_score=b,score=(a+b)/2))
            scores[q["question_id"]]=items
    predictions={name:{q["question_id"]:predict(old[q["question_id"]],scores.get(q["question_id"],[]),policy)
                      for q in inputs} for name,policy in POLICIES.items()}
    # Labels are used only for grading; the worker receives no values or labels.
    labels=read(REVIEW/"evaluation.json")["questions"]
    if [{k:q[k] for k in ("question_id","category","question","language")} for q in labels]!=inputs:
        raise RuntimeError("Label/input mismatch")
    before=[grade(q,old[q["question_id"]]) for q in labels]
    if summary(before)!=report["results"]["e5"]:
        raise RuntimeError("Baseline metrics mismatch")
    after={name:[grade(q,p[q["question_id"]]) for q in labels] for name,p in predictions.items()}
    gates={name:transitions(before,rs) for name,rs in after.items()}
    result={"experiment":"expanded-semantic-field-reader-v1",
            "scope":"DEV provisional; frozen E5 hits and previous answers; text-layer numeric/date fields only; no entailment model",
            "commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "reference":REFERENCE.name,"reference_sha256":sha(REFERENCE),"evaluation_sha256":BASE_EVALUATION,
            "manifest_sha256":BASE_MANIFEST,"input_sha256":BASE_INPUT,"model_files_sha256":MODEL_HASHES,
            "eligible_questions_with_fields":len(requests),"embedded_field_strings":len(passages),"policies":POLICIES,
            "baseline":summary(before),"candidates":{name:summary(rs) for name,rs in after.items()},"gates":gates,
            "by_group":{name:{g:summary([row for row in rs if row["group"]==g]) for g in sorted({row["group"] for row in rs})} for name,rs in after.items()},
            "visual_review_pending":True,"independent_review":False,"database_modified":False,"provider_calls":0,
            "items":after,"field_scores":scores}
    out=DATA/"results"/("semantic-field-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k not in ("items","field_scores","by_group","model_files_sha256")}
                     |{"multilingual_by_policy":{name:g["multilingual"] for name,g in result["by_group"].items()},"saved":str(out)},
                     ensure_ascii=False,indent=2))
    return 0 if any(g["gate"]=="PASS" for g in gates.values()) else 1

if __name__=="__main__":
    raise SystemExit(main())
