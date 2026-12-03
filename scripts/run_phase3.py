"""Phase3 fresh evaluation: original 30, DEV120, new author challenge120.

External independently managed pack optional; no label reads before predictions.
No automatic tuning or reuse of predictions. This is an in-memory batch test.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.evaluate_expanded_dev import read,sha,grade,metrics,DATA,REVIEW
from scripts.compare_expanded_hash import BASE_MANIFEST,BASE_EVALUATION,BASE_INPUT

FIELDS=("question_id","category","question","language")
CATEGORIES={"fall","equipment","management","accidents"}
ORIGINAL_SHA="28c9b0b99916791b84b77273d0b77e14c79efb0d756ef76c2171502513ce7e43"
REFERENCE=DATA/"results"/"phase12-final-20261203T175159159705Z.json"

def check_inputs(inputs,n):
    if len(inputs)!=n or len({q["question_id"] for q in inputs})!=n or any(
        set(q)!=set(FIELDS) or q["category"] not in CATEGORIES or q["language"] not in ("ko","en","mixed")
        or not isinstance(q["question"],str) or not q["question"].strip() for q in inputs):
        raise RuntimeError("Question input schema mismatch")

def pack(folder,review_folder,n,expected=None):
    files={"manifest":folder/"manifest.json","input":review_folder/"questions.json","evaluation":review_folder/"evaluation.json"}
    meta=read(review_folder/"review.json")
    hashes={k+"_sha256":sha(v) for k,v in files.items()}
    if any(meta.get(k)!=v for k,v in hashes.items()) or (expected and hashes!=expected):
        raise RuntimeError("Dataset lock hash mismatch")
    manifest=read(files["manifest"])
    inputs=read(files["input"])
    check_inputs(inputs,n)
    if len({d["document_id"] for d in manifest})!=len(manifest) or not manifest:
        raise RuntimeError("Manifest identity mismatch")
    for d in manifest:
        path=folder/d["file"]
        if path.resolve().parent!=(folder/"pdfs").resolve() or d["category"] not in CATEGORIES or sha(path)!=d["sha256"]:
            raise RuntimeError("Invalid PDF source")
    return manifest,inputs,files["evaluation"],hashes,meta

def overlap(a,b):
    return bool({d["sha256"] for d in a}&{d["sha256"] for d in b} or
                {d["document_id"] for d in a}&{d["document_id"] for d in b})

def labels_for(path,inputs,original=False):
    labels=read(path)["questions"]
    if [{k:q[k] for k in FIELDS} for q in labels]!=inputs:
        raise RuntimeError("Input/label order mismatch")
    if original:
        labels=[dict(q,group=q["pdf_type"],challenge="original_course_fixture") for q in labels]
    if any(q["answerable"]!=bool(q["expected_evidence"]) for q in labels):
        raise RuntimeError("Label evidence mismatch")
    return labels

def run(name,manifest,folder,inputs,labelpath,hashes,embed,original=False):
    from fresh_pipeline import FreshPipeline
    print("DATASET "+name,flush=True)
    started=time.perf_counter()
    old_ms=embed.elapsed_ms;old_calls=embed.calls
    pipeline=FreshPipeline(manifest,folder,embed)
    index_ms=(time.perf_counter()-started)*1000
    predictions=pipeline.run(inputs)
    total_ms=(time.perf_counter()-started)*1000
    # Predictions are complete before reading any reference answers.
    labels=labels_for(labelpath,inputs,original)
    rows=[grade(q,p) for q,p in zip(labels,predictions)]
    by_group={g:metrics([r for r in rows if r["group"]==g]) for g in sorted({r["group"] for r in rows})}
    by_language={g:metrics([r for r in rows if r["language"]==g]) for g in sorted({r["language"] for r in rows})}
    return {"dataset":name,"hashes":hashes,"documents":len(manifest),"chunks":len(pipeline.engine.hits),
            "index_ms":round(index_ms,2),"total_batch_ms":round(total_ms,2),
            "embedding_batch_ms":round(embed.elapsed_ms-old_ms,2),"embedding_worker_calls":embed.calls-old_calls,
            "metrics":metrics(rows),"by_group":by_group,"by_language":by_language,
            "timing_scope":"index and total batch measured; p50/p95 exclude batched embedding and pre-index; shared caches; not API latency",
            "items":rows}

def evaluate_regression(dev,course):
    ref=read(REFERENCE)
    if (ref["commit"]!="a58d00de497b9a14d3c1b4db020296fc190250c6" or not ref["gate"]["accepted"]
        or ref["reference_sha256"]!="83b732359256f7555dfa7fa53d31747746d97edf80ba244039059b67fc4a4451"
        or ref["evaluation_sha256"]!=BASE_EVALUATION or ref["manifest_sha256"]!=BASE_MANIFEST or ref["input_sha256"]!=BASE_INPUT
        or ref["final"]["grounded_accuracy"]!=.8833):
        raise RuntimeError("Wrong replay reference")
    old={r["question_id"]:r for r in ref["final_items"]}
    new={r["question_id"]:r for r in dev["items"]}
    if old.keys()!=new.keys():
        raise RuntimeError("DEV identity mismatch")
    lost=[k for k in old if old[k]["grounded_correct"] and not new[k]["grounded_correct"]]
    wrong=[k for k,v in new.items() if not v["abstained"] and not v["grounded_correct"]]
    course_fail=[r["question_id"] for r in course["items"] if not r["grounded_correct"]]
    return {"status":"PASS" if not lost and not wrong and not course_fail else "FAIL",
            "dev_regressions":lost,"dev_wrong_or_unsupported":wrong,"course_failures":course_fail,
            "dev_replay_reference_sha256":sha(REFERENCE),"dev_replay_grounded_accuracy":.8833,
            "course_reference_accuracy":1.0}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--external-pack",type=Path)
    args=ap.parse_args()
    os.environ.update(LAB_MODE="OFFLINE",LAB_DATA="synthetic",ENABLE_PAID_CALLS="0",
                      LAB_CHUNKING="advanced",LAB_EMBEDDING_MODEL="hash-v1",LAB_CHUNK_SIZE="700",LAB_CHUNK_OVERLAP="100",
                      LAB_OCR_ANSWER_POLICY="verify",LAB_OCR="rapidocr",LAB_OCR_PAD="40",LAB_OCR_UNCLIP="1.8",LAB_OCR_MIN_CONFIDENCE="0.80")
    from fresh_pipeline import LocalE5
    from scripts.generate_phase3_challenge import OUT,generate
    embed=LocalE5(ROOT/".venv-embedding"/"Scripts"/"python.exe",ROOT/"data"/"models"/"multilingual-e5-small")
    if not OUT.exists():
        generate()
    dev=pack(DATA,REVIEW,120,{"manifest_sha256":BASE_MANIFEST,"evaluation_sha256":BASE_EVALUATION,"input_sha256":BASE_INPUT})
    challenge=pack(OUT,OUT,120)
    if overlap(dev[0],challenge[0]):
        raise RuntimeError("Challenge overlaps DEV source identities")
    source=ROOT/"data"/"pdf_types"
    original=ROOT/"evaluation"/"extended-v1.json"
    if sha(original)!=ORIGINAL_SHA:
        raise RuntimeError("Original 30 dataset identity mismatch")
    # Original format stores PDF filenames beside manifest. Adapt via a
    # temporary local copy, not by editing the existing DB or source corpus.
    with tempfile.TemporaryDirectory(prefix="safety-phase3-original-") as tmp:
        folder=Path(tmp)
        (folder/"pdfs").mkdir()
        manifest=[]
        for d in read(source/"manifest.json"):
            p=source/d["file"]
            if p.resolve().parent!=source.resolve() or sha(p)!=d["sha256"]:
                raise RuntimeError("Original PDF identity mismatch")
            target=folder/"pdfs"/p.name
            shutil.copyfile(p,target)
            manifest.append(dict(d,file="pdfs/"+p.name))
        if len(manifest)!=8 or overlap(manifest,dev[0]) or overlap(manifest,challenge[0]):
            raise RuntimeError("Original corpus overlap or count mismatch")
        # Legacy dataset combines inputs/labels in one file; only the projected
        # four input fields cross the runtime boundary.
        inputs=[{k:q[k] for k in FIELDS} for q in read(original)["questions"]]
        check_inputs(inputs,30)
        course=run("original30_fresh_in_memory",manifest,folder,inputs,original,
                   {"evaluation_sha256":ORIGINAL_SHA,"manifest_sha256":sha(source/"manifest.json")},embed,True)
    result_dev=run("dev120_fresh",dev[0],DATA,dev[1],dev[2],dev[3],embed)
    regression=evaluate_regression(result_dev,course)
    result_challenge=run("author_challenge120",challenge[0],OUT,challenge[1],challenge[2],challenge[3],embed)
    external={"status":"NOT_SUPPLIED","independent_review_verified":False}
    if args.external_pack:
        if regression["status"]!="PASS":
            external={"status":"NOT_RUN_FRESH_REGRESSION","independent_review_verified":False}
        else:
            ext=args.external_pack.resolve()
            if ext in (DATA.resolve(),OUT.resolve(),source.resolve()):
                raise RuntimeError("External pack must be separate")
            p=pack(ext,ext,120)
            if any(overlap(p[0],m) for m in (manifest,dev[0],challenge[0])):
                raise RuntimeError("External pack shares source IDs or hashes")
            external=run("external_holdout120",p[0],ext,p[1],p[2],p[3],embed)
            external.update(status="MEASURED_EXTERNAL_PACK",independent_review_verified=False,
                            review_status=p[4].get("status"),
                            review_limit="External reviewer and semantic template independence require human confirmation")
    result={"experiment":"phase3-fresh-v1","commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "regression":regression,"model":embed.info,"course":course,"dev":result_dev,
            "author_challenge":result_challenge,"external":external,
            "visual_review_pending":True,"independent_review":False,"provider_calls":0,"database_modified":False,
            "scope":"fresh in-memory batch; source pages only; no answer replay; no candidate tuning"}
    out=ROOT/"data"/"phase3-results"
    out.mkdir(exist_ok=True)
    path=out/("phase3-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with path.open("x",encoding="utf-8") as f:json.dump(result,f,ensure_ascii=False,indent=2)
    def brief(v):
        return {k:x for k,x in v.items() if k not in ("items","by_group","by_language")} | {
            "group_accuracy":{g:{"n":m["n"],"grounded_accuracy":m["grounded_accuracy"],"wrong_answers":m["wrong_answers"]} for g,m in v.get("by_group",{}).items()},
            "failures":[{"id":r["question_id"],"reason":r["failure"]} for r in v.get("items",[]) if not r["grounded_correct"]]}
    summary={k:v for k,v in result.items() if k not in ("course","dev","author_challenge","external","model")}
    summary.update(course=brief(course),dev=brief(result_dev),author_challenge=brief(result_challenge),external=brief(external),saved=str(path))
    report=path.with_name(path.stem+"-summary.json")
    summary["summary_file"]=str(report)
    with report.open("x",encoding="utf-8") as f:json.dump(summary,f,ensure_ascii=False,indent=2)
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    return 0 if regression["status"]=="PASS" else 1

if __name__=="__main__":
    raise SystemExit(main())
