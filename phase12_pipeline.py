"""DEV-only composition and evidence checks. No gold labels in candidate functions."""
import copy
import math
from collections import defaultdict
import pymupdf
from expanded_hybrid import identity
from structured_fallback import StructuredFallback
from phase12_reasoning import text_facts,apply_fact,calculate
from phase12_document import OCRRecovery

def same_page(h):
    return h["document_id"],h["page"]

def pool(rankings,category):
    hits={};scores=defaultdict(float)
    for ranking in rankings:
        for rank,h in enumerate(ranking,1):
            if h["category"]!=category:
                raise RuntimeError("Ranking category mismatch")
            k=identity(h)
            if k in hits and any(h.get(f)!=hits[k].get(f) for f in ("sha256","content","version","metadata")):
                raise RuntimeError("Chunk content mismatch")
            hits.setdefault(k,h)
            scores[k]+=1/(60+rank)
    return [dict(hits[k],score=scores[k]) for k in sorted(hits,key=lambda k:(-scores[k],k))][:15]

def diversify(original,candidates):
    # Keep one representative of every original page and fill only duplicate
    # slots with newly ranked pages. No label/answer information used.
    out=[];pages=set();keys=set()
    for h in original+candidates:
        k=identity(h);page=same_page(h)
        if k not in keys and page not in pages and len(out)<5:
            out.append(h);keys.add(k);pages.add(page)
    for h in original+candidates:
        if len(out)==5:
            break
        k=identity(h)
        if k not in keys:
            out.append(h);keys.add(k)
    return out

def rank_cross(candidates,scores):
    if len(candidates)!=len(scores) or any(not isinstance(s,(int,float)) or not math.isfinite(s) for s in scores):
        raise RuntimeError("Invalid reranker scores")
    return [dict(h,score=float(s)) for h,s in sorted(zip(candidates,scores),key=lambda x:(-x[1],identity(x[0])))][:5]

class Pipeline:
    def __init__(self,manifest,folder):
        self.docs=StructuredFallback(manifest,folder).docs
        self.ocr=OCRRecovery(manifest,folder)
        self.pages={}
        self.page_counts={}

    def validate_hit(self,h,category):
        path,digest,doc_category=self.docs[h["document_id"]]
        if h["sha256"]!=digest or h["category"]!=category or category!=doc_category:
            raise RuntimeError("Hit source mismatch")
        k=same_page(h)
        if k not in self.pages:
            with pymupdf.open(path) as pdf:
                if not 1<=h["page"]<=len(pdf):
                    raise RuntimeError("Invalid page")
                self.pages[k]=[s.strip() for s in pdf[h["page"]-1].get_text().splitlines()]
                self.page_counts[k[0]]=len(pdf)
        return self.pages[k]

    def verify(self,h,line):
        return self.validate_hit(h,h["category"]).count(line.strip())==1

    def complete(self,doc,left,right):
        self.validate_hit(left["hit"],left["hit"]["category"])
        self.validate_hit(right["hit"],right["hit"]["category"])
        if self.page_counts[doc]!=2 or {left["hit"]["page"],right["hit"]["page"]}!={1,2}:
            return False
        # Implicit two-period arithmetic requires exactly the two observed
        # numerical fields in the complete source, not merely two retrieved hits.
        from explicit_calculation import FIELD
        fields=[(page,line) for page in (1,2) for line in self.pages[(doc,page)] if FIELD.fullmatch(line)]
        return len(fields)==2 and set(fields)=={(left["hit"]["page"],left["line"]),(right["hit"]["page"],right["line"])}

    def text(self,q,p):
        if p["answer"] is not None:
            return p
        return apply_fact(q,p,text_facts(p["hits"],self.verify),"bilingual_slot_reader")

    def calc(self,q,p):
        return calculate(q,p,self.verify,self.complete)

    def answer(self,q,p):
        for f in (self.text,self.calc,lambda q,p:self.ocr.apply(q,p,False),lambda q,p:self.ocr.apply(q,p,True)):
            p=f(q,p)
            if p["answer"] is not None:
                break
        return p

    def audit(self,q,old,new):
        # Original predictions are preserved, not recertified by this verifier.
        hits=new["hits"]
        if len(hits)>5 or len({identity(h) for h in hits})!=len(hits):
            return "INVALID_TOP5"
        for h in hits:
            self.validate_hit(h,q["category"])
        if old["answer"] is not None:
            return None if new==old else "CHANGED_EXISTING_ANSWER"
        if new["answer"] is None:
            return None if not new["evidence"] else "ABSTENTION_WITH_EVIDENCE"
        if not new["evidence"] or any(identity(e) not in {identity(h) for h in hits} for e in new["evidence"]):
            return "UNRETRIEVED_EVIDENCE"
        for e in new["evidence"]:
            self.validate_hit(e,q["category"])
        review=new.get("review",{});method=review.get("method")
        if method=="bilingual_slot_reader":
            from phase12_reasoning import FIELD,slot_match
            line=review.get("source_line","");match=FIELD.fullmatch(line)
            if (len(new["evidence"])!=1 or not match or match[2].strip()!=new["answer"] or
                not self.verify(new["evidence"][0],line) or
                not slot_match(q["question"],match[1].strip(),review.get("source_title",""))):
                return "TEXT_CLAIM_UNVERIFIED"
        elif method in ("ocr_row_consensus","ocr_rotated_row_consensus"):
            from phase12_reasoning import slot_match
            if len(new["evidence"])!=1:
                return "OCR_CITATION_INVALID"
            obs=self.ocr.observe(new["evidence"][0])
            found=[f for f in obs.get("facts",[]) if f["line"]==review.get("source_line") and f["value"]==new["answer"]
                   and slot_match(q["question"],f["key"],obs.get("title",""))]
            if obs["status"]!="OK" or len(found)!=1:
                return "OCR_CONSENSUS_UNVERIFIED"
        elif method=="expanded_explicit_calculation":
            operands=review.get("operands",[])
            if len(operands)!=2 or len(new["evidence"])!=2:
                return "CALC_OPERAND_COUNT"
            if any(not self.verify(e,o["line"]) or e["document_id"]!=o["document_id"] or e["page"]!=o["page"] for e,o in zip(new["evidence"],operands)):
                return "CALC_SOURCE_MISMATCH"
            # Re-execute the deterministic calculation from original hits.
            replay=self.calc(q["question"],dict(new,answer=None,evidence=[],review={}))
            if replay["answer"]!=new["answer"] or replay["review"]!=review:
                return "CALC_REPLAY_MISMATCH"
        else:
            return "UNKNOWN_CLAIM_METHOD"
        return None

def propose_retrieval(q,p,ranked,pipe):
    if p["answer"] is not None:
        return p
    new=dict(copy.deepcopy(p),hits=copy.deepcopy(ranked),answer=None,evidence=[],answer_rank=None,review={})
    return pipe.answer(q["question"],new)
