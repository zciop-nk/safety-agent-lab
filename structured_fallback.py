"""DEV fallback for explicit count bar charts and unit-bearing table headers.

Only retrieved pages, actual vector drawing objects, and original table rows.
No fixture IDs, generator values or evaluation labels.
"""
import re
from statistics import median
from pathlib import Path
import hashlib
import pymupdf
import reader

UNIT_HEADER=re.compile(r"^(.+?)\s*\((cm|mm|m|kg|g|days?|hours?|minutes?|s|%)\)$",re.I)
LABEL=re.compile(r"(?:[0-9]{1,2}(?:월|분기)|Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)",re.I)
COUNT_TITLE=re.compile(r"\(\s*(?:건|count)\s*\)",re.I)


def key(hit):
    return tuple(hit[k] for k in ("document_id","page","chunk_index","content_type"))


def unit_table(question,hits):
    found=[]
    for hit in hits:
        if hit["content_type"]!="table_row":
            continue
        segments=hit["content"].split(" | ")
        headers=[]
        changed=False
        for i,seg in enumerate(segments):
            name,colon,value=seg.partition(":")
            match=UNIT_HEADER.fullmatch(name.strip()) if colon and i>=2 else None
            if match:
                changed=True
                name=match[1]
            headers.append(name.strip()+": "+value.strip() if colon else seg)
        if not changed:
            continue
        fields=[s.partition(":")[0].casefold() for s in headers[2:]]
        if len(set(fields))!=len(fields):
            continue
        # Reuse the strict original Reader, with only the unit annotation removed.
        adjusted=dict(hit,content=" | ".join(headers))
        value=reader.read(question,adjusted)
        if value is not None:
            found.append((value,hit))
    if len(found)!=1:
        return None
    value,hit=found[0]
    return {"answer":value,"evidence":[hit],"review":{"method":"unit_header_match","source_content":hit["content"]}}


def chart_geometry(page):
    horizontal=[]; vertical=[]; rectangles=[]
    for drawing in page.get_drawings():
        for item in drawing["items"]:
            if item[0]=="l" and drawing.get("color") is not None and max(drawing["color"])<.3:
                a,b=item[1:3]
                if abs(a.y-b.y)<.3 and abs(a.x-b.x)>40:
                    horizontal.append((min(a.x,b.x),max(a.x,b.x),a.y))
                if abs(a.x-b.x)<.3 and abs(a.y-b.y)>40:
                    vertical.append((a.x,min(a.y,b.y),max(a.y,b.y)))
            elif item[0]=="re" and drawing.get("fill") is not None and min(drawing["fill"])<.85:
                rect=item[1]
                if rect.width>8 and rect.height>3:
                    rectangles.append((rect,tuple(drawing["fill"])))
    axes=[(x,top,bottom,right) for x,top,bottom in vertical for left,right,y in horizontal
          if abs(left-x)<1 and abs(y-bottom)<1 and right>x+40]
    words=page.get_text("words")
    output=[]
    for x,top,base,right in axes:
        span=base-top
        bars=[(rect,color) for rect,color in rectangles if rect.x0>x and rect.x1<right+1
              and rect.y0>=top-1 and abs(rect.y1-base)<1]
        bars.sort(key=lambda p:p[0].x0)
        if not 2<=len(bars)<=12 or len({color for _,color in bars})!=1:
            continue
        widths=[r.width for r,_ in bars]
        if max(widths)-min(widths)>max(1,.08*median(widths)) or any(a[0].x1>=b[0].x0 for a,b in zip(bars,bars[1:])):
            continue
        ticks=[]
        for w in words:
            y=(w[1]+w[3])/2
            if w[2]<=x and x-w[2]<=max(30,span*.3) and top-8<=y<=base+8 and re.fullmatch(r"[0-9]{1,4}",w[4]):
                ticks.append((int(w[4]),y,list(w[:4])))
        ticks.sort()
        if len(ticks)<3 or ticks[0][0]!=0 or len({t[0] for t in ticks})!=len(ticks):
            continue
        if any(a[1]<=b[1] for a,b in zip(ticks,ticks[1:])):
            continue
        scales=[(a[1]-b[1])/(b[0]-a[0]) for a,b in zip(ticks,ticks[1:])]
        scale=median(scales)
        if scale<2 or any(abs(s-scale)>scale*.025 for s in scales) or abs(ticks[0][1]-base)>max(3,span*.02):
            continue
        titles=[]
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines",[]):
                title="".join(s["text"] for s in line["spans"]).strip()
                b=line["bbox"]
                if COUNT_TITLE.search(title) and 0<=top-b[3]<=max(65,span*.25) and b[0]<right and b[2]>x:
                    titles.append((title,list(b)))
        if len(titles)!=1:
            continue
        points=[]
        for rect,_ in bars:
            labels=[w for w in words if base-1<=w[1]<=base+max(30,span*.12)
                    and rect.x0-3<=(w[0]+w[2])/2<=rect.x1+3 and LABEL.fullmatch(w[4])]
            raw=(base-rect.y0)/scale
            value=round(raw)
            if len(labels)!=1 or abs(raw-value)>.12 or not 0<value<=ticks[-1][0]:
                break
            points.append({"label":labels[0][4],"value":value,"raw_value":raw,"bbox":list(rect),"label_bbox":list(labels[0][:4])})
        if len(points)!=len(bars) or len({p["label"].casefold() for p in points})!=len(points):
            continue
        output.append({"title":titles[0][0],"title_bbox":titles[0][1],"axis":[x,top,base,right],
                       "ticks":ticks,"pixels_per_unit":scale,"points":points})
    return output


def count_point(question,chart):
    query=set(reader.tokens(question))
    # Match the actual named period and all subject words, not a numerical guess.
    requested=[p for p in chart["points"] if p["label"].casefold() in query]
    if len(requested)!=1:
        return None
    point=requested[0]
    if not (re.search(r"건수|몇\s*건",question) or re.search(r"\bhow many\b|\bcount\b",question,re.I)):
        return None
    generic=reader.STOPWORDS|{"counts","count","건"}
    subject=query-generic-{point["label"].casefold()}
    title=set(reader.tokens(COUNT_TITLE.sub("",chart["title"])))
    return point if subject and subject<=title else None


class StructuredFallback:
    def __init__(self,manifest,folder):
        self.docs={}
        self.cache={}
        for d in manifest:
            p=folder/d["file"]
            if p.resolve().parent!=(folder/"pdfs").resolve() or hashlib.sha256(p.read_bytes()).hexdigest()!=d["sha256"]:
                raise RuntimeError("Document identity mismatch")
            self.docs[d["document_id"]]=(p,d["sha256"],d["category"])

    def vector_chart(self,question,hits):
        # Never select an unretrieved page or silently treat a raster image as vector.
        if not re.search(r"건수|몇\s*건|\bhow many\b|\bcount\b",question,re.I):
            return None
        seen=set(); found=[]
        for h in hits:
            if h["content_type"]!="text":
                continue
            if not COUNT_TITLE.search(h["content"]):
                continue
            doc=self.docs[h["document_id"]]
            if h.get("sha256")!=doc[1] or h["category"]!=doc[2]:
                raise RuntimeError("Hit identity mismatch")
            k=(h["document_id"],h["page"])
            if k in seen:
                continue
            seen.add(k)
            if k not in self.cache:
                with pymupdf.open(doc[0]) as pdf:
                    self.cache[k]=chart_geometry(pdf[h["page"]-1])
            for chart in self.cache[k]:
                point=count_point(question,chart)
                if point is not None:
                    found.append((h,chart,point))
        if len(found)!=1:
            return None
        h,chart,point=found[0]
        return {"answer":str(point["value"]),"evidence":[h],
                "review":{"method":"vector_axis_geometry","derived":True,"chart":chart,"point":point}}

    def apply(self,question,prediction,mode):
        if prediction["answer"] is not None:
            return prediction
        candidate=unit_table(question,prediction["hits"]) if mode=="table" else self.vector_chart(question,prediction["hits"])
        if not candidate:
            return prediction
        evidence=candidate["evidence"][0]
        rank=next(i for i,h in enumerate(prediction["hits"],1) if key(h)==key(evidence))
        return dict(prediction,**candidate,answer_rank=rank)
