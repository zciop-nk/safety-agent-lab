"""One-run remediation after Phase12: OCR projection, source fields, arithmetic.

Fixed baseline and automatic whole-DEV candidate gates. Prior predictions are
replayed, not a fresh end-to-end evaluation. No DB or external provider calls.
"""
import copy
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.compare_expanded_hash import BASE_MANIFEST,BASE_EVALUATION,BASE_INPUT
from scripts.compare_expanded_semantic_answers import summary
from scripts.evaluate_expanded_dev import DATA,REVIEW,read,sha,grade
from scripts.run_phase12 import decide,RANKING_SHA

REFERENCE=DATA/"results"/"phase12-recovery-20261203T174303291729Z.json"

def main():
    os.environ.update(LAB_MODE="OFFLINE",LAB_DATA="synthetic",ENABLE_PAID_CALLS="0",
                      LAB_OCR="rapidocr",LAB_OCR_PAD="40",LAB_OCR_UNCLIP="1.8",LAB_OCR_MIN_CONFIDENCE="0.80",LAB_OCR_ANSWER_POLICY="verify")
    from phase12_recovery import Recovery
    from phase12_question_normalization import formatting,typo_variant
    for path,digest in ((DATA/"manifest.json",BASE_MANIFEST),(REVIEW/"evaluation.json",BASE_EVALUATION),
                        (REVIEW/"questions.json",BASE_INPUT)):
        if sha(path)!=digest:
            raise RuntimeError("Frozen artifact mismatch")
    ref=read(REFERENCE)
    if (ref["commit"]!="01688af1081b8c8dc1a6cb768d4b909319d43813" or ref["reference_sha256"]!="caef86029f06e03cf3d42561f0dcde09e76414ea977e586fb17106fe2f9cb241"
        or ref["evaluation_sha256"]!=BASE_EVALUATION or ref["manifest_sha256"]!=BASE_MANIFEST or ref["input_sha256"]!=BASE_INPUT
        or not ref["gate"]["accepted"] or [s["stage"] for s in ref["stages"] if s["status"]=="ACCEPTED"]!=["source_field_search","explicit_role_calculation"]):
        raise RuntimeError("Wrong integrated baseline")
    inputs=read(REVIEW/"questions.json")
    if len(inputs)!=120 or len({q["question_id"] for q in inputs})!=120 or any(set(q)!={"question_id","category","question","language"} for q in inputs):
        raise RuntimeError("Input schema mismatch")
    current={r["question_id"]:r["prediction"] for r in ref["final_items"]}
    if set(current)!={q["question_id"] for q in inputs}:
        raise RuntimeError("Baseline identity mismatch")
    runtime=Recovery(read(DATA/"manifest.json"),DATA)
    for q in inputs:
        for h in current[q["question_id"]]["hits"]:
            runtime.pipe.validate_hit(h,q["category"])
    # Source index is built without any questions or labels.
    print("Building verified source fields and OCR projection index",flush=True)
    runtime.build()
    labels=read(REVIEW/"evaluation.json")["questions"]
    if [{k:q[k] for k in ("question_id","category","question","language")} for q in labels]!=inputs:
        raise RuntimeError("Label/input mismatch")
    def rows(predictions):
        return [grade(q,predictions[q["question_id"]]) for q in labels]
    base=rows(current)
    if summary(base)!=ref["final"] or summary(base)["grounded_accuracy"]!=.8167:
        raise RuntimeError("Baseline metrics mismatch")
    stages=[];details={}
    def run(name,fn,audit):
        nonlocal current
        print("STAGE "+name,flush=True)
        start=time.perf_counter()
        proposed={};issues={}
        try:
            for q in inputs:
                qid=q["question_id"]
                p=current[qid]
                candidate=fn(q,copy.deepcopy(p))
                proposed[qid]=candidate
                issue=audit(q,p,candidate)
                if issue:
                    issues[qid]=issue
            before=rows(current);after=rows(proposed)
            decision=decide(before,after,issues)
            details[name]=after
            stages.append({"stage":name,"status":"ACCEPTED" if decision["accepted"] else "REJECTED",
                           "before":summary(before)["grounded_accuracy"],"candidate":summary(after)["grounded_accuracy"],
                           **decision,"elapsed_seconds":round(time.perf_counter()-start,2)})
            if decision["accepted"]:
                current=proposed
        except (RuntimeError,ValueError,KeyError,TypeError,OSError) as exc:
            stages.append({"stage":name,"status":"ERROR","error":type(exc).__name__,"message":str(exc)[:300]})
        print(name+": "+stages[-1]["status"],flush=True)
    for kind,expand,name in (("verified_ocr_row",False,"scan_ocr_fixed_pages"),
                             ("verified_ocr_row",True,"scan_ocr_search")):
        run(name,lambda q,p:runtime.apply(q,p,kind,expand),
            lambda q,p,c:runtime.audit(q,p,c,kind,expand))
    def normalized_candidate(q,p,transform):
        changed=transform(q["question"])
        if not changed or changed==q["question"] or p["answer"] is not None:
            return p
        transformed=dict(q,question=changed)
        options=[(kind,runtime.apply(transformed,p,kind,True)) for kind in ("verified_text_field","verified_ocr_row")]
        found=[(kind,c) for kind,c in options if c["answer"] is not None]
        if len(found)!=1:
            return p
        kind,c=found[0]
        if runtime.audit(transformed,p,c,kind,True):
            return p
        return dict(c,review=dict(c["review"],normalized_question=changed,original_question=q["question"]))
    def normalized_audit(q,p,c,transform):
        return None if normalized_candidate(q,p,transform)==c else "NORMALIZED_CLAIM_NOT_REPRODUCED"
    run("question_formatting",lambda q,p:normalized_candidate(q,p,formatting),
        lambda q,p,c:normalized_audit(q,p,c,formatting))
    run("bounded_task_term_typo",lambda q,p:normalized_candidate(q,p,typo_variant),
        lambda q,p,c:normalized_audit(q,p,c,typo_variant))
    final=rows(current)
    gate=decide(base,final,{})
    previous_ocr=[{"document_id":o["document_id"],"page":o["page"],"status":o["status"],
                   "facts":[{"key":f["key"],"value":f["value"]} for f in o.get("facts",[])],
                   "rotation":o.get("rotation")} for o in ref["ocr_observations"]]
    observations=[{"document_id":o["document_id"],"page":o["page"],"status":o["status"],
                   "facts":[{"key":f["key"],"value":f["value"]} for f in o.get("facts",[])],
                   "titles":o.get("titles",[]),"rotation":o.get("rotation"),"source_diagnostics":o.get("source_diagnostics",{}),
                   "view_row_counts":[{"angle":v["angle"],"first_rows":len(v.get("first",[])),"second_rows":len(v.get("second",[])),"matched_fields":len(v.get("facts",[]))} for v in o.get("views",[])]} for o in runtime.ocr.cache.values()]
    pending=[{"question_id":r["question_id"],"group":r["group"],"failure":r["failure"]} for r in final if not r["grounded_correct"]]
    result={"experiment":"phase12-final-recovery-dev-v1","commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "scope":"DEV selection; accepted predictions replayed; source index and new OCR recognition; page-level grading",
            "reference":REFERENCE.name,"reference_sha256":sha(REFERENCE),"evaluation_sha256":BASE_EVALUATION,
            "manifest_sha256":BASE_MANIFEST,"input_sha256":BASE_INPUT,"baseline":summary(base),"final":summary(final),"gate":gate,
            "stages":stages,"group_accuracy":{g:summary([r for r in final if r["group"]==g]) for g in sorted({r["group"] for r in final})},
            "previous_ocr":previous_ocr,"new_ocr":observations,"remaining":pending,
            "source_index_count":len(runtime.index),"independent_review":False,"visual_review_pending":True,
            "database_modified":False,"provider_calls":0,
            "ocr_observations":list(runtime.ocr.cache.values()),"candidate_details":details,"final_items":final}
    out=DATA/"results"/("phase12-final-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with out.open("x",encoding="utf-8") as f:json.dump(result,f,ensure_ascii=False,indent=2)
    brief={k:v for k,v in result.items() if k not in ("ocr_observations","candidate_details","final_items","group_accuracy")}
    brief["group_accuracy"]={g:{"n":s["n"],"answered":s["answered"],"grounded_accuracy":s["grounded_accuracy"]} for g,s in result["group_accuracy"].items()}
    brief["stages"]=[{k:s.get(k) for k in ("stage","status","before","candidate","grounded_improved","grounded_regressed","wrong_answers","claim_failures","error","message")} for s in stages]
    brief["saved"]=str(out)
    summary_path=out.with_name(out.stem+"-summary.json")
    brief["summary_file"]=str(summary_path)
    with summary_path.open("x",encoding="utf-8") as f:json.dump(brief,f,ensure_ascii=False,indent=2)
    print(json.dumps(brief,ensure_ascii=False,indent=2))
    return 0 if gate["accepted"] else 1

if __name__=="__main__":
    raise SystemExit(main())
