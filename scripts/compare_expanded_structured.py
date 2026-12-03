"""Replay the frozen Hybrid hits; isolate table and vector chart answer fallbacks."""
import json
import sys
import subprocess
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.compare_expanded_hash import BASE_MANIFEST,BASE_EVALUATION,BASE_INPUT,transitions
from scripts.evaluate_expanded_dev import DATA,REVIEW,read,sha,grade,metrics

REFERENCE=DATA/"results"/"hybrid-rrf-20261203T155856485606Z.json"


def main():
    import os
    os.environ.update(LAB_MODE="OFFLINE",LAB_DATA="synthetic",ENABLE_PAID_CALLS="0",LAB_OCR_ANSWER_POLICY="verify")
    from structured_fallback import StructuredFallback
    for path,digest in ((DATA/"manifest.json",BASE_MANIFEST),(REVIEW/"evaluation.json",BASE_EVALUATION),(REVIEW/"questions.json",BASE_INPUT)):
        if sha(path)!=digest:
            raise RuntimeError("Frozen artifact mismatch")
    ref=read(REFERENCE)
    if ref["commit"]!="59f8360b4834462c6171be0b807432c629e10dd1" or ref["gate"]!="PASS" or ref["evaluation_sha256"]!=BASE_EVALUATION or ref["manifest_sha256"]!=BASE_MANIFEST or ref["input_sha256"]!=BASE_INPUT:
        raise RuntimeError("Wrong Hybrid reference")
    inputs=read(REVIEW/"questions.json")
    if len(inputs)!=120 or any(set(q)!={"question_id","category","question","language"} for q in inputs):
        raise RuntimeError("Input schema mismatch")
    frozen={r["question_id"]:r["prediction"] for r in ref["candidate_items"]}
    if set(frozen)!={q["question_id"] for q in inputs}:
        raise RuntimeError("Prediction identity mismatch")
    manifest=read(DATA/"manifest.json")
    runtime=StructuredFallback(manifest,DATA)
    for q in inputs:
        for h in frozen[q["question_id"]]["hits"]:
            d=runtime.docs[h["document_id"]]
            if h["category"]!=q["category"] or h["category"]!=d[2] or h["sha256"]!=d[1]:
                raise RuntimeError("Invalid replay hit")
    # Frozen predictions and input only; answer labels are not supplied to the fallback.
    table={q["question_id"]:runtime.apply(q["question"],frozen[q["question_id"]],"table") for q in inputs}
    combined={q["question_id"]:runtime.apply(q["question"],table[q["question_id"]],"chart") for q in inputs}
    labels=read(REVIEW/"evaluation.json")["questions"]
    if [{k:q[k] for k in ("question_id","category","question","language")} for q in labels]!=inputs:
        raise RuntimeError("Label/input mismatch")
    def graded(preds):
        return [grade(q,preds[q["question_id"]]) for q in labels]
    before,mid,after=map(graded,(frozen,table,combined))
    if metrics(before)["grounded_accuracy"]!=.425 or metrics(before)["wrong_answers"]!=0:
        raise RuntimeError("Baseline metrics mismatch")
    def summary(rows):
        result=metrics(rows)
        # Inherited frozen timings are not candidate timings.
        result.pop("p50_ms");result.pop("p95_ms")
        return result
    def grouped(rows):
        return {g:summary([r for r in rows if r["group"]==g]) for g in sorted({r["group"] for r in rows})}
    table_gate=transitions(before,mid)
    chart_gate=transitions(mid,after)
    final_gate=transitions(before,after)
    result={"experiment":"expanded-structured-v1","commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "reference":REFERENCE.name,"reference_sha256":sha(REFERENCE),
            "evaluation_sha256":BASE_EVALUATION,"manifest_sha256":BASE_MANIFEST,"input_sha256":BASE_INPUT,
            "scope":"DEV provisional replay; unchanged Hybrid top5; table header matching then vector geometry fallback; no raster changes",
            "baseline":summary(before),"table_candidate":summary(mid),"candidate":summary(after),
            "table_gate":table_gate,"vector_gate":chart_gate,"candidate_by_group":grouped(after),**final_gate,
            "visual_review_pending":True,"independent_review":False,"database_modified":False,"provider_calls":0,
            "baseline_items":before,"table_items":mid,"candidate_items":after}
    out=DATA/"results"/("structured-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k not in ("baseline_items","table_items","candidate_items")}|{"saved":str(out)},ensure_ascii=False,indent=2))
    return 0 if result["gate"]=="PASS" and not table_gate["wrong_answers"] and not chart_gate["wrong_answers"] else 1

if __name__=="__main__":
    raise SystemExit(main())
