"""DEV raster chart recovery from a retrieved PDF page, not fixture labels.

Bounded single-series positive-integer count chart only. Native embedded pixels
and a page rendering are two presentations of the same source, not independent
evidence. OCR and geometry must agree; unsupported charts abstain.
"""
import io
import re
from statistics import median
import numpy as np
from PIL import Image
import pymupdf
import raster_chart as rc
from structured_fallback import StructuredFallback,COUNT_TITLE,count_point,key

def png(im):
    out=io.BytesIO()
    im.save(out,"PNG")
    return out.getvalue()

def axis_x(im,bars):
    rgb=np.asarray(im.convert("RGB"))
    dark=rgb.max(axis=2)<105
    height,width=dark.shape
    base=round(median(b[3] for b in bars))
    top=min(b[1] for b in bars)
    first=bars[0][0]
    if base-top<20 or first<15:
        return None
    # A vertical dark axis spanning at least the tallest bar and connected
    # to the horizontal baseline, to its left.
    columns=[]
    for x in range(max(0,first-round(width*.35)),first-3):
        if dark[top:base,x].mean()>=.88 and dark[max(0,base-5):min(height,base+5),x].any():
            columns.append(x)
    if not columns or max(columns)-min(columns)>max(8,width*.012):
        return None
    return round(median(columns))

def crop_rows(im,rect,read):
    x0,y0,x1,y1=map(int,rect)
    if x1-x0<8 or y1-y0<8:
        return []
    rows=[]
    for row in read(png(im.crop((x0,y0,x1,y1)))):
        b=row["box"]
        if len(b)!=4 or b[0]<-8 or b[1]<-8 or b[2]>x1-x0+8 or b[3]>y1-y0+8:
            continue
        rows.append(dict(row,box=[b[0]+x0,b[1]+y0,b[2]+x0,b[3]+y0]))
    return rows

def analyze_layout(data,read=rc.read_boxes):
    with Image.open(io.BytesIO(data)) as source:
        im=source.convert("RGB")
    w,h=im.size
    if w*h>16_000_000:
        return {"status":"UNSUPPORTED_SIZE"}
    bars=rc.detect_bars(im)
    result={"bars":bars,"image_size":[w,h]}
    if not bars:
        return dict(result,status="BARS_NOT_FOUND")
    x=axis_x(im,bars)
    if x is None:
        return dict(result,status="VERTICAL_AXIS_NOT_FOUND")
    base=round(median(b[3] for b in bars))
    top=min(b[1] for b in bars)
    result["vertical_axis_x"]=x
    # Read each semantic region separately. OCR positions are translated back
    # to full-image coordinates before the existing geometry checker runs.
    full=read(data)
    title=crop_rows(im,(0,0,w,max(8,top-3)),read)
    title=[r for r in title if COUNT_TITLE.search(rc.compact(r["text"]))]
    ticks=crop_rows(im,(0,0,max(8,x-3),min(h,base+round(h*.04))),read)
    labels=[]
    for i,b in enumerate(bars):
        left=max(0,(bars[i-1][2]+b[0])//2 if i else x+3)
        right=min(w,(b[2]+bars[i+1][0])//2 if i+1<len(bars) else b[2]+round(w*.05))
        labels.extend(crop_rows(im,(left,min(h,base+max(2,round(h*.003))),right,min(h,base+round(h*.13))),read))
    result.update(full_ocr=full,title_ocr=title,tick_ocr=ticks,label_ocr=labels)
    candidates=[]
    for name,rows in (("full",full),("regions",title+ticks+labels)):
        # Count ticks only to the left of the actual vertical axis.
        filtered=[row for row in rows if not (re.fullmatch(r"[0-9]{1,4}",rc.compact(row["text"]))
                    and row["box"][2]>x+3)]
        parsed=rc.parse_geometry(bars,filtered,w,h)
        if parsed:
            candidates.append((name,parsed))
    if not candidates:
        return dict(result,status="NO_GEOMETRY_CONSENSUS")
    signatures={(rc.compact(p["title"]).casefold(),tuple((v["label"].casefold(),v["value"]) for v in p["points"])) for _,p in candidates}
    if len(signatures)!=1:
        return dict(result,status="REGION_FULL_CONFLICT")
    return dict(result,status="OK",parsed=candidates[0][1],accepted_views=[name for name,_ in candidates])

def signature(view):
    if view.get("status")!="OK":
        return None
    p=view["parsed"]
    return rc.compact(p["title"]).casefold(),tuple((v["label"].casefold(),v["value"]) for v in p["points"])

def consistent(views):
    return len(views)==2 and bool(signature(views[0])) and signature(views[0])==signature(views[1])

class RasterLayoutFallback:
    def __init__(self,manifest,folder):
        self.docs=StructuredFallback(manifest,folder).docs
        self.observations={}

    def observe(self,hit):
        doc=self.docs[hit["document_id"]]
        if hit["sha256"]!=doc[1] or hit["category"]!=doc[2]:
            raise RuntimeError("Source identity mismatch")
        k=hit["document_id"],hit["page"]
        if k in self.observations:
            return self.observations[k]
        with pymupdf.open(doc[0]) as pdf:
            if not 1<=k[1]<=len(pdf):
                raise RuntimeError("Invalid page")
            page=pdf[k[1]-1]
            images=page.get_image_info(xrefs=True)
            result={"document_id":k[0],"page":k[1],"status":"UNSUPPORTED_PAGE"}
            if len(images)==1:
                info=images[0]
                rect=pymupdf.Rect(info["bbox"])
                if page.rect.contains(rect) and not rect.is_empty and info["xref"]>0 and info["width"]*info["height"]<=16_000_000:
                    embedded=pdf.extract_image(info["xref"])
                    if embedded:
                        with Image.open(io.BytesIO(embedded["image"])) as im:
                            native=png(im.convert("RGB"))
                        rendered=page.get_pixmap(clip=rect,dpi=240).tobytes("png")
                        views=[dict(analyze_layout(native),presentation="embedded_native"),
                               dict(analyze_layout(rendered),presentation="rendered_240")]
                        result=dict(result,bbox=list(rect),views=views,
                                    status="OK" if consistent(views) else "NO_TWO_PRESENTATION_AGREEMENT")
                        if result["status"]=="OK":
                            # The raster title must also agree with exactly one
                            # nearby PDF text title. Preserve the original OCR.
                            parsed=views[0]["parsed"]
                            matches=[]
                            for block in page.get_text("dict")["blocks"]:
                                for line in block.get("lines",[]):
                                    text="".join(s["text"] for s in line["spans"]).strip()
                                    b=line["bbox"]
                                    if COUNT_TITLE.search(text) and 0<=rect.y0-b[3]<=90 and b[0]<rect.x1 and b[2]>rect.x0 and rc.compact(text).casefold()==rc.compact(parsed["title"]).casefold():
                                        matches.append((text,list(b)))
                            if len(matches)!=1:
                                result["status"]="TITLE_NOT_CORROBORATED"
                            else:
                                result["chart"]=dict(parsed,title=matches[0][0],title_bbox=matches[0][1])
        self.observations[k]=result
        return result

    def apply(self,question,p):
        if p["answer"] is not None or not re.search(r"건수|몇\s*건|\bhow many\b|\bcount\b",question,re.I):
            return p
        # A retrieved text/image chunk must explicitly indicate a count chart.
        # Read only its already retrieved page, even if the image chunk itself
        # was not ranked. Page-level citations, not element scoring.
        found=[];seen=set()
        for rank,hit in enumerate(p["hits"],1):
            if hit["content_type"] not in ("text","image") or not COUNT_TITLE.search(rc.compact(hit["content"])):
                continue
            k=hit["document_id"],hit["page"]
            if k in seen:
                continue
            seen.add(k)
            observation=self.observe(hit)
            if observation["status"]!="OK":
                continue
            point=count_point(question,observation["chart"])
            if point is not None:
                found.append((rank,hit,point,observation))
        if len(found)!=1:
            return p
        rank,hit,point,observation=found[0]
        return dict(p,answer=str(point["value"]),evidence=[hit],answer_rank=rank,
                    review={"method":"raster_layout_geometry","derived":True,"ocr_review_required":True,
                            "point":point,"image_bbox":observation["bbox"],"presentations":observation["views"],
                            "independent_observations":False})
