"""Audit generated DEV v1 files and freeze a corrected question-only revision.

No overwrite of PDFs, original labels or input. This is a source/structural
review, NOT independent human review of every raster glyph.
"""
import hashlib
import json
import re
from pathlib import Path
from collections import Counter
import pymupdf

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"/"expanded-dev-v1"
SPEC=ROOT/"evaluation"/"expanded"/"dev-v1.json"
CORRECTIONS=ROOT/"evaluation"/"expanded"/"dev-v1-review.json"


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def compact(s):
    return re.sub(r"\s+","",s).casefold()


def question_language(text):
    ko=bool(re.search(r"[가-힣]",text))
    en=bool(re.search(r"[A-Za-z]",text))
    return "mixed" if ko and en else "ko" if ko else "en"


def revise(q, changes):
    revised=dict(q)
    if q["question_id"] in changes:
        revised["question"]=changes[q["question_id"]]["question"]
    revised["language"]=question_language(revised["question"])
    return revised


def verify_inputs():
    generation=read(DATA/"generation.json")
    for field,path in (("spec_sha256",SPEC),("manifest_sha256",DATA/"manifest.json"),
                       ("evaluation_sha256",DATA/"evaluation.json"),("input_sha256",DATA/"questions.json")):
        if sha(path)!=generation[field]:
            raise RuntimeError("Generated artifact hash mismatch: "+field)
    spec=read(SPEC)
    manifest=read(DATA/"manifest.json")
    by_id={r["document_id"]:r for r in manifest}
    specs={r["document_id"]:r for r in spec["documents"]}
    if len(manifest)!=31 or set(by_id)!=set(specs):
        raise RuntimeError("Unexpected corpus")
    evaluation=read(DATA/"evaluation.json")["questions"]
    if len(evaluation)!=120 or len({q["question_id"] for q in evaluation})!=120:
        raise RuntimeError("Unexpected questions")
    expected_inputs=[{k:q[k] for k in ("question_id","category","question","language")} for q in evaluation]
    if read(DATA/"questions.json")!=expected_inputs:
        raise RuntimeError("Input/label mismatch")
    for q,s in zip(evaluation,spec["questions"]):
        if any(q[k]!=v for k,v in s.items() if k!="expected_evidence"):
            raise RuntimeError("Question metadata mismatch")
        if [{k:e[k] for k in ("document_id","element_id")} for e in q["expected_evidence"]]!=s["expected_evidence"]:
            raise RuntimeError("Evidence mapping mismatch")
    paths={}
    for doc_id,row in by_id.items():
        path=DATA/row["file"]
        if path.resolve().parent!=(DATA/"pdfs").resolve() or sha(path)!=row["sha256"]:
            raise RuntimeError("PDF hash/path mismatch: "+doc_id)
        with pymupdf.open(path) as pdf:
            if pdf.metadata.get("subject")!="SAFETY_AGENT_SYNTHETIC_FIXTURE" or pdf.metadata.get("creator")!="expanded-dev-v1" or len(pdf)!=row["pages"]:
                raise RuntimeError("PDF identity mismatch")
        paths[doc_id]=path
    return generation,spec,by_id,paths,evaluation


def expected_fragment(d,element):
    if "lines" in d:
        return next(l["text"] for l in d["lines"] if l["id"]==element)
    if d["pdf_type"]=="table":
        m=re.fullmatch(r"r([0-9]+)c([0-9]+)",element)
        return d["rows"][int(m[1])-1]["cells"][int(m[2])]
    return None


def repair_line_box(page, box, fragment):
    """Recover a uniquely matching actual PDF line with the same vertical anchor.

    Only expand the right boundary of a line region; never search other pages,
    replace text, or expand table-cell evidence.
    """
    target=compact(fragment)
    candidates=[]
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines",[]):
            if compact("".join(s["text"] for s in line["spans"]))!=target:
                continue
            rect=pymupdf.Rect(line["bbox"])
            if abs(rect.x0-box.x0)>1 or rect.y0<box.y0 or rect.y1>box.y1 or rect.x1<=box.x1:
                continue
            candidates.append(rect)
    if len(candidates)!=1:
        return None
    rect=candidates[0]
    expanded=pymupdf.Rect(box.x0,box.y0,min(page.rect.x1,rect.x1+1),box.y1)
    if not page.rect.contains(expanded) or compact(page.get_text(clip=expanded))!=target:
        return None
    return expanded


def audit_regions(specs,paths,evaluation):
    audited={}
    for q in evaluation:
        for e in q["expected_evidence"]:
            key=(e["document_id"],e["element_id"])
            if key in audited:
                prior=audited[key]
                if e["page"]!=prior["page"] or e["bbox"]!=prior["original_bbox"]:
                    raise RuntimeError("Inconsistent evidence location: "+str(key))
                e["bbox"]=list(prior["bbox"])
                continue
            doc_id,element=key
            d=specs[doc_id]
            with pymupdf.open(paths[doc_id]) as pdf:
                page=pdf[e["page"]-1]
                box=pymupdf.Rect(e["bbox"])
                if box.is_empty or not page.rect.contains(box):
                    raise RuntimeError("Invalid evidence region: "+str(key))
                original_box=list(e["bbox"])
                raster=d["pdf_type"] in ("image","scanned") or (d["pdf_type"]=="chart" and d.get("raster"))
                if raster:
                    if not any(pymupdf.Rect(i["bbox"]).contains(box) for i in page.get_image_info()):
                        raise RuntimeError("Raster evidence outside image: "+str(key))
                    status="RASTER_VISUAL_REVIEW_PENDING"
                elif d["pdf_type"]=="chart":
                    if not any(all(abs(a-b)<=.1 for a,b in zip(dr["rect"],box)) for dr in page.get_drawings()):
                        raise RuntimeError("Vector bar geometry missing: "+str(key))
                    status="VECTOR_GEOMETRY_PRESENT"
                else:
                    fragment=expected_fragment(d,element)
                    status="TEXT_MATCH"
                    if fragment is None or compact(fragment) not in compact(page.get_text(clip=box)):
                        expanded=repair_line_box(page,box,fragment) if fragment and "lines" in d else None
                        if expanded is None:
                            raise RuntimeError("Text evidence mismatch: "+str(key)+"; expected="+repr(fragment)+"; clipped="+repr(page.get_text(clip=box)))
                        box=expanded
                        status="TEXT_BBOX_REPAIRED"
                    e["bbox"]=[round(v,3) for v in box]
                audited[key]={"document_id":doc_id,"element_id":element,"page":e["page"],"bbox":e["bbox"],"original_bbox":original_box,"status":status}
    return list(audited.values())


def main():
    generation,spec,by_id,paths,evaluation=verify_inputs()
    changes=read(CORRECTIONS)["changes"]
    if not set(changes)<= {q["question_id"] for q in evaluation}:
        raise RuntimeError("Unknown correction")
    reviewed=[revise(q,changes) for q in evaluation]
    if len({(q["category"],q["question"]) for q in reviewed})!=120:
        raise RuntimeError("Duplicate scoped questions")
    regions=audit_regions({d["document_id"]:d for d in spec["documents"]},paths,reviewed)
    payload={"dataset_id":"expanded-dev-v1-reviewed","split":"dev","questions":reviewed}
    inputs=[{k:q[k] for k in ("question_id","category","question","language")} for q in reviewed]
    out=DATA/"review-v1"
    if out.exists():
        raise RuntimeError("Review revision exists; no overwrite")
    out.mkdir()
    def save(name,obj):
        path=out/name
        path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        return sha(path)
    summary={"status":"STRUCTURAL_REVIEW_PASS_VISUAL_REVIEW_PENDING","documents":len(by_id),
             "questions":len(reviewed),"corrected_questions":list(changes),
             "question_languages":dict(Counter(q["language"] for q in reviewed)),
             "regions":dict(Counter(r["status"] for r in regions)),
             "manifest_sha256":generation["manifest_sha256"],"source_evaluation_sha256":generation["evaluation_sha256"],
             "correction_sha256":sha(CORRECTIONS),"independent_review":False}
    summary["evaluation_sha256"]=save("evaluation.json",payload)
    summary["input_sha256"]=save("questions.json",inputs)
    save("regions.json",regions)
    save("review.json",summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
