"""Single-command Phase 1+2 DEV experiment. No production model changes."""
import argparse
import copy
import json
import os
import subprocess
import sys
import time
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.compare_expanded_hash import BASE_MANIFEST,BASE_EVALUATION,BASE_INPUT,transitions
from scripts.compare_expanded_semantic_answers import summary
from scripts.evaluate_expanded_dev import DATA,REVIEW,read,sha,grade
from expanded_hybrid import identity
from phase12_pipeline import Pipeline,pool,diversify,rank_cross,propose_retrieval

REFERENCE=DATA/"results"/"raster-label-20261203T172528373003Z.json"
RANKING=DATA/"results"/"semantic-20261203T164611020552Z.json"
RANKING_SHA="fdd65be9085896cd9cb55cfef2dba22e3773508476b79963b96860668b919a5f"

def decide(before,after,issues):
    g=transitions(before,after)
    # A correct string with unsupported evidence is also a rejection.
    bad=[r["question_id"] for r in after if not r["abstained"] and not r["grounded_correct"]]
    accepted=g["gate"]=="PASS" and not issues and not bad
    return dict(g,accepted=accepted,claim_failures=issues,ungrounded_answers=bad)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cross-python",type=Path)
    ap.add_argument("--cross-model",type=Path)
    ap.add_argument("--cross-download-failed",action="store_true")
    args=ap.parse_args()
    if bool(args.cross_python)!=bool(args.cross_model):
        raise RuntimeError("Supply both optional cross-encoder paths")
    os.environ.update(LAB_MODE="OFFLINE",LAB_DATA="synthetic",ENABLE_PAID_CALLS="0",
                      LAB_OCR="rapidocr",LAB_OCR_PAD="40",LAB_OCR_UNCLIP="1.8",
                      LAB_OCR_MIN_CONFIDENCE="0.80",LAB_OCR_ANSWER_POLICY="verify")
    for path,digest in ((DATA/"manifest.json",BASE_MANIFEST),(REVIEW/"evaluation.json",BASE_EVALUATION),
                        (REVIEW/"questions.json",BASE_INPUT),(RANKING,RANKING_SHA)):
        if sha(path)!=digest:
            raise RuntimeError("Frozen artifact mismatch: "+str(path))
    ref=read(REFERENCE)
    if (ref["commit"]!="ff2a6a3b0c424cdf9c387df28d0ead11a6c90904" or
        ref["reference_sha256"]!="eb83f17afe4b5ca63a7dd9c8972860d649d66d20cda73e34ce5192ab73b6a826" or
        ref["gate"]!="PASS" or ref["evaluation_sha256"]!=BASE_EVALUATION or
        ref["manifest_sha256"]!=BASE_MANIFEST or ref["input_sha256"]!=BASE_INPUT):
        raise RuntimeError("Wrong raster-label baseline")
    inputs=read(REVIEW/"questions.json")
    if len(inputs)!=120 or len({q["question_id"] for q in inputs})!=120 or any(set(q)!={"question_id","category","question","language"} for q in inputs):
        raise RuntimeError("Input schema mismatch")
    old={r["question_id"]:r["prediction"] for r in ref["candidate_items"]}
    if set(old)!={q["question_id"] for q in inputs}:
        raise RuntimeError("Question identity mismatch")
    ranking=read(RANKING)["rankings"]
    for name in ("e5","hybrid","hybrid_e5"):
        if len(ranking[name])!=len(inputs):
            raise RuntimeError("Ranking count mismatch")
    pipe=Pipeline(read(DATA/"manifest.json"),DATA)
    pools={}
    for i,q in enumerate(inputs):
        qid=q["question_id"]
        hits=old[qid]["hits"]
        if [identity(h) for h in hits]!=[identity(h) for h in ranking["e5"][i]]:
            raise RuntimeError("Baseline E5 order mismatch")
        pools[qid]=pool([ranking[name][i] for name in ("e5","hybrid_e5","hybrid")],q["category"])
        for h in pools[qid]+hits:
            pipe.validate_hit(h,q["category"])
    # The evaluator owns labels and gates; runtime functions only receive
    # query, hits and original predictions. DEV selection is not blind testing.
    labels=read(REVIEW/"evaluation.json")["questions"]
    if [{k:q[k] for k in ("question_id","category","question","language")} for q in labels]!=inputs:
        raise RuntimeError("Label/input mismatch")
    def rows(predictions):
        return [grade(q,predictions[q["question_id"]]) for q in labels]
    current=old
    base=rows(current)
    if summary(base)!=ref["candidate"] or summary(base)["grounded_accuracy"]!=.6083:
        raise RuntimeError("Baseline metrics mismatch")
    stages=[];details={}
    def run_stage(name,fn):
        nonlocal current
        start=time.perf_counter()
        print("STAGE "+name,flush=True)
        proposed={};issues={}
        for q in inputs:
            qid=q["question_id"]
            previous=copy.deepcopy(current[qid])
            candidate=fn(q,previous)
            proposed[qid]=candidate
            issue=pipe.audit(q,current[qid],candidate)
            if issue:
                issues[qid]=issue
        before=rows(current);after=rows(proposed)
        decision=decide(before,after,issues)
        details[name]=after
        stages.append({"stage":name,"status":"ACCEPTED" if decision["accepted"] else "REJECTED",
                       "before":summary(before)["grounded_accuracy"],"candidate":summary(after)["grounded_accuracy"],
                       "elapsed_seconds":round(time.perf_counter()-start,2),**decision})
        if decision["accepted"]:
            current=proposed
        print(name+": "+stages[-1]["status"],flush=True)
    def run(name,fn):
        try:
            run_stage(name,fn)
        except (OSError,RuntimeError,ValueError,KeyError,TypeError) as exc:
            stages.append({"stage":name,"status":"ERROR","before":summary(rows(current))["grounded_accuracy"],
                           "candidate":None,"grounded_improved":[],"grounded_regressed":[],"wrong_answers":[],
                           "claim_failures":{},"error":type(exc).__name__,"message":str(exc)[:300]})
            print(name+": ERROR (previous accepted state retained)",flush=True)
    run("ocr_row_and_low_resolution",lambda q,p:pipe.ocr.apply(q["question"],p,False))
    run("ocr_rotation",lambda q,p:pipe.ocr.apply(q["question"],p,True))
    run("bilingual_fields",lambda q,p:pipe.text(q["question"],p))
    run("compound_calculation",lambda q,p:pipe.calc(q["question"],p))
    run("page_diversity",lambda q,p:propose_retrieval(q,p,diversify(p["hits"],pools[q["question_id"]]),pipe))
    cross_info={"status":"SKIPPED_DOWNLOAD_FAILED" if args.cross_download_failed else "SKIPPED_NOT_REQUESTED"}
    if args.cross_model:
        try:
            pairs=[];spans={}
            for q in inputs:
                qid=q["question_id"]
                if current[qid]["answer"] is not None:
                    continue
                hits=pools[qid]
                spans[qid]=(len(pairs),len(pairs)+len(hits))
                pairs.extend((q["question"],h["content"]) for h in hits)
            if pairs:
                proc=subprocess.run([str(args.cross_python.resolve()),str(ROOT/"scripts"/"local_cross_encoder_worker.py")],
                    input=json.dumps({"model_path":str(args.cross_model.resolve()),"pairs":pairs},ensure_ascii=True),
                    encoding="utf-8",capture_output=True,check=True)
                response=json.loads(proc.stdout)
                if len(response["scores"])!=len(pairs):
                    raise RuntimeError("Cross-encoder score count mismatch")
                ranked={qid:rank_cross(pools[qid],response["scores"][a:b]) for qid,(a,b) in spans.items()}
                cross_info={k:v for k,v in response.items() if k!="scores"}|{"status":"EXECUTED","pairs":len(pairs)}
                run("cross_encoder",lambda q,p:propose_retrieval(q,p,ranked.get(q["question_id"],p["hits"]),pipe))
            else:
                cross_info={"status":"SKIPPED_NO_PENDING_PAIRS"}
        except (OSError,subprocess.SubprocessError,RuntimeError,ValueError,KeyError) as exc:
            cross_info={"status":"ERROR","error":type(exc).__name__,"message":str(exc)[:300]}
    final=rows(current)
    gate=decide(base,final,{})
    # A failed optional stage does not erase accepted earlier candidates.
    result={"experiment":"phase12-integrated-dev-v1","commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "reference":REFERENCE.name,"reference_sha256":sha(REFERENCE),"ranking_sha256":RANKING_SHA,
            "evaluation_sha256":BASE_EVALUATION,"manifest_sha256":BASE_MANIFEST,"input_sha256":BASE_INPUT,
            "scope":"DEV candidate selection; prior accepted answers replayed; bounded OCR and rules; retrieval pool from saved rankings",
            "baseline":summary(base),"final":summary(final),"gate":gate,"stages":stages,"cross_encoder":cross_info,
            "by_group":{g:summary([r for r in final if r["group"]==g]) for g in sorted({r["group"] for r in final})},
            "by_language":{g:summary([r for r in final if r["language"]==g]) for g in sorted({r["language"] for r in final})},
            "independent_review":False,"visual_review_pending":True,"database_modified":False,"provider_calls":0,
            "ocr_observations":list(pipe.ocr.cache.values()),"candidate_details":details,"final_items":final}
    out=DATA/"results"/("phase12-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json")
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    concise={"commit":result["commit"],"gate":gate,"baseline":result["baseline"],"final":result["final"],
             "stages":[{"stage":s["stage"],"status":s["status"],"before":s["before"],"candidate":s["candidate"],
                        "gain":s["grounded_improved"],"loss":s["grounded_regressed"],"wrong":s["wrong_answers"],
                        "claim_failures":s["claim_failures"],"error":s.get("error"),"message":s.get("message")} for s in stages],
             "group_accuracy":{g:{"answered":v["answered"],"n":v["n"],"grounded_accuracy":v["grounded_accuracy"]} for g,v in result["by_group"].items()},
             "cross_encoder":cross_info,"saved":str(out)}
    brief=out.with_name(out.stem+"-summary.json")
    with brief.open("x",encoding="utf-8") as f:
        json.dump(concise,f,ensure_ascii=False,indent=2)
    print(json.dumps(concise|{"summary_file":str(brief)},ensure_ascii=False,indent=2))
    return 0 if gate["accepted"] else 1
if __name__=="__main__":
    raise SystemExit(main())
