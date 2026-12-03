"""DEV-only lexical + hash ranking. No semantic model or answer labels."""
from collections import Counter
import math
import re

def identity(hit):
    return tuple(hit[k] for k in ("document_id","page","chunk_index","content_type"))

def tokenize(text):
    from reader import tokens
    return tokens(text)

class BM25:
    def __init__(self,hits):
        self.hits=list(hits)
        self.tf=[Counter(tokenize(h["content"])) for h in self.hits]
        self.lengths=[sum(t.values()) for t in self.tf]
    def search(self,category,query,limit=10):
        ids=[i for i,h in enumerate(self.hits) if h["category"]==category]
        if not ids:
            return []
        avg=sum(self.lengths[i] for i in ids)/len(ids) or 1
        terms=set(tokenize(query))
        df={t:sum(t in self.tf[i] for i in ids) for t in terms}
        rows=[]
        for i in ids:
            score=0.
            for t in sorted(terms):
                tf=self.tf[i][t]
                if tf:
                    idf=math.log1p((len(ids)-df[t]+.5)/(df[t]+.5))
                    score+=idf*tf*2.2/(tf+1.2*(.25+.75*self.lengths[i]/avg))
            if score>0:
                rows.append(dict(self.hits[i],score=score))
        return sorted(rows,key=lambda h:(-h["score"],identity(h)))[:limit]

def fuse(rankings,limit=5,k=60):
    scores={}; rows={}
    for ranking in rankings:
        seen=set()
        for rank,hit in enumerate(ranking,1):
            key=identity(hit)
            if key in seen:
                continue
            seen.add(key)
            rows.setdefault(key,hit)
            scores[key]=scores.get(key,0.)+1/(k+rank)
    return [dict(rows[key],score=scores[key]) for key in sorted(scores,key=lambda key:(-scores[key],key))[:limit]]

class Hybrid:
    def __init__(self,engine):
        import common
        import numpy as np
        self.engine=engine
        self.bm25=BM25(engine.hits)
        self.vectors=np.asarray([common.offline_vector(h["content"],"hash-ko-v1") for h in engine.hits],dtype=np.float32)
        self.vectors/=np.linalg.norm(self.vectors,axis=1,keepdims=True)
        self.original=engine.search
    def search(self,category,query,top_k=5,candidate_version=None,trace_id=None):
        import common
        import numpy as np
        if candidate_version not in (None,1):
            return []
        original=self.original(category,query,10,candidate_version,trace_id)
        v=np.asarray(common.offline_vector(query,"hash-ko-v1"),dtype=np.float32)
        v/=np.linalg.norm(v)
        scores=self.vectors@v
        ko=sorted([dict(h,score=float(s)) for h,s in zip(self.engine.hits,scores)
                   if h["category"]==category and s>=.01],
                  key=lambda h:(-h["score"],identity(h)))[:10]
        lexical=self.bm25.search(category,query,10)
        return fuse([original,ko,lexical],limit=top_k)
