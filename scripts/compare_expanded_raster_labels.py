"""Compare a bounded raster layout fallback against accepted Strict DEV results."""
import json
import os
import subprocess
import sys
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.compare_expanded_hash import BASE_MANIFEST,BASE_EVALUATION,BASE_INPUT,transitions
from scripts.compare_expanded_semantic_answers import summary
from scripts.evaluate_expanded_dev import DATA,REVIEW,read,sha,grade

REFERENCE=DATA/"results"/"raster-point-20261203T172107181287Z.json"

def main():
    os.environ.update(LAB_MODE="OFFLINE",LAB_DATA="synthetic",ENABLE_PAID_CALLS="0",
                      LAB_OCR="rapidocr",LAB_OCR_PAD="40",LAB_OCR_UNCLIP="1.8",LAB_OCR_MIN_CONFIDENCE="0.80",LAB_OCR_ANSWER_POLICY="verify")
    from raster_label_fallback import RasterLabelFallback
    for path,digest in ((DATA/"manifest.json",BASE_MANIFEST),(REVIEW/"evaluation.json",BASE_EVALUATION),
                        (REVIEW/"questions.json",BASE_INPUT)):
        if sha(path)!=digest:
            raise RuntimeError("Frozen artifact mismatch")
    ref=read(REFERENCE)
    if (ref["commit"]!="cabf90bbb52db61c0b953f67a682e00039f52bf0" or
        ref["reference_sha256"]!="354e9b4f46f969f764a1eee66f7d03b9de4b4f87f40ac7421078ccfffc9cb0bb" or
        ref["evaluation_sha256"]!=BASE_EVALUATION or ref["manifest_sha256"]!=BASE_MANIFEST or ref["input_sha256"]!=BASE_INPUT or
        ref["gate"]!="PASS"):
        raise RuntimeError("Wrong raster point baseline")
    inputs=read(REVIEW/"questions.json")
    if len(inputs)!=120 or len({q["question_id"] for q in inputs})!=120 or any(set(q)!={"question_id","category","question","language"} for q in inputs):
        raise RuntimeError("Input schema mismatch")
    old={r["question_id"]:r["prediction"] for r in ref["candidate_items"]}
    if set(old)!={q["question_id"] for q in inputs}:
        raise RuntimeError("Question identity mismatch")
    runtime=RasterLabelFallback(read(DATA/"manifest.json"),DATA,ref["observations"])
    preds={}
    for q in inputs:
        p=old[q["question_id"]]
        for hit in p["hits"]:
            doc=runtime.docs[hit["document_id"]]
            if hit["category"]!=q["category"] or hit["category"]!=doc[2] or hit["sha256"]!=doc[1]:
                raise RuntimeError("Invalid replay evidence")
        preds[q["question_id"]]=runtime.apply(q["question"],p)
    labels=read(REVIEW/"evaluation.json")["questions"]
    if [{k:q[k] for k in ("question_id","category","question","language")} for q in labels]!=inputs:
        raise RuntimeError("Input/label mismatch")
    before=[grade(q,old[q["question_id"]]) for q in labels]
    after=[grade(q,preds[q["question_id"]]) for q in labels]
    if summary(before)!=ref["candidate"]:
        raise RuntimeError("Baseline metrics mismatch")
    result={"experiment":"expanded-raster-label-retry-v3","commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "scope":"DEV provisional replay; accepted raster-point answers; bounded recognition-only missing labels; same source presentations; page evidence",
            "reference":REFERENCE.name,"reference_sha256":sha(REFERENCE),"evaluation_sha256":BASE_EVALUATION,
            "manifest_sha256":BASE_MANIFEST,"input_sha256":BASE_INPUT,
            "baseline":summary(before),"candidate":summary(after),
            "chart":summary([r for r in after if r["group"]=="chart"]),**transitions(before,after),
            "observations":list(runtime.observations.values()),"baseline_items":before,"candidate_items":after,
            "visual_review_pending":True,"independent_review":False,"database_modified":False,"provider_calls":0}
    out=DATA/"results"/("raster-label-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    compact=[{"document_id":o["document_id"],"page":o["page"],"status":o["status"],
              "verified_points":[{"label":p["label"],"value":p["value"]} for p in o.get("chart",{}).get("points",[])],
              "label_retries":[{"presentation":t["presentation"],"index":t["index"],"accepted":t["accepted"],"runs":[{"view":s["view"],"status":s["status"],"lines":s.get("lines",[])} for s in t["runs"]]} for t in o.get("label_retries",[])]} for o in result["observations"]]
    print(json.dumps({k:v for k,v in result.items() if k not in ("observations","baseline_items","candidate_items")}
                     |{"observations":compact,"saved":str(out)},ensure_ascii=False,indent=2))
    return 0 if result["gate"]=="PASS" else 1
if __name__=="__main__":
    raise SystemExit(main())
