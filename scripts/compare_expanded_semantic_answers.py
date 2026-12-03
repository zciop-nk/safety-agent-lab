"""Compare freshly computed answers under Hybrid, E5 and Hybrid+E5 top5 rankings."""
import json
import os
import subprocess
import sys
import time
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.compare_expanded_hash import BASE_MANIFEST,BASE_EVALUATION,BASE_INPUT,comparable_row,transitions
from scripts.evaluate_expanded_dev import DATA,REVIEW,read,sha,grade,metrics

SEMANTIC=DATA/"results"/"semantic-20261203T164611020552Z.json"
BASELINE=DATA/"results"/"calculation-20261203T161744652284Z.json"
BASELINE_SHA="cdc08b0c130d3f2651410705fc2536d8678e613df4fd8a7ecded556babdc70df"
MODEL_HASHES={
    "config.json":"69137736cab8b8903a07fe8afaafdda25aac55415a12a55d1bffa9f581abf959",
    "model.safetensors":"1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477",
    "tokenizer.json":"0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    "tokenizer_config.json":"a1d6bc8734a6f635dc158508bef000f8e2e5a759c7d92f984b2c86e5ff53425b",
    "sentencepiece.bpe.model":"cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    "special_tokens_map.json":"d05497f1da52c5e09554c0cd874037a083e1dc1b9cfd48034d1c717f1afc07a7",
}
NAMES=("hybrid","e5","hybrid_e5")


def summary(rows):
    result=metrics(rows)
    # Shared OCR/render caches and prerecorded retrieval: not a latency test.
    result.pop("p50_ms")
    result.pop("p95_ms")
    return result


def main():
    os.environ.update(LAB_MODE="OFFLINE",LAB_DATA="synthetic",ENABLE_PAID_CALLS="0",
                      LAB_CHUNKING="advanced",LAB_EMBEDDING_MODEL="hash-v1",
                      LAB_CHUNK_SIZE="700",LAB_CHUNK_OVERLAP="100",LAB_OCR_ANSWER_POLICY="verify",
                      LAB_OCR="rapidocr",LAB_OCR_PAD="40",LAB_OCR_UNCLIP="1.8",LAB_OCR_MIN_CONFIDENCE="0.80")
    from expanded_runtime import Engine
    from structured_fallback import StructuredFallback
    from explicit_calculation import CalculationFallback
    from semantic_answer_replay import validate_hits,answer_ranked
    from expanded_hybrid import identity
    for path,digest in ((DATA/"manifest.json",BASE_MANIFEST),(REVIEW/"evaluation.json",BASE_EVALUATION),
                        (REVIEW/"questions.json",BASE_INPUT),(BASELINE,BASELINE_SHA)):
        if sha(path)!=digest:
            raise RuntimeError("Frozen artifact mismatch: "+str(path))
    report=read(SEMANTIC)
    if (report["commit"]!="78060d04dc0d22dca9ec00c345e9a0c98ee13e1b" or
        report["reference_sha256"]!=BASELINE_SHA or report["evaluation_sha256"]!=BASE_EVALUATION or
        report["model_files_sha256"]!=MODEL_HASHES or
        report["gates"]["e5"]["retrieval_gate"]!="PASS" or report["gates"]["hybrid_e5"]["retrieval_gate"]!="PASS"):
        raise RuntimeError("Wrong semantic report")
    inputs=read(REVIEW/"questions.json")
    if len(inputs)!=120 or len({q["question_id"] for q in inputs})!=120 or any(set(q)!={"question_id","category","question","language"} for q in inputs):
        raise RuntimeError("Input schema mismatch")
    manifest=read(DATA/"manifest.json")
    print("Validating original PDF chunks...",flush=True)
    engine=Engine(manifest,DATA)
    index={identity(h):h for h in engine.hits}
    if len(index)!=57 or len(index)!=len(engine.hits):
        raise RuntimeError("Chunk identity/count mismatch")
    structured=StructuredFallback(manifest,DATA)
    calculation=CalculationFallback(manifest,DATA)
    predictions={}
    for name in NAMES:
        rankings=report["rankings"][name]
        if len(rankings)!=len(inputs):
            raise RuntimeError("Ranking count mismatch")
        batch=[]
        for i,(q,hits) in enumerate(zip(inputs,rankings),1):
            validated=validate_hits(hits,q["category"],index)
            start=time.perf_counter()
            p=answer_ranked(q["question"],validated,engine,structured,calculation)
            p["latency_ms"]=round((time.perf_counter()-start)*1000,2)
            batch.append(p)
            if i%30==0:
                print(f"{name} answer replay {i}/120",flush=True)
        predictions[name]=batch
    # Expected answers are loaded only after the answer passes are complete.
    labels=read(REVIEW/"evaluation.json")["questions"]
    if [{k:q[k] for k in ("question_id","category","question","language")} for q in labels]!=inputs:
        raise RuntimeError("Label/input mismatch")
    rows={name:[grade(q,p) for q,p in zip(labels,preds)] for name,preds in predictions.items()}
    frozen=read(BASELINE)
    if [comparable_row(r) for r in rows["hybrid"]]!=[comparable_row(r) for r in frozen["candidate_items"]]:
        raise RuntimeError("Hybrid accepted answer baseline not reproduced")
    if summary(rows["hybrid"])["grounded_accuracy"]!=.525:
        raise RuntimeError("Baseline accuracy mismatch")
    for name in NAMES:
        s=summary(rows[name])
        expected=report["results"][name]
        for k in ("first_page_hit_at_1","first_page_hit_at_5","all_pages_at_5"):
            if s[k]!=expected[k]:
                raise RuntimeError("Saved retrieval metric not reproduced: "+name+" "+k)
    gates={name:transitions(rows["hybrid"],rows[name]) for name in NAMES[1:]}
    result={"experiment":"expanded-semantic-answer-replay-v1",
            "scope":"DEV provisional; fresh answer inference from stored top5; retrieval not recomputed; shared caches; page-level evidence",
            "commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "semantic_reference_sha256":sha(SEMANTIC),"calculation_reference_sha256":BASELINE_SHA,
            "evaluation_sha256":BASE_EVALUATION,"manifest_sha256":BASE_MANIFEST,"input_sha256":BASE_INPUT,
            "model_files_sha256":MODEL_HASHES,
            "results":{name:summary(rs) for name,rs in rows.items()},
            "gates":gates,
            "by_group":{name:{g:summary([r for r in rs if r["group"]==g]) for g in sorted({r["group"] for r in rs})} for name,rs in rows.items()},
            "by_language":{name:{g:summary([r for r in rs if r["language"]==g]) for g in sorted({r["language"] for r in rs})} for name,rs in rows.items()},
            "visual_review_pending":True,"independent_review":False,"database_modified":False,"provider_calls":0,
            "items":rows}
    out=DATA/"results"/("semantic-answer-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k not in ("items","by_group","by_language","model_files_sha256")}
                     |{"e5_by_group":result["by_group"]["e5"],"e5_by_language":result["by_language"]["e5"],"saved":str(out)},
                     ensure_ascii=False,indent=2))
    return 0 if any(g["gate"]=="PASS" for g in gates.values()) else 1


if __name__=="__main__":
    raise SystemExit(main())
