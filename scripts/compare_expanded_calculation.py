"""Replay the frozen structured-answer DEV result; add explicit arithmetic only."""
import json
import sys
import subprocess
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.compare_expanded_hash import BASE_MANIFEST,BASE_EVALUATION,BASE_INPUT,transitions
from scripts.evaluate_expanded_dev import DATA,REVIEW,read,sha,grade,metrics

REFERENCE=DATA/"results"/"structured-20261203T161047226800Z.json"


def main():
    import os
    os.environ.update(LAB_MODE="OFFLINE",LAB_DATA="synthetic",ENABLE_PAID_CALLS="0",LAB_OCR_ANSWER_POLICY="verify")
    from explicit_calculation import CalculationFallback
    for path,digest in ((DATA/"manifest.json",BASE_MANIFEST),(REVIEW/"evaluation.json",BASE_EVALUATION),(REVIEW/"questions.json",BASE_INPUT)):
        if sha(path)!=digest:
            raise RuntimeError("Frozen artifact mismatch")
    ref=read(REFERENCE)
    if ref["commit"]!="cca12d085ae80b223290545d1f475d4520037a48" or ref["gate"]!="PASS" or ref["evaluation_sha256"]!=BASE_EVALUATION or ref["manifest_sha256"]!=BASE_MANIFEST or ref["input_sha256"]!=BASE_INPUT:
        raise RuntimeError("Wrong structured reference")
    inputs=read(REVIEW/"questions.json")
    if len(inputs)!=120 or any(set(q)!={"question_id","category","question","language"} for q in inputs):
        raise RuntimeError("Input schema mismatch")
    frozen={r["question_id"]:r["prediction"] for r in ref["candidate_items"]}
    if set(frozen)!={q["question_id"] for q in inputs}:
        raise RuntimeError("Prediction identity mismatch")
    manifest=read(DATA/"manifest.json")
    runtime=CalculationFallback(manifest,DATA)
    for q in inputs:
        for h in frozen[q["question_id"]]["hits"]:
            d=runtime.docs[h["document_id"]]
            if h["category"]!=q["category"] or h["category"]!=d[2] or h["sha256"]!=d[1]:
                raise RuntimeError("Invalid replay hit")
    # Frozen predictions and input only; answer labels are not supplied to the fallback.
    combined={q["question_id"]:runtime.apply(q["question"],frozen[q["question_id"]]) for q in inputs}
    labels=read(REVIEW/"evaluation.json")["questions"]
    if [{k:q[k] for k in ("question_id","category","question","language")} for q in labels]!=inputs:
        raise RuntimeError("Label/input mismatch")
    def graded(preds):
        return [grade(q,preds[q["question_id"]]) for q in labels]
    before,after=map(graded,(frozen,combined))
    if metrics(before)["grounded_accuracy"]!=.5 or metrics(before)["wrong_answers"]!=0:
        raise RuntimeError("Baseline metrics mismatch")
    def summary(rows):
        result=metrics(rows)
        # Inherited frozen timings are not candidate timings.
        result.pop("p50_ms");result.pop("p95_ms")
        return result
    def grouped(rows):
        return {g:summary([r for r in rows if r["group"]==g]) for g in sorted({r["group"] for r in rows})}
    final_gate=transitions(before,after)
    result={"experiment":"expanded-calculation-v1","commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "reference":REFERENCE.name,"reference_sha256":sha(REFERENCE),
            "evaluation_sha256":BASE_EVALUATION,"manifest_sha256":BASE_MANIFEST,"input_sha256":BASE_INPUT,
            "scope":"DEV provisional replay; unchanged Hybrid top5 and accepted answers; explicit two-page integer count arithmetic only",
            "baseline":summary(before),"candidate":summary(after),
            "candidate_by_group":grouped(after),**final_gate,
            "visual_review_pending":True,"independent_review":False,"database_modified":False,"provider_calls":0,
            "baseline_items":before,"candidate_items":after}
    out=DATA/"results"/("calculation-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in result.items() if k not in ("baseline_items","candidate_items")}|{"saved":str(out)},ensure_ascii=False,indent=2))
    return 0 if result["gate"]=="PASS" else 1

if __name__=="__main__":
    raise SystemExit(main())
