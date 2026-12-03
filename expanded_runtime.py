"""Isolated in-memory DEV index, using existing PDF extraction and reader stack.

No PostgreSQL calls, no evaluation labels in the engine, no external model calls.
Cosine ranking mirrors the existing hash-v1 search but not DB execution latency.
"""
import hashlib
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pymupdf
import common
import extraction
import chunking
import reader
import ocr
import ocr_spacing
import raster_chart
from query_fallback import retry_empty


class Engine:
    def __init__(self,manifest,folder):
        self.documents={}
        self.hits=[]
        self.extraction=[]
        self.cache={}
        self.images={}
        self.lines={}
        self.rec={}
        self.extended={}
        self.spacing={}
        self.charts={}
        self.model="hash-v1"
        self.profile=common.processing_version()
        for row in manifest:
            path=folder/row["file"]
            if path.resolve().parent!=(folder/"pdfs").resolve() or hashlib.sha256(path.read_bytes()).hexdigest()!=row["sha256"]:
                raise RuntimeError("Invalid PDF identity")
            self.documents[row["document_id"]]=(path,row["sha256"])
            with pymupdf.open(path) as pdf:
                pages=[extraction.analyze_page(p) for p in pdf]
            try:
                chunks=chunking.chunk_analysis(pages,"advanced",700,100)
            except ValueError as exc:
                if "No searchable text" not in str(exc):
                    raise
                chunks=[]
            self.extraction.append({"document_id":row["document_id"],"chunks":len(chunks),
                                    "pages":[{"page":p["page"],"page_type":p["page_type"],"content_types":p["content_types"]} for p in pages]})
            for page,index,content,kind,meta in chunks:
                self.hits.append({"document_id":row["document_id"],"category":row["category"],"sha256":row["sha256"],
                                  "processing_version":self.profile,"version":1,"page":page,"chunk_index":index,
                                  "content":content,"content_type":kind,"metadata":meta})
        if not self.hits:
            raise RuntimeError("Empty index")
        self.vectors=np.asarray([common.offline_vector(h["content"],self.model) for h in self.hits],dtype=np.float32)
        self.vectors/=np.linalg.norm(self.vectors,axis=1,keepdims=True)
        answer=reader.build_ocr_answer(reader.answer,self.observe)
        answer=reader.build_ocr_answer(answer,self.observe_line)
        answer=reader.build_ocr_answer(answer,self.observe_rec)
        answer=reader.build_ocr_answer(answer,self.observe_extended)
        answer=reader.build_ocr_answer(answer,self.observe_spacing)
        self.answer=raster_chart.build_answer(answer,self.observe_chart)

    def search(self,category,query,top_k=5,candidate_version=None,trace_id=None):
        if candidate_version not in (None,1):
            return []
        v=np.asarray(common.offline_vector(query,self.model),dtype=np.float32)
        v/=np.linalg.norm(v)
        scores=self.vectors@v
        rows=[dict(h,score=float(s)) for h,s in zip(self.hits,scores) if h["category"]==category and s>=.01]
        return sorted(rows,key=lambda h:(-h["score"],h["document_id"],h["version"],h["page"],h["chunk_index"]))[:top_k]

    def key(self,hit):
        bbox=(hit.get("metadata") or {}).get("bbox") if hit["content_type"]=="image" else None
        if hit["content_type"]=="image" and not bbox:
            return None
        return hit["document_id"],hit["page"],tuple(bbox or ())

    def render(self,key,dpi):
        with pymupdf.open(self.documents[key[0]][0]) as pdf:
            page=pdf[key[1]-1]
            clip=pymupdf.Rect(key[2]) if key[2] else page.rect
            if clip.is_empty or not page.rect.contains(clip):
                return None
            return page.get_pixmap(clip=clip,dpi=dpi).tobytes("png")

    def observe(self,hit,source):
        key=self.key(hit)
        if key is None:
            return []
        if key not in self.cache:
            png=self.render(key,ocr.OCR_DPI)
            if png is None:
                return []
            self.images[key]=png
            self.cache[key]=ocr.retry_views(png)
        return self.cache[key]

    def observe_line(self,hit,source):
        if not self.observe(hit,source):
            return []
        key=self.key(hit)
        ck=key,source
        if ck not in self.lines:
            self.lines[ck]=ocr.line_retry_views(self.images[key],source)
        return [ocr.reconstruct_date_view(source,x) for x in self.lines[ck]]

    def observe_rec(self,hit,source):
        if not self.observe(hit,source):
            return []
        key=self.key(hit)
        ck=key,source
        if ck not in self.rec:
            self.rec[ck]=ocr.recognition_retry_views(self.images[key],source)
        return self.rec[ck]

    def observe_extended(self,hit,source):
        previous=self.observe_rec(hit,source)
        if not self.observe(hit,source):
            return []
        key=self.key(hit)
        ck=key,source
        if ck not in self.extended:
            self.extended[ck]=ocr.extended_recognition_views(self.images[key],source)
        return previous+self.extended[ck]

    def observe_spacing(self,hit,source):
        views=self.observe_extended(hit,source)
        if not views:
            return []
        key=self.key(hit)
        ck=key,source
        if ck not in self.spacing:
            self.spacing[ck]=ocr_spacing.reconstruct_views(self.images[key],source,views)
        return self.spacing[ck]

    def observe_chart(self,hit):
        key=self.key(hit)
        if key is None or not key[2]:
            return []
        if key not in self.charts:
            views=[]
            for dpi in (300,240):
                png=self.render(key,dpi)
                if png is None:
                    return []
                views.append(dict(raster_chart.analyze(png),dpi=dpi))
            self.charts[key]=views
        return self.charts[key]

    def invoke(self,question,category):
        hits=self.search(category,question,5)
        audit=[]
        hits=retry_empty(self.search,category,question,hits,5,audit=audit)
        review={}
        with patch.object(reader,"read",reader.build_reader(reader.read)):
            value,hit,rank=self.answer(question,hits,review)
        return {"answer":value,"evidence":[hit] if hit else [],"hits":hits,
                "answer_rank":rank,"search_audit":audit,"review":review}
