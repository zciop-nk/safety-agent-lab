"""Experimental OCR using pixel row segmentation rather than detector boxes.

No fixture IDs, expected values, question-conditioned OCR, or character guessing.
Two presentations of one source and repeated recognizer runs are correlated.
"""
import io
import re
from collections import defaultdict
from statistics import median
import numpy as np
from PIL import Image, ImageOps, ImageFilter
import pymupdf
import ocr
from raster_layout_fallback import png
from structured_fallback import COUNT_TITLE
from phase12_reasoning import FIELD, simple_value

def normalized(text):
    s=" ".join(text.casefold().split())
    return re.sub(r"(?<=[가-힣])\s+(?=[가-힣])","",s)

def row_boxes(image):
    import cv2
    gray=np.asarray(image.convert("L"))
    h,w=gray.shape
    if not 100<=min(h,w) or h*w>16_000_000:
        return []
    ink=(gray<160).astype("uint8")
    # Remove long horizontal/vertical rules from the segmentation mask only.
    # Recognition crops come from the original image, not a rewritten glyph.
    horizontal=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((1,max(30,int(w*.20))),np.uint8))
    vertical=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((max(30,int(h*.08)),1),np.uint8))
    ink=ink & (1-(horizontal|vertical))
    active=np.flatnonzero(ink.sum(axis=1)>=max(3,round(w*.0015)))
    if not len(active):
        return []
    runs=[];start=previous=int(active[0])
    for y in map(int,active[1:]):
        if y-previous>max(3,round(h*.0025)):
            runs.append((start,previous+1));start=y
        previous=y
    runs.append((start,previous+1))
    boxes=[]
    for top,bottom in runs:
        if not max(5,h*.003)<=bottom-top<=h*.12:
            continue
        ys,xs=np.where(ink[top:bottom])
        if len(xs)<15:
            continue
        left,right=int(xs.min()),int(xs.max())+1
        if right-left<8:
            continue
        boxes.append([left,top,right,bottom])
    return boxes if len(boxes)<=32 else []

def parse_observed(text):
    m=FIELD.fullmatch(text.strip())
    if not m:
        return None
    key,value=m[1].strip(),m[2].strip()
    # Only typography normalization, never replace a digit or missing symbol.
    value=re.sub(r"^([A-Za-z]{1,8})\s*-\s*([0-9]{1,12})$",r"\1-\2",value)
    value=re.sub(r"^([0-9]{1,9})\s+(개|건|명|일)$",r"\1\2",value)
    if not simple_value(value):
        return None
    return key,value

def consensus_reads(runs):
    valid=[]
    for r in runs:
        lines=r.get("lines",[])
        if r.get("status")!="OK" or len(lines)!=1 or lines[0]["confidence"]<.90:
            continue
        raw=lines[0]["text"].strip()
        parsed=parse_observed(raw)
        if parsed:
            key,value=parsed
            valid.append((normalized(key)+":"+normalized(value),key,value,raw,r["view"]))
        elif ":" not in raw and 3<=len(raw)<=100 and re.search(r"[A-Za-z가-힣]",raw):
            valid.append(("title:"+normalized(raw),None,raw,raw,r["view"]))
    if len({v[0] for v in valid})!=1 or len({v[4] for v in valid})<2:
        return None
    _,key,value,raw,_=valid[0]
    return {"key":key,"value":value,"raw":raw,"agreeing_views":[v[4] for v in valid]}

def read_projection(image,recognize=ocr.recognize_crop):
    gray=image.convert("L")
    boxes=row_boxes(gray)
    records=[]
    for box in boxes:
        x0,y0,x1,y1=box
        crop=gray.crop(box)
        if crop.width*crop.height>1_000_000:
            continue
        runs=[]
        # Normalize glyph height, then use three fixed presentations.
        for name,height,stretch,mode in (("native_shape",56,1.0,"gray"),
                ("wide",64,1.3,"contrast"),("sharp",80,1.0,"sharp")):
            scale=height/crop.height
            w=max(8,round(crop.width*scale*stretch))
            if w*height>1_000_000:
                continue
            im=crop.resize((w,height),Image.Resampling.LANCZOS)
            if mode!="gray":
                im=ImageOps.autocontrast(im)
            if mode=="sharp":
                im=im.filter(ImageFilter.UnsharpMask(radius=1,percent=120,threshold=3))
            im=ImageOps.expand(im,border=max(6,height//8),fill=255)
            runs.append(dict(recognize(png(im)),view=name))
        accepted=consensus_reads(runs)
        records.append({"box":box,"relative_box":[x0/gray.width,y0/gray.height,x1/gray.width,y1/gray.height],
                        "runs":runs,"accepted":accepted})
    return records

def match_views(a,b):
    facts=[];titles=[]
    for first in a:
        f=first["accepted"]
        if f is None:
            continue
        def equivalent(second):
            s=second["accepted"]
            return (s is not None and normalized(f["key"] or "")==normalized(s["key"] or "")
                and normalized(f["value"])==normalized(s["value"])
                and max(abs(x-y) for x,y in zip(first["relative_box"],second["relative_box"]))<=.035)
        matches=[second for second in b if equivalent(second)]
        if len(matches)!=1:
            continue
        if f["key"] is None:
            titles.append(f["value"])
        else:
            facts.append({"key":f["key"],"value":f["value"],"line":f["key"]+": "+f["value"],
                          "first":first,"second":matches[0]})
    counts=defaultdict(int)
    for f in facts:
        counts[normalized(f["key"])]+=1
    return [f for f in facts if counts[normalized(f["key"])]==1],list(dict.fromkeys(titles))

class ProjectionOCR:
    def __init__(self,docs):
        self.docs=docs
        self.cache={}

    def observe(self,doc_id,page_no):
        k=doc_id,page_no
        if k in self.cache:
            return self.cache[k]
        result={"document_id":doc_id,"page":page_no,"status":"UNSUPPORTED","views":[],"facts":[],"titles":[]}
        path,digest,category=self.docs[doc_id]
        with pymupdf.open(path) as pdf:
            if not 1<=page_no<=len(pdf):
                raise RuntimeError("Invalid source page")
            page=pdf[page_no-1]
            images=page.get_image_info(xrefs=True)
            if len(images)!=1 or images[0]["xref"]<=0 or COUNT_TITLE.search(page.get_text()):
                self.cache[k]=result
                return result
            info=images[0];rect=pymupdf.Rect(info["bbox"])
            if rect.is_empty or not page.rect.contains(rect) or info["width"]*info["height"]>16_000_000:
                self.cache[k]=result
                return result
            with Image.open(io.BytesIO(pdf.extract_image(info["xref"])["image"])) as source:
                native=source.convert("RGB")
            # Correct the PDF presentation back to the embedded image aspect.
            # The two views are still the same source, not independent evidence.
            with Image.open(io.BytesIO(page.get_pixmap(clip=rect,dpi=240).tobytes("png"))) as source:
                rendered=source.convert("RGB").resize(native.size,Image.Resampling.LANCZOS)
            captions=[]
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines",[]):
                    s="".join(t["text"] for t in line["spans"]).strip()
                    if 0<=rect.y0-line["bbox"][3]<=90 and ":" not in s and 3<=len(s)<=100:
                        captions.append(s)
        choices=[]
        for angle in (0,90,270,180):
            first=read_projection(native.rotate(angle,expand=True,fillcolor="white"))
            # Skip second presentation if the first contains no readable fields.
            if not any(r["accepted"] and r["accepted"]["key"] for r in first):
                result["views"].append({"angle":angle,"first":first,"status":"NO_FIRST_FIELDS"})
                continue
            second=read_projection(rendered.rotate(angle,expand=True,fillcolor="white"))
            facts,titles=match_views(first,second)
            observed={"angle":angle,"first":first,"second":second,"facts":facts,"titles":titles}
            result["views"].append(observed)
            if len(facts)>=2 or (len(facts)==1 and titles):
                choices.append(observed)
                if angle==0:
                    break
        if len(choices)==1:
            c=choices[0]
            result.update(status="OK",facts=c["facts"],titles=list(dict.fromkeys(captions+c["titles"])),
                          rotation=c["angle"],bbox=list(rect),source_size=list(native.size))
        else:
            result["status"]="AMBIGUOUS_ORIENTATION" if choices else "NO_ROW_CONSENSUS"
        self.cache[k]=result
        return result
