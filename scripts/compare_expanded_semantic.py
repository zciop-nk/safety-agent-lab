"""Retrieval-only comparison on frozen expanded DEV; optional local E5 worker."""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.compare_expanded_hash import BASE_MANIFEST,BASE_EVALUATION,BASE_INPUT,identity
from scripts.evaluate_expanded_dev import DATA,REVIEW,read,sha
REFERENCE=DATA/"results"/"calculation-20261203T161744652284Z.json"

def score(rows):
    a=[r for r in rows if r["answerable"]]
    n=len(a)
    return {"answerable":n,"first_page_hit_at_1":round(sum(r["rank"]==1 for r in a)/n,4),
            "first_page_hit_at_5":round(sum(r["rank"] is not None for r in a)/n,4),
            "all_pages_at_5":round(sum(r["all_pages"] for r in a)/n,4),
            "mrr":round(sum(1/r["rank"] for r in a if r["rank"])/n,4)}

def grade(q,hits,protected):
    expected={(e["document_id"],e["page"]) for e in q["expected_evidence"]}
    ranked=[(h["document_id"],h["page"]) for h in hits]
    return {"question_id":q["question_id"],"language":q["language"],"group":q["group"],
            "answerable":q["answerable"],"rank":next((i for i,h in enumerate(ranked,1) if h in expected),None),
            "all_pages":bool(expected) and expected<=set(ranked),
            "protected_evidence_retained":set(protected)<={identity(h) for h in hits}}

def compare(before,after):
    if [r["question_id"] for r in before]!=[r["question_id"] for r in after]:
        raise RuntimeError("Question IDs changed")
    gain=[a["question_id"] for b,a in zip(before,after) if not b["all_pages"] and a["all_pages"]]
    loss=[a["question_id"] for b,a in zip(before,after) if b["all_pages"] and not a["all_pages"]]
    protected=[a["question_id"] for a in after if not a["protected_evidence_retained"]]
    return {"retrieval_gate":"PASS" if gain and not loss and not protected else "FAIL",
            "all_pages_improved":gain,"all_pages_regressed":loss,"accepted_evidence_missing":protected}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python",required=True,type=Path)
    parser.add_argument("--model-path",required=True,type=Path)
    args=parser.parse_args()
    if not args.python.is_file() or not (args.model_path/"model.safetensors").is_file():
        raise RuntimeError("Explicit local model and isolated Python environment required")
    os.environ.update(LAB_MODE="OFFLINE",LAB_DATA="synthetic",ENABLE_PAID_CALLS="0",
                      LAB_CHUNKING="advanced",LAB_EMBEDDING_MODEL="hash-v1",
                      LAB_CHUNK_SIZE="700",LAB_CHUNK_OVERLAP="100",LAB_OCR_ANSWER_POLICY="verify",
                      LAB_OCR="rapidocr",LAB_OCR_PAD="40",LAB_OCR_UNCLIP="1.8",LAB_OCR_MIN_CONFIDENCE="0.80")
    import numpy as np
    from expanded_runtime import Engine
    from expanded_hybrid import Hybrid,fuse
    from query_fallback import normalized_query,retry_empty
    for path,digest in ((DATA/"manifest.json",BASE_MANIFEST),(REVIEW/"evaluation.json",BASE_EVALUATION),(REVIEW/"questions.json",BASE_INPUT)):
        if sha(path)!=digest:
            raise RuntimeError("Frozen artifact mismatch")
    inputs=read(REVIEW/"questions.json")
    if len(inputs)!=120 or any(set(q)!={"question_id","category","question","language"} for q in inputs):
        raise RuntimeError("Input schema mismatch")
    engine=Engine(read(DATA/"manifest.json"),DATA)
    if len(engine.hits)!=57:
        raise RuntimeError("Chunk count mismatch")
    hybrid=Hybrid(engine)
    queries=sorted({v for q in inputs for v in (q["question"],normalized_query(q["question"])) if v})
    payload={"model_path":str(args.model_path.resolve()),"passages":[h["content"] for h in engine.hits],"queries":queries}
    response=subprocess.run([str(args.python.resolve()),str(ROOT/"scripts"/"local_e5_worker.py")],
                            input=json.dumps(payload,ensure_ascii=True),encoding="utf-8",capture_output=True,check=True)
    vectors=json.loads(response.stdout)
    passages=np.asarray(vectors["passages"],dtype=np.float32)
    query_vectors=np.asarray(vectors["queries"],dtype=np.float32)
    for arr,n in ((passages,len(engine.hits)),(query_vectors,len(queries))):
        if arr.shape!=(n,384) or not np.isfinite(arr).all() or not np.allclose(np.linalg.norm(arr,axis=1),1,atol=.001):
            raise RuntimeError("Invalid embedding matrix")
    lookup=dict(zip(queries,query_vectors))
    def semantic(category,query,top_k=5,candidate_version=None,trace_id=None):
        if candidate_version not in (None,1):
            return []
        scores=passages@lookup[query]
        return sorted([dict(h,score=float(s)) for h,s in zip(engine.hits,scores) if h["category"]==category],
                      key=lambda h:(-h["score"],identity(h)))[:top_k]
    def fused(category,query,top_k=5,candidate_version=None,trace_id=None):
        return fuse([hybrid.search(category,query,10,candidate_version,trace_id),
                     semantic(category,query,10,candidate_version,trace_id)],limit=top_k)
    rankings={}
    for name,search in (("hybrid",hybrid.search),("e5",semantic),("hybrid_e5",fused)):
        rankings[name]=[retry_empty(search,q["category"],q["question"],search(q["category"],q["question"],5),5) for q in inputs]
    # Labels and previous accepted evidence are consulted only after ranking.
    ref=read(REFERENCE)
    if ref["commit"]!="05171bc61ec3616e47f19cb3be202abb2c8fa614" or ref["gate"]!="PASS" or ref["evaluation_sha256"]!=BASE_EVALUATION or ref["manifest_sha256"]!=BASE_MANIFEST or ref["input_sha256"]!=BASE_INPUT:
        raise RuntimeError("Wrong frozen reference")
    frozen={r["question_id"]:r for r in ref["candidate_items"]}
    for q,hits in zip(inputs,rankings["hybrid"]):
        if [identity(h) for h in hits]!=[identity(h) for h in frozen[q["question_id"]]["prediction"]["hits"]]:
            raise RuntimeError("Hybrid ranking not reproduced")
    labels=read(REVIEW/"evaluation.json")["questions"]
    if [{k:q[k] for k in ("question_id","category","question","language")} for q in labels]!=inputs:
        raise RuntimeError("Label mismatch")
    rows={name:[grade(q,hits,[identity(h) for h in frozen[q["question_id"]]["prediction"]["evidence"]])
                for q,hits in zip(labels,results)] for name,results in rankings.items()}
    result={"experiment":"expanded-local-e5-retrieval","scope":"retrieval only; no new answer predictions or service adoption",
            "commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "reference_sha256":sha(REFERENCE),"evaluation_sha256":BASE_EVALUATION,"model":"local E5 candidate; identity by file hash",
            "model_files_sha256":vectors["files_sha256"],"torch":vectors["torch"],"transformers":vectors["transformers"],
            "results":{name:score(rs) for name,rs in rows.items()},
            "gates":{name:compare(rows["hybrid"],rows[name]) for name in ("e5","hybrid_e5")},
            "by_language":{name:{lang:score([r for r in rs if r["language"]==lang]) for lang in ("ko","en","mixed")} for name,rs in rows.items()},
            "database_modified":False,"provider_calls":0,"independent_review":False,
            "items":rows,"rankings":rankings}
    out=DATA/"results"/("semantic-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k not in ("items","rankings")}|{"saved":str(out)},ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
