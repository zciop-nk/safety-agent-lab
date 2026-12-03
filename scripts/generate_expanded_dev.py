"""Generate isolated DEV PDF corpus and evaluation records, without touching the course DB."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "evaluation" / "expanded" / "dev-v1.json"
OUT = ROOT / "data" / "expanded-dev-v1"
COUNTS = {"multilingual":30,"text":10,"table":15,"chart":15,"ocr":20,"complex":15,"abstention":15}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(spec):
    docs = {d["document_id"]:d for d in spec["documents"]}
    qs = spec["questions"]
    if spec["split"]!="dev" or len(docs)!=len(spec["documents"]) or len({q["question_id"] for q in qs})!=120 or Counter(q["group"] for q in qs)!=COUNTS:
        raise ValueError("Invalid DEV dataset")
    for q in qs:
        if q["language"] not in ("ko","en","mixed") or q["answerable"]!=(q["expected_answer"] is not None) or q["answerable"]!=bool(q["expected_evidence"]):
            raise ValueError("Invalid question: "+q["question_id"])
        if any(e["document_id"] not in docs for e in q["expected_evidence"]):
            raise ValueError("Unknown evidence document")
        if q["category"] not in ("fall","equipment","management","accidents"):
            raise ValueError("Unknown category")
    return docs


def put(page,x,y,text,size=14):
    font="korea"
    if x+pymupdf.get_text_length(text,fontname=font,fontsize=size)>page.rect.width-16:
        raise ValueError("Text exceeds page: "+text)
    page.insert_text((x,y),text,fontname=font,fontsize=size)


def write_page(pdf,title):
    page=pdf.new_page(width=595,height=842)
    put(page,40,44,"SYNTHETIC TRAINING DATA",10)
    put(page,40,76,title,16)
    return page


def draw_lines(page,lines,x=45,y=120,gap=36):
    regions={}
    for i,line in enumerate(lines):
        yy=y+i*gap
        put(page,x,yy,line["text"],14)
        regions[line["id"]]=[x,yy-20,550,yy+7]
    return regions


def draw_table(page,d):
    x,y=40,120
    widths=[155,165,165]
    for col,label in enumerate(d["header"]):
        left=x+sum(widths[:col])
        rect=pymupdf.Rect(left,y,left+widths[col],y+35)
        page.draw_rect(rect,color=(.25,.25,.25),fill=(.9,.9,.9))
        put(page,left+8,y+22,label,11)
    result={}
    for i,row in enumerate(d["rows"]):
        yy=y+35*(i+1)
        for col,text in enumerate(row["cells"]):
            left=x+sum(widths[:col])
            rect=pymupdf.Rect(left,yy,left+widths[col],yy+35)
            page.draw_rect(rect,color=(.25,.25,.25))
            put(page,left+8,yy+22,text,12)
            result[row["id"]+"c"+str(col)]=list(rect)
    return result


def draw_chart(page,d):
    x,top,base=90,135,415
    put(page,40,105,d["title"],14)
    page.draw_line((x,top),(x,base),color=(0,0,0),width=1)
    page.draw_line((x,base),(535,base),color=(0,0,0),width=1)
    scale=(base-top)/max(d["ticks"])
    for tick in d["ticks"]:
        put(page,45,base-tick*scale+4,str(tick),12)
    result={}
    for i,(label,value) in enumerate(zip(d["labels"],d["values"])):
        left=130+i*125
        rect=pymupdf.Rect(left,base-value*scale,left+65,base)
        page.draw_rect(rect,color=None,fill=(.2,.55,.4))
        put(page,left,base+24,label,13)
        result["bar"+str(i)]=list(rect)
    return result


def rasterize(pdf,page,d,regions,dpi,rotation=0):
    # Replace scratch vector page with an image-only page in a separate PDF.
    import io
    from PIL import Image
    pix=page.get_pixmap(dpi=dpi)
    img=Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    if rotation:
        img=img.rotate(rotation,expand=True)
    buf=io.BytesIO()
    img.save(buf,format="PNG")
    dest=pdf.new_page(width=595,height=842) if d["pdf_type"]=="scanned" else write_page(pdf,d["title"])
    if d["pdf_type"]=="scanned":
        rect=dest.rect
    else:
        rect=pymupdf.Rect(40,100,555,800)
    # Explicit stretch: coordinate transform uses the same source aspect.
    dest.insert_image(rect,stream=buf.getvalue(),keep_proportion=False)
    w,h=page.rect.width,page.rect.height
    result={}
    for k,(x0,y0,x1,y1) in regions.items():
        if rotation==90:
            x0,y0,x1,y1=y0,w-x1,y1,w-x0
            sw,sh=h,w
        else:
            sw,sh=w,h
        result[k]=[rect.x0+x0/sw*rect.width,rect.y0+y0/sh*rect.height,rect.x0+x1/sw*rect.width,rect.y0+y1/sh*rect.height]
    return dest.number+1,result


def generate_document(d,path):
    with pymupdf.open() as pdf:
        pdf.set_metadata({"subject":"SAFETY_AGENT_SYNTHETIC_FIXTURE","creator":"expanded-dev-v1"})
        locations={}
        kind=d["pdf_type"]
        def add(page_num,regions):
            for key,box in regions.items():
                locations[key]={"page":page_num,"bbox":[round(v,2) for v in box]}
        if kind in ("image","scanned") or (kind=="chart" and d.get("raster")):
            with pymupdf.open() as scratch:
                page=scratch.new_page(width=595,height=500 if kind=="chart" else 842)
                if kind=="chart":
                    regions=draw_chart(page,d)
                elif kind=="image":
                    regions={}
                    for i,line in enumerate(d["lines"]):
                        y=115+i*105
                        rect=pymupdf.Rect(45,y-40,550,y+28)
                        page.draw_rect(rect,color=(.15,.15,.15),fill=(.91,.94,.97))
                        put(page,62,y,line["text"],15)
                        regions[line["id"]]=list(rect)
                else:
                    put(page,40,70,d["title"],16)
                    regions=draw_lines(page,d["lines"])
                n,boxes=rasterize(pdf,page,d,regions,d.get("dpi",220),d.get("rotation",0))
                add(n,boxes)
        elif kind=="table":
            page=write_page(pdf,d["title"])
            add(page.number+1,draw_table(page,d))
        elif kind=="chart":
            page=write_page(pdf,"SYNTHETIC CHART")
            add(page.number+1,draw_chart(page,d))
        elif d.get("separate_pages"):
            for line in d["lines"]:
                page=write_page(pdf,d["title"])
                add(page.number+1,draw_lines(page,[line]))
        else:
            page=write_page(pdf,d["title"])
            add(page.number+1,draw_lines(page,d["lines"]))
        pdf.save(path)
    return locations


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate-only",action="store_true")
    args=parser.parse_args()
    spec=json.loads(SPEC.read_text(encoding="utf-8"))
    docs=validate(spec)
    if args.validate_only:
        print(json.dumps({"status":"SPEC_VALID","documents":len(docs),"questions":len(spec["questions"]),"counts":COUNTS}))
        return
    if OUT.exists():
        raise RuntimeError("Output exists; preserve existing corpus. Use --validate-only to validate spec.")
    # Fail closed on partial creation: leave it for inspection, never auto-delete.
    OUT.mkdir(parents=True)
    (OUT/"pdfs").mkdir()
    manifest=[]; all_locations={}
    for doc_id,d in docs.items():
        if not doc_id.isalnum():
            raise ValueError("Unsafe document ID")
        path=OUT/"pdfs"/(doc_id+".pdf")
        locations=generate_document(d,path)
        all_locations[doc_id]=locations
        with pymupdf.open(path) as pdf:
            pages=len(pdf)
            if any(not 1<=p["page"]<=pages or not pdf[p["page"]-1].rect.contains(pymupdf.Rect(p["bbox"])) for p in locations.values()):
                raise ValueError("Invalid evidence coordinates")
        manifest.append({"document_id":doc_id,"category":d["category"],"pdf_type":d["pdf_type"],"language":d["language"],"file":"pdfs/"+path.name,"sha256":sha(path),"pages":pages})
    questions=[]
    for q in spec["questions"]:
        evidence=[dict(e,**all_locations[e["document_id"]][e["element_id"]]) for e in q["expected_evidence"]]
        questions.append(dict(q,expected_evidence=evidence))
    def save(name,obj):
        path=OUT/name
        path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        return sha(path)
    manifest_sha=save("manifest.json",manifest)
    evaluation_sha=save("evaluation.json",{"dataset_id":spec["dataset_id"],"split":"dev","questions":questions})
    input_sha=save("questions.json",[{k:q[k] for k in ("question_id","category","question","language")} for q in questions])
    summary={"status":"GENERATED_NEEDS_REVIEW","documents":len(docs),"questions":len(questions),"counts":COUNTS,
             "spec_sha256":sha(SPEC),"manifest_sha256":manifest_sha,"evaluation_sha256":evaluation_sha,"input_sha256":input_sha,
             "database_modified":False,"provider_calls":0,"independent_review":False}
    save("generation.json",summary)
    print(json.dumps(summary,indent=2))


if __name__=="__main__":
    main()
