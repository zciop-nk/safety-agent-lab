"""Two-presentation OCR row recovery with bounded orientation and row crops."""
import io
import re
from collections import defaultdict
from statistics import median
from PIL import Image,ImageOps
import pymupdf
import ocr
from raster_chart import read_boxes
from raster_layout_fallback import png
from structured_fallback import StructuredFallback
from phase12_reasoning import FIELD,simple_value,apply_fact,BLOCK,ARITH

def norm(s):
    return " ".join(s.casefold().split())

def parse_line(s):
    m=FIELD.fullmatch(s.strip())
    if not m:
        return None
    key,value=m[1].strip(),m[2].strip()
    if not key or not simple_value(value):
        return None
    return key,value

def grouped_rows(rows):
    rows=[r for r in rows if r.get("confidence",0)>=.8 and len(r.get("box",[]))==4]
    rows.sort(key=lambda r:(r["box"][1]+r["box"][3])/2)
    groups=[]
    for r in rows:
        b=r["box"];height=b[3]-b[1]
        if height<=0:
            continue
        matches=[g for g in groups if abs((b[1]+b[3])/2-median((a["box"][1]+a["box"][3])/2 for a in g))<=.45*height]
        if len(matches)==1:
            matches[0].append(r)
        else:
            groups.append([r])
    return [sorted(g,key=lambda r:r["box"][0]) for g in groups]

def read_rows(image,read=read_boxes,recognize=ocr.recognize_crop):
    # Normalize size to keep OCR bounded while improving low-resolution input.
    scale=min(2.0,1800/max(image.size))
    im=image.convert("RGB").resize((max(1,round(image.width*scale)),max(1,round(image.height*scale))),Image.Resampling.LANCZOS)
    rows=read(png(im))
    facts=[];titles=[];audit=[]
    for group in grouped_rows(rows):
        b=[min(r["box"][0] for r in group),min(r["box"][1] for r in group),
           max(r["box"][2] for r in group),max(r["box"][3] for r in group)]
        if b[2]<=b[0] or b[3]<=b[1]:
            continue
        # Crop original row pixels, not an artificial character reconstruction.
        pad=max(4,round((b[3]-b[1])*.12))
        box=(max(0,int(b[0])-pad),max(0,int(b[1])-pad),
             min(im.width,int(b[2])+pad+1),min(im.height,int(b[3])+pad+1))
        if box[2]-box[0]<8 or box[3]-box[1]<8 or (box[2]-box[0])*(box[3]-box[1])>1_000_000:
            continue
        raw=" ".join(r["text"] for r in group).strip()
        rec=recognize(png(ImageOps.expand(im.convert("L").crop(box),border=6,fill=255)))
        direct=[l["text"].strip() for l in rec.get("lines",[]) if l["confidence"]>=.90] if rec.get("status")=="OK" else []
        observed=[s for s in [raw if len(group)==1 and group[0]["confidence"]>=.90 else "",*direct] if s]
        parsed=[parse_line(s) for s in observed]
        valid={norm(k)+":"+norm(v):(k,v,s) for s,p in zip(observed,parsed) if p for k,v in [p]}
        audit.append({"box":list(box),"raw":raw,"recognition":rec,"observed":observed})
        if len(valid)==1:
            k,v,line=next(iter(valid.values()))
            facts.append({"key":k,"value":v,"line":line,"box":list(box),"scale":scale})
        elif not valid:
            candidates={norm(s):s for s in observed if ":" not in s and re.search(r"[가-힣A-Za-z]",s) and len(s)<=100}
            if len(candidates)==1:
                titles.append(next(iter(candidates.values())))
    return {"facts":facts,"titles":titles,"audit":audit,"image_size":list(im.size)}

def consensus(a,b):
    # Reject duplicate or inconsistent fields within either presentation.
    def index(view):
        out=defaultdict(list)
        for f in view["facts"]:
            out[norm(f["key"])].append(f)
        return out
    ia,ib=index(a),index(b)
    out=[]
    for k,fs in ia.items():
        other=ib.get(k,[])
        if len(fs)!=1 or len(other)!=1 or norm(fs[0]["value"])!=norm(other[0]["value"]):
            continue
        out.append(dict(fs[0],second_observation=other[0]))
    titles=[s for s in a["titles"] if norm(s) in {norm(t) for t in b["titles"]}]
    return out,titles

class OCRRecovery:
    def __init__(self,manifest,folder):
        self.docs=StructuredFallback(manifest,folder).docs
        self.cache={}

    def observe(self,hit):
        k=(hit["document_id"],hit["page"])
        if k in self.cache:
            return self.cache[k]
        path,digest,category=self.docs[k[0]]
        if hit["sha256"]!=digest or hit["category"]!=category:
            raise RuntimeError("Source identity mismatch")
        result={"document_id":k[0],"page":k[1],"status":"UNSUPPORTED","views":[]}
        with pymupdf.open(path) as pdf:
            page=pdf[k[1]-1]
            images=page.get_image_info(xrefs=True)
            if len(images)!=1 or images[0]["xref"]<=0:
                self.cache[k]=result;return result
            info=images[0];rect=pymupdf.Rect(info["bbox"])
            if not page.rect.contains(rect) or rect.is_empty or info["width"]*info["height"]>16_000_000:
                self.cache[k]=result;return result
            embedded=pdf.extract_image(info["xref"])
            with Image.open(io.BytesIO(embedded["image"])) as source:
                native=source.convert("RGB")
            with Image.open(io.BytesIO(page.get_pixmap(clip=rect,dpi=240).tobytes("png"))) as source:
                rendered=source.convert("RGB")
            title_lines=[]
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines",[]):
                    s="".join(t["text"] for t in line["spans"]).strip()
                    if 0<=rect.y0-line["bbox"][3]<=90 and ":" not in s and len(s)<=100:
                        title_lines.append(s)
        # Prefer no rotation when it yields at least two matching structured
        # fields. Only on failure, try the other three orientations.
        options=[]
        for angle in (0,90,270,180):
            a=read_rows(native.rotate(angle,expand=True,fillcolor="white"))
            # No useful field in native presentation -> avoid second OCR pass.
            if len(a["facts"])<2:
                result["views"].append({"rotation":angle,"native":a,"status":"INSUFFICIENT_NATIVE_FIELDS"})
                continue
            b=read_rows(rendered.rotate(angle,expand=True,fillcolor="white"))
            facts,titles=consensus(a,b)
            record={"rotation":angle,"native":a,"rendered":b,"facts":facts,"titles":titles}
            result["views"].append(record)
            if len(facts)>=2:
                options.append(record)
                if angle==0:
                    break
        if len(options)==1:
            accepted=options[0]
            result.update(status="OK",rotation=accepted["rotation"],facts=accepted["facts"],
                          title=" ".join(dict.fromkeys(title_lines+accepted["titles"])),bbox=list(rect))
        elif len(options)>1:
            result["status"]="AMBIGUOUS_ORIENTATION"
        else:
            result["status"]="NO_ROW_CONSENSUS"
        self.cache[k]=result
        return result

    def apply(self,question,p,rotated=False):
        if p["answer"] is not None or BLOCK.search(question) or ARITH.search(question):
            return p
        facts=[];seen=set()
        for rank,h in enumerate(p["hits"],1):
            if h["content_type"] not in ("ocr_text","image"):
                continue
            ident=(h["document_id"],h["page"])
            if ident in seen:
                continue
            seen.add(ident)
            o=self.observe(h)
            if o["status"]!="OK" or bool(o["rotation"])!=rotated:
                continue
            for f in o["facts"]:
                facts.append(dict(f,title=o["title"],hit=h,rank=rank,
                    verification={"two_presentations":True,"independent":False,"rotation":o["rotation"],
                                  "image_bbox":o["bbox"],"first_row_box":f["box"],"second_row_box":f["second_observation"]["box"]}))
        return apply_fact(question,p,facts,"ocr_rotated_row_consensus" if rotated else "ocr_row_consensus")
