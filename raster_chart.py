"""Conservative single-series raster bar chart candidate (DEV, local only).

No generator, ground truth, expected answers, fixed bar colors or fixture IDs.
Unsupported geometry, ambiguous axes/labels and nonintegral values abstain.
"""
import io
import re
from statistics import median

import numpy as np
from PIL import Image


def compact(text):
    return re.sub(r"\s+", "", text)


def detect_bars(image):
    import cv2
    rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
    h,w = rgb.shape[:2]
    if h*w > 16_000_000 or min(h,w) < 100:
        return []
    # Saturated filled rectangles, regardless of hue.
    mask = ((rgb.max(axis=2)-rgb.min(axis=2) >= 55) & (rgb.min(axis=2)<190)).astype("uint8")
    n,_,stats,_ = cv2.connectedComponentsWithStats(mask,8)
    bars=[]
    for x,y,bw,bh,area in stats[1:]:
        if bw < max(8,w*.018) or bh < max(8,h*.025) or area < w*h*.0015:
            continue
        if area/(bw*bh)<.92 or bw>w*.35:
            return []
        color=np.median(rgb[y:y+bh,x:x+bw].reshape(-1,3),axis=0)
        bars.append({"box":[int(x),int(y),int(x+bw),int(y+bh)],"color":color.tolist()})
    if not 2<=len(bars)<=12:
        return []
    bars.sort(key=lambda b:b["box"][0])
    widths=[b["box"][2]-b["box"][0] for b in bars]
    bottoms=[b["box"][3] for b in bars]
    if max(widths)-min(widths)>max(3,.08*median(widths)) or max(bottoms)-min(bottoms)>max(3,.006*h):
        return []
    if any(np.max(np.abs(np.array(b["color"])-np.array(bars[0]["color"])))>25 for b in bars):
        return []
    if any(a["box"][2]>=b["box"][0] for a,b in zip(bars,bars[1:])):
        return []
    # A dark horizontal axis at the common baseline is mandatory.
    base=round(median(bottoms))
    x0=bars[0]["box"][0]; x1=bars[-1]["box"][2]
    dark=(rgb.max(axis=2)<105)
    if not any(float(dark[y,x0:x1].mean())>=.8 for y in range(max(0,base-4),min(h,base+5))):
        return []
    return [b["box"] for b in bars]


def read_boxes(png):
    import ocr
    pad,unclip=ocr.preprocess_settings()
    if ocr.engine_name()=="none":
        return []
    try:
        result=ocr._engine(unclip)(ocr._pad(png,pad) if pad else png)
        texts=list(result.txts or ())
        scores=list(result.scores or ())
        boxes=result.boxes.tolist() if result.boxes is not None else []
        if not len(texts)==len(scores)==len(boxes):
            return []
        rows=[]
        for text,score,box in zip(texts,scores,boxes):
            if len(box)!=4 or not np.isfinite(np.array(box)).all() or not 0<=float(score)<=1:
                return []
            rows.append({"text":text.strip(),"confidence":float(score),
                         "box":[float(min(p[0] for p in box)-pad),float(min(p[1] for p in box)-pad),
                                float(max(p[0] for p in box)-pad),float(max(p[1] for p in box)-pad)]})
        return rows
    except Exception:
        return []


def parse_geometry(bars, rows, width, height):
    if not bars or not rows:
        return None
    base=median(b[3] for b in bars)
    first=bars[0][0]
    top=min(b[1] for b in bars)
    title=[]; ticks=[]; labels=[]
    for row in rows:
        x0,y0,x1,y1=row["box"]
        x=(x0+x1)/2; y=(y0+y1)/2
        t=compact(row["text"])
        if row["confidence"]<.8:
            continue
        if x1<first and abs(y-base)<height*.90 and y<=base+height*.035 and re.fullmatch(r"[0-9]{1,4}",t):
            ticks.append((int(t),y,row))
        elif y0>=base-4 and y<=base+height*.12 and x>=first-height*.02 and re.fullmatch(r"[0-9]{1,2}(?:분기|월)|[A-Za-z]{3,12}",t):
            labels.append((t,x,row))
        elif y1<top and re.search(r"[가-힣A-Za-z]",t) and re.search(r"\(건\)|\(count\)",t,re.I):
            title.append(row)
    if len(title)!=1 or len(ticks)<3 or len(labels)!=len(bars):
        return None
    ticks.sort()
    if ticks[0][0]!=0 or len({t[0] for t in ticks})!=len(ticks):
        return None
    if any(b[1]>=a[1] for a,b in zip(ticks,ticks[1:])):
        return None
    steps=[(a[1]-b[1])/(b[0]-a[0]) for a,b in zip(ticks,ticks[1:])]
    scale=median(steps)
    if scale<2 or any(abs(s-scale)>scale*.05 for s in steps):
        return None
    if abs(ticks[0][1]-base)>max(6,height*.025):
        return None
    labels.sort(key=lambda v:v[1])
    if len({v[0] for v in labels})!=len(labels):
        return None
    points=[]
    for bar,(label,x,row) in zip(bars,labels):
        if not bar[0]-height*.02 <= x <= bar[2]+height*.02:
            return None
        raw=(base-bar[1])/scale
        value=round(raw)
        if abs(raw-value)>.16 or not 0<value<=ticks[-1][0]:
            return None
        points.append({"label":label,"value":value,"raw_value":round(raw,4),"bar_pixels":bar,"label_observation":row})
    return {"title":title[0]["text"],"title_observation":title[0],"points":points,
            "ticks":[{"value":v,"center_y":y,"observation":r} for v,y,r in ticks],
            "baseline_pixels":base,"pixels_per_unit":scale,"image_size":[width,height]}


def analyze(png):
    with Image.open(io.BytesIO(png)) as im:
        if im.width*im.height>16_000_000:
            return {"status":"UNSUPPORTED_SIZE"}
        bars=detect_bars(im)
        rows=read_boxes(png) if bars else []
        parsed=parse_geometry(bars,rows,im.width,im.height)
        return {"status":"OK" if parsed else "NO_GEOMETRY_CONSENSUS","bars":bars,"ocr":rows,"parsed":parsed}


def signature(view):
    if view.get("status")!="OK" or not view.get("parsed"):
        return None
    p=view["parsed"]
    return compact(p["title"]),tuple((x["label"],x["value"]) for x in p["points"])


def build_answer(original, observe):
    """Only after baseline abstention, and only for an explicitly asked count."""
    import reader
    def answer(question,hits,review=None):
        value,hit,rank=original(question,hits,review)
        if value is not None:
            return value,hit,rank
        # No extrapolation, comparisons, safety judgments or label inference.
        if not re.fullmatch(r"\s*[0-9]{1,2}(?:분기|월)\s+[가-힣 ]{2,30}\s+건수(?:는|가|은)?\s*\?*\s*",question):
            return None,None,None
        found=[]
        for i,h in enumerate(hits,1):
            if h.get("content_type")!="image" or not (h.get("metadata") or {}).get("bbox"):
                continue
            # Require a chart title/count marker in the retrieved OCR/caption, not an arbitrary image.
            if not re.search(r"그래프|차트|래스터|\(\s*건\s*\)",h.get("content","")):
                continue
            views=observe(h)
            if len(views)!=2 or not signature(views[0]) or signature(views[0])!=signature(views[1]):
                continue
            chart=views[0]["parsed"]
            for p in chart["points"]:
                derived=dict(h,content=chart["title"]+" | "+p["label"]+": "+str(p["value"]),content_type="chart_point")
                if reader.read(question,derived)==str(p["value"]):
                    found.append((str(p["value"]),h,i,p,views))
        if len(found)!=1:
            return None,None,None
        value,hit,rank,point,views=found[0]
        if review is not None:
            review.update(source="image",ocr_review_required=True,
                          chart_reconstruction={"method":"linear_axis_bar_geometry","derived":True,
                                                "point":point,"views":views})
        return value,hit,rank
    return answer
