"""Point-level chart validation. Never infer a missing month from its neighbors."""
import re
from statistics import median
import pymupdf
from raster_layout_fallback import RasterLayoutFallback
from structured_fallback import COUNT_TITLE,LABEL
from raster_chart import compact

def tick_fit(rows,x,base,h):
    ticks=[]
    for r in rows:
        b=r["box"]; t=compact(r["text"])
        y=(b[1]+b[3])/2
        if r["confidence"]>=.8 and b[2]<=x+3 and y<=base+h*.035 and re.fullmatch(r"[0-9]{1,4}",t):
            ticks.append((int(t),y,r))
    ticks.sort(key=lambda t:t[0])
    if len(ticks)<3 or ticks[0][0]!=0 or len({t[0] for t in ticks})!=len(ticks):
        return None
    if any(b[1]>=a[1] for a,b in zip(ticks,ticks[1:])):
        return None
    scales=[(a[1]-b[1])/(b[0]-a[0]) for a,b in zip(ticks,ticks[1:])]
    scale=median(scales)
    if scale<2 or any(abs(s-scale)>scale*.025 for s in scales) or abs(ticks[0][1]-base)>max(5,h*.018):
        return None
    return {"scale":scale,"maximum":ticks[-1][0],"ticks":ticks}

def observed_labels(rows,bar,base,h):
    selected=[]
    for r in rows:
        b=r["box"]
        center=(b[0]+b[2])/2
        if r["confidence"]>=.8 and base-4<=b[1] and (b[1]+b[3])/2<=base+h*.13 and bar[0]-h*.02<=center<=bar[2]+h*.02:
            selected.append(r)
    labels={compact(r["text"]).casefold() for r in selected if LABEL.fullmatch(compact(r["text"]))}
    # Join ONLY separately observed digit and unit on the same line, with
    # neighboring boxes. Never substitute an unobserved digit or unit.
    for a in selected:
        for b in selected:
            if a is b or not re.fullmatch(r"[0-9]{1,2}",compact(a["text"])) or compact(b["text"]) not in ("월","분기"):
                continue
            aa,bb=a["box"],b["box"]
            height=min(aa[3]-aa[1],bb[3]-bb[1])
            overlap=min(aa[3],bb[3])-max(aa[1],bb[1])
            if height>0 and overlap>=.6*height and aa[0]<bb[0] and -.45*height<=bb[0]-aa[2]<=.5*height:
                label=compact(a["text"])+compact(b["text"])
                if LABEL.fullmatch(label):
                    labels.add(label)
    return labels

def analyze_points(view,title):
    if not view.get("bars") or "vertical_axis_x" not in view:
        return {"status":"NO_AXIS","points":[]}
    bars=view["bars"]; w,h=view["image_size"]; x=view["vertical_axis_x"]
    base=median(b[3] for b in bars)
    top=min(b[1] for b in bars)
    # PDF text-layer caption is an actual nearby source. If a complete
    # high-confidence raster title disagrees, reject rather than override.
    titles={compact(r["text"]).casefold() for r in view.get("title_ocr",[])+view.get("full_ocr",[])
            if r["confidence"]>=.8 and r["box"][3]<top and COUNT_TITLE.search(compact(r["text"]))}
    if titles and titles!={compact(title).casefold()}:
        return {"status":"TITLE_CONFLICT","points":[],"ocr_titles":sorted(titles)}
    fits=[f for rows in (view.get("full_ocr",[]),view.get("tick_ocr",[])) if (f:=tick_fit(rows,x,base,h))]
    if not fits:
        return {"status":"TICKS_UNVERIFIED","points":[]}
    if any(abs(f["scale"]-fits[0]["scale"])>.025*fits[0]["scale"] or f["maximum"]!=fits[0]["maximum"] for f in fits):
        return {"status":"TICK_CONFLICT","points":[]}
    points=[]; records=[]
    for i,bar in enumerate(bars):
        labels=observed_labels(view.get("full_ocr",[]),bar,base,h)|observed_labels(view.get("label_ocr",[]),bar,base,h)
        raw=[(base-bar[1])/f["scale"] for f in fits]
        values={round(v) for v in raw}
        record={"index":i,"labels":sorted(labels),"raw_values":raw}
        records.append(record)
        if len(labels)!=1 or len(values)!=1 or any(abs(v-round(v))>.12 for v in raw):
            continue
        value=next(iter(values))
        if not 0<value<=fits[0]["maximum"]:
            continue
        points.append({"index":i,"label":next(iter(labels)),"value":value,"bar_pixels":bar,
                       "relative_box":[bar[0]/w,bar[1]/h,bar[2]/w,bar[3]/h],"raw_values":raw})
    # The same label cannot name two separate bars, even if the heights agree.
    points=[p for p in points if sum(p["label"] in r["labels"] for r in records)==1]
    return {"status":"OK" if points else "NO_VALID_POINTS","points":points,"records":records,"tick_fits":fits,
            "ocr_titles":sorted(titles),"title_source":"nearby_pdf_text"}

def agree_points(a,b):
    points=[]
    for p in a.get("points",[]):
        matches=[q for q in b.get("points",[]) if p["index"]==q["index"] and p["label"]==q["label"] and p["value"]==q["value"]
                 and max(abs(x-y) for x,y in zip(p["relative_box"],q["relative_box"]))<=.025]
        if len(matches)==1:
            points.append(dict(p,second_presentation=matches[0]))
    return points

class RasterPointFallback(RasterLayoutFallback):
    def observe(self,hit):
        observation=super().observe(hit)
        if "point_validation" in observation:
            return observation
        k=hit["document_id"],hit["page"]
        if len(observation.get("views",[]))!=2:
            return observation
        rect=pymupdf.Rect(observation["bbox"])
        matches=[]
        with pymupdf.open(self.docs[k[0]][0]) as pdf:
            page=pdf[k[1]-1]
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines",[]):
                    text="".join(s["text"] for s in line["spans"]).strip()
                    b=line["bbox"]
                    if COUNT_TITLE.search(text) and 0<=rect.y0-b[3]<=90 and b[0]<rect.x1 and b[2]>rect.x0:
                        matches.append((text,list(b)))
        if len(matches)!=1:
            observation=dict(observation,status="NO_UNIQUE_PDF_TITLE",point_validation=[])
        else:
            title,title_bbox=matches[0]
            views=observation["views"]
            validated=[analyze_points(v,title) for v in views]
            # Require the same number of observed bars; match by normalized
            # geometry and explicitly read label, not by assumed month order.
            points=agree_points(*validated) if len(views[0]["bars"])==len(views[1]["bars"]) else []
            observation=dict(observation,status="OK" if points else "NO_POINT_CONSENSUS",
                             point_validation=validated,chart={"title":title,"title_bbox":title_bbox,"points":points})
        self.observations[k]=observation
        return observation

    def apply(self,question,p):
        result=super().apply(question,p)
        if result is p:
            return p
        return dict(result,review=dict(result["review"],method="raster_point_geometry",
                                       title_source="nearby_pdf_text",
                                       independent_observations=False))
