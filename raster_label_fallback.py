"""Bounded recognition-only retry for missing labels on retrieved raster charts.

Uses the actual label pixels, never the question or neighboring month sequence
to infer a character. Two agreeing crop readings plus existing second-image
geometry are required; same recognizer, same source, not independent review.
"""
import copy
import io
import re
from statistics import median

import numpy as np
from PIL import Image,ImageOps,ImageFilter
import pymupdf
import ocr
from raster_chart import compact
from raster_layout_fallback import png
from raster_point_fallback import RasterPointFallback,analyze_points,agree_points,observed_labels
from structured_fallback import LABEL

def label_crop(image,bars,index):
    w,h=image.size
    b=bars[index]
    base=round(median(v[3] for v in bars))
    # Separate bars by the midpoint of the gaps, never include another label.
    left=(bars[index-1][2]+b[0])//2 if index else max(0,b[0]-round((b[2]-b[0])*.4))
    right=(b[2]+bars[index+1][0])//2 if index+1<len(bars) else min(w,b[2]+round((b[2]-b[0])*.4))
    top=min(h,base+max(3,round(h*.004)))
    bottom=min(h,base+round(h*.13))
    if right-left<10 or bottom-top<10:
        return None
    region=image.convert("L").crop((left,top,right,bottom))
    dark=np.asarray(region)<150
    ys,xs=np.where(dark)
    if len(xs)<20:
        return None
    box=[left+int(xs.min()),top+int(ys.min()),left+int(xs.max())+1,top+int(ys.max())+1]
    if box[2]-box[0]<5 or box[3]-box[1]<5 or box[2]-box[0]>(right-left)*.9 or box[3]-box[1]>(bottom-top)*.85:
        return None
    if box[0]<=left+1 or box[2]>=right-1 or box[1]<=top+1 or box[3]>=bottom-1:
        return None
    return box

def agree_reads(runs):
    valid=[]
    for run in runs:
        lines=run.get("lines",[])
        if run.get("status")!="OK" or len(lines)!=1:
            continue
        text=compact(lines[0]["text"]).casefold()
        if lines[0]["confidence"]>=.90 and LABEL.fullmatch(text):
            valid.append((text,lines[0]["confidence"],run["view"]))
    if len({t for t,_,_ in valid})!=1 or len({v for _,_,v in valid})<2:
        return None
    return {"text":valid[0][0],"confidence":min(c for _,c,_ in valid),
            "agreeing_views":[v for _,_,v in valid]}

def retry_label(image,box,recognize=ocr.recognize_crop):
    crop=image.convert("L").crop(box)
    if crop.width*crop.height>1_000_000:
        return []
    runs=[]
    # Fixed presentations, independent of label content or desired answer.
    for name,sx,sy,mode in (("native",1.,1.,"gray"),("wide",1.45,1.,"contrast"),
                           ("tall",1.,1.45,"contrast"),("sharp",1.25,1.25,"sharp")):
        im=crop.resize((max(1,round(crop.width*sx)),max(1,round(crop.height*sy))),Image.Resampling.LANCZOS)
        if mode!="gray":
            im=ImageOps.autocontrast(im)
        if mode=="sharp":
            im=im.filter(ImageFilter.UnsharpMask(radius=1,percent=120,threshold=3))
        im=ImageOps.expand(im,border=max(6,round(im.height*.15)),fill=255)
        runs.append(dict(recognize(png(im)),view=name,crop_pixels=box,scale_x=sx,scale_y=sy))
    return runs

class RasterLabelFallback(RasterPointFallback):
    def __init__(self,manifest,folder,observations):
        super().__init__(manifest,folder)
        self.prior={(o["document_id"],o["page"]):o for o in observations}
        if len(self.prior)!=len(observations):
            raise RuntimeError("Duplicate observations")

    def observe(self,hit):
        k=hit["document_id"],hit["page"]
        doc=self.docs[k[0]]
        if hit["sha256"]!=doc[1] or hit["category"]!=doc[2]:
            raise RuntimeError("Source identity mismatch")
        if k in self.observations:
            return self.observations[k]
        original=self.prior.get(k)
        if original is None or not original.get("chart") or len(original.get("views",[]))!=2:
            result={"document_id":k[0],"page":k[1],"status":"NO_PRIOR_VALIDATED_CHART"}
            self.observations[k]=result
            return result
        observation=copy.deepcopy(original)
        views=observation["views"]
        if len(views[0].get("bars",[]))!=len(views[1].get("bars",[])):
            raise RuntimeError("Bar count mismatch")
        chart=observation["chart"]
        title=chart["title"]
        old=observation["point_validation"]
        with pymupdf.open(doc[0]) as pdf:
            page=pdf[k[1]-1]
            images=page.get_image_info(xrefs=True)
            if len(images)!=1 or images[0]["xref"]<=0 or list(images[0]["bbox"])!=observation["bbox"]:
                raise RuntimeError("Image identity mismatch")
            embedded=pdf.extract_image(images[0]["xref"])
            with Image.open(io.BytesIO(embedded["image"])) as im:
                native=im.convert("RGB")
            rect=pymupdf.Rect(observation["bbox"])
            with Image.open(io.BytesIO(page.get_pixmap(clip=rect,dpi=240).tobytes("png"))) as im:
                rendered=im.convert("RGB")
        retries=[]
        for view,image,validation in zip(views,(native,rendered),old):
            if list(image.size)!=view["image_size"]:
                raise RuntimeError("Presentation size mismatch")
            bars=view["bars"]
            if not validation.get("tick_fits"):
                continue
            records=validation["records"]
            if len(records)!=len(bars):
                raise RuntimeError("Point record mismatch")
            for record in records:
                index=record["index"]
                # Only missing labels, not conflicting labels or uncertain values.
                if record["labels"] or not record["raw_values"] or any(abs(v-round(v))>.12 for v in record["raw_values"]):
                    continue
                box=label_crop(image,bars,index)
                if box is None:
                    continue
                runs=retry_label(image,box)
                result=agree_reads(runs)
                retries.append({"presentation":view["presentation"],"index":index,"crop_pixels":box,"runs":runs,"accepted":result})
                if result is not None:
                    view.setdefault("label_ocr",[]).append(dict(result,box=box,derived_from_crop=True))
        new=[analyze_points(v,title) for v in views]
        points=agree_points(*new)
        # Recheck old accepted points, not silently replace any previously verified label.
        old_points={(p["index"],p["label"],p["value"]) for p in chart["points"]}
        new_points={(p["index"],p["label"],p["value"]) for p in points}
        if not old_points<=new_points:
            observation=dict(original,status="RETRY_REGRESSION",label_retries=retries)
        else:
            observation=dict(observation,status="OK" if points else "NO_POINT_CONSENSUS",
                             point_validation=new,chart=dict(chart,points=points),label_retries=retries)
        self.observations[k]=observation
        return observation

    def apply(self,question,p):
        result=super().apply(question,p)
        if result is p:
            return p
        return dict(result,review=dict(result["review"],method="raster_label_retry_geometry",
                                       independent_observations=False))
