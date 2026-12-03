"""Verified-field source index and candidate reader. Development use only."""
import copy
import re
from collections import defaultdict
import pymupdf
from expanded_hybrid import identity
from phase12_reasoning import FIELD, simple_value, slot_match, terms, BLOCK, ARITH
from phase12_projection_ocr import ProjectionOCR
from phase12_pipeline import Pipeline

def scope_variants(question,titles):
    # Keep original; strip only an explicitly present complete source title.
    out={question.strip()}
    for title in titles:
        title=title.strip()
        if len(title)<3:
            continue
        escaped=re.escape(title).replace(r"\ ",r"\s+")
        for regex in (r"^"+escaped+r"\s*(?:의|에서)\s*(.+)$",
                      r"^(.+?)\s+in\s+(?:the\s+)?"+escaped+r"\s*[?？]?$"):
            match=re.fullmatch(regex,question.strip(),re.I)
            if match and match[1].strip():
                out.add(match[1].strip())
    return out

def match(question,fact):
    if BLOCK.search(question) or ARITH.search(question):
        return False
    title=" ".join(fact["titles"])
    for q in scope_variants(question,fact["titles"]):
        if slot_match(q,fact["key"],title):
            return True
    # Short figure labels are identifiers, not ordinary word tokens.
    key=fact["key"]
    if not re.fullmatch(r"[A-Z]",key) or not re.search(r"라벨|labels?",question,re.I):
        return False
    ids=re.findall(r"(?<![A-Za-z0-9])([A-Z])(?![A-Za-z0-9])",question)
    if ids!=[key]:
        return False
    rest=re.sub(r"(?<![A-Za-z0-9])"+key+r"(?:은|는|이|가)?(?![A-Za-z0-9])"," ",question)
    requested=terms(rest)
    return bool(requested and requested<=terms(title))

def append_source(hits,source):
    # Rank verified source first only when the original top5 lacks its page.
    same=[h for h in hits if (h["document_id"],h["page"])==(source["document_id"],source["page"])]
    if same:
        return list(hits),same[0]
    return [source]+list(hits[:4]),source

class Recovery:
    def __init__(self,manifest,folder):
        self.pipe=Pipeline(manifest,folder)
        self.docs=self.pipe.docs
        self.ocr=ProjectionOCR(self.docs)
        self.index=[]
        self.by_page=defaultdict(list)

    def add(self,doc_id,page,kind,titles,f):
        _,digest,category=self.docs[doc_id]
        index=len(self.by_page[(doc_id,page)])
        hit={"document_id":doc_id,"page":page,"category":category,"sha256":digest,
             "version":1,"processing_version":"dev-verified-source-field-v1",
             "chunk_index":index,"content_type":kind,"content":"\n".join(titles+[f["line"]]),
             "metadata":{"derived":kind=="verified_ocr_row","source_line":f["line"],
                         "bbox":f.get("image_bbox"),"review_required":kind=="verified_ocr_row"}}
        entry=dict(f,titles=titles,hit=hit)
        self.index.append(entry)
        self.by_page[(doc_id,page)].append(entry)

    def build(self):
        for doc_id,(path,digest,category) in self.docs.items():
            with pymupdf.open(path) as pdf:
                for page in pdf:
                    page_no=page.number+1
                    lines=[s.strip() for s in page.get_text().splitlines() if s.strip()]
                    titles=[s for s in lines if ":" not in s and len(s)<=100 and not re.search(r"\d",s)]
                    counts=defaultdict(int)
                    for line in lines:
                        m=FIELD.fullmatch(line)
                        if m:counts[m[1].strip().casefold()]+=1
                    for line in lines:
                        m=FIELD.fullmatch(line)
                        if m and counts[m[1].strip().casefold()]==1 and simple_value(m[2].strip()):
                            self.add(doc_id,page_no,"verified_text_field",titles,
                                     {"key":m[1].strip(),"value":m[2].strip(),"line":line})
                    if page.get_image_info(xrefs=True):
                        obs=self.ocr.observe(doc_id,page_no)
                        if obs["status"]=="OK":
                            for f in obs["facts"]:
                                self.add(doc_id,page_no,"verified_ocr_row",obs["titles"],
                                         dict(f,image_bbox=obs["bbox"],rotation=obs["rotation"]))

    def apply(self,q,p,kind,expand=False):
        if p["answer"] is not None:
            return p
        pages={(h["document_id"],h["page"]) for h in p["hits"]}
        found=[f for f in self.index if f["hit"]["category"]==q["category"] and f["hit"]["content_type"]==kind
               and (expand or (f["hit"]["document_id"],f["hit"]["page"]) in pages)
               and match(q["question"],f)]
        if len(found)!=1:
            return p
        f=found[0]
        hits,evidence=append_source(p["hits"],f["hit"])
        review={"method":"verified_source_field_retrieval" if expand else "verified_source_field_reader",
                "kind":kind,"source_key":f["key"],"source_line":f["line"],"titles":f["titles"],
                "source_index_identity":list(identity(f["hit"])),
                "derived":kind=="verified_ocr_row","semantic_entailment_verified":False}
        if kind=="verified_ocr_row":
            review.update(rotation=f["rotation"],image_bbox=f["image_bbox"],
                          first=f["first"],second=f["second"],independent_observations=False)
        return dict(p,answer=f["value"],hits=hits,evidence=[evidence],
                    answer_rank=next(i for i,h in enumerate(hits,1) if identity(h)==identity(evidence)),review=review)

    def audit(self,q,old,new,kind,expand):
        if old["answer"] is not None:
            return None if new==old else "EXISTING_ANSWER_CHANGED"
        if new["answer"] is None:
            return None if new==old else "ABSTENTION_CHANGED"
        for h in new["hits"]:
            self.pipe.validate_hit(h,q["category"])
        if len(new["hits"])>5 or len({identity(h) for h in new["hits"]})!=len(new["hits"]):
            return "INVALID_RANKING"
        if self.apply(q,old,kind,expand)!=new:
            return "NONREPRODUCIBLE_FIELD_CLAIM"
        r=new["review"]
        facts=[f for f in self.index if list(identity(f["hit"]))==r["source_index_identity"]]
        if len(facts)!=1 or facts[0]["value"]!=new["answer"] or len(new["evidence"])!=1:
            return "UNVERIFIED_FIELD"
        f=facts[0];e=new["evidence"][0]
        if (e["document_id"],e["page"])!=(f["hit"]["document_id"],f["hit"]["page"]):
            return "WRONG_SOURCE_PAGE"
        if kind=="verified_text_field" and not self.pipe.verify(e,f["line"]):
            return "TEXT_LINE_NOT_IN_PDF"
        if kind=="verified_ocr_row":
            obs=self.ocr.observe(e["document_id"],e["page"])
            if obs["status"]!="OK" or not any(v["line"]==f["line"] and v["first"]==f["first"] and v["second"]==f["second"] for v in obs["facts"]):
                return "OCR_OBSERVATION_MISSING"
        return None
