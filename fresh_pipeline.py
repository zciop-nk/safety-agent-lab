"""Fixed fresh pipeline assembled from accepted DEV candidates.

No stored predictions, question IDs, expected answers, or selection gates.
Local E5 only; no DB, API, or real-world safety authorization.
"""
import json
import subprocess
import time
from pathlib import Path
import hashlib
import numpy as np
from expanded_runtime import Engine
from expanded_hybrid import identity
from query_fallback import normalized_query,retry_empty
from structured_fallback import StructuredFallback
from explicit_calculation import CalculationFallback
from semantic_answer_replay import answer_ranked
from semantic_field_reader import candidates,predict,POLICIES
from raster_point_fallback import RasterPointFallback
from raster_label_fallback import RasterLabelFallback
from phase12_recovery import Recovery
from phase12_question_normalization import formatting,typo_variant

ROOT=Path(__file__).resolve().parent
MODEL_HASHES={
    "config.json":"69137736cab8b8903a07fe8afaafdda25aac55415a12a55d1bffa9f581abf959",
    "model.safetensors":"1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477",
    "tokenizer.json":"0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    "tokenizer_config.json":"a1d6bc8734a6f635dc158508bef000f8e2e5a759c7d92f984b2c86e5ff53425b",
    "sentencepiece.bpe.model":"cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    "special_tokens_map.json":"d05497f1da52c5e09554c0cd874037a083e1dc1b9cfd48034d1c717f1afc07a7",
}

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

class LocalE5:
    def __init__(self,python,model):
        self.python=Path(python).resolve()
        self.model=Path(model).resolve()
        if not self.python.is_file() or any(digest(self.model/name)!=sha for name,sha in MODEL_HASHES.items()):
            raise RuntimeError("Local E5 identity mismatch")
        self.info={}
        self.calls=0
        self.elapsed_ms=0

    def encode(self,passages,queries):
        if not passages or not queries:
            raise ValueError("Empty embedding input")
        start=time.perf_counter()
        p=subprocess.run([str(self.python),str(ROOT/"scripts"/"local_e5_worker.py")],
                         input=json.dumps({"model_path":str(self.model),"passages":passages,"queries":queries},ensure_ascii=True),
                         encoding="utf-8",capture_output=True,check=True)
        result=json.loads(p.stdout)
        if result["files_sha256"]!=MODEL_HASHES:
            raise RuntimeError("Worker model identity mismatch")
        arrays=[]
        for key,n in (("passages",len(passages)),("queries",len(queries))):
            a=np.asarray(result[key],dtype=np.float32)
            if a.shape!=(n,384) or not np.isfinite(a).all() or not np.allclose(np.linalg.norm(a,axis=1),1,atol=.001):
                raise RuntimeError("Invalid embeddings")
            arrays.append(a)
        self.calls+=1
        self.elapsed_ms+=(time.perf_counter()-start)*1000
        self.info={k:result[k] for k in ("files_sha256","torch","transformers")}
        return arrays

class FreshPipeline:
    def __init__(self,manifest,folder,embed):
        self.embed=embed
        self.engine=Engine(manifest,folder)
        self.structured=StructuredFallback(manifest,folder)
        self.calculation=CalculationFallback(manifest,folder)
        self.points=RasterPointFallback(manifest,folder)
        self.manifest=manifest
        self.folder=folder
        self.recovery=Recovery(manifest,folder)
        self.recovery.build()
        self.pipe=self.recovery.pipe

    def run(self,inputs):
        # Batch embeddings are only an efficiency choice. All candidate
        # decisions depend on each query/source, never other questions' labels.
        queries=sorted({s for q in inputs for s in (q["question"],normalized_query(q["question"])) if s})
        pvec,qvec=self.embed.encode([h["content"] for h in self.engine.hits],queries)
        lookup=dict(zip(queries,qvec))
        def search(category,query,top_k=5,candidate_version=None,trace_id=None):
            if candidate_version not in (None,1):
                return []
            scores=pvec@lookup[query]
            return sorted([dict(h,score=float(s)) for h,s in zip(self.engine.hits,scores) if h["category"]==category],
                          key=lambda h:(-h["score"],identity(h)))[:top_k]
        predictions=[]
        fields=[]
        times=[]
        for i,q in enumerate(inputs,1):
            start=time.perf_counter()
            text,cat=q["question"],q["category"]
            hits=retry_empty(search,cat,text,search(cat,text,5),5)
            p=answer_ranked(text,hits,self.engine,self.structured,self.calculation)
            fields.append(candidates(text,hits,self.pipe.verify) if p["answer"] is None else [])
            predictions.append(p)
            times.append((time.perf_counter()-start)*1000)
            if i%30==0:
                print(f"Initial answer pass {i}/{len(inputs)}",flush=True)
        # Strict semantic reader only (balanced rejected). No gold values
        # or scores used to select the operating point in this run.
        if any(fields):
            passage_strings=sorted({c[k] for cs in fields for c in cs for k in ("passage","context")})
            qs=sorted({q["question"] for q,cs in zip(inputs,fields) if cs})
            pmat,qmat=self.embed.encode(passage_strings,qs)
            pm,qm=dict(zip(passage_strings,pmat)),dict(zip(qs,qmat))
            for i,(q,cs) in enumerate(zip(inputs,fields)):
                if not cs:
                    continue
                start=time.perf_counter()
                v=qm[q["question"]]
                scored=[]
                for c in cs:
                    a,b=float(v@pm[c["passage"]]),float(v@pm[c["context"]])
                    scored.append(dict(c,key_score=a,context_score=b,score=(a+b)/2))
                predictions[i]=predict(predictions[i],scored,POLICIES["strict"])
                times[i]+=(time.perf_counter()-start)*1000
        def stage(name,fn):
            for i,q in enumerate(inputs):
                if predictions[i]["answer"] is not None:
                    continue
                start=time.perf_counter()
                old=predictions[i]
                new=fn(q,old)
                predictions[i]=new
                times[i]+=(time.perf_counter()-start)*1000
            print("Fresh stage "+name,flush=True)
        stage("raster_points",lambda q,p:self.points.apply(q["question"],p))
        # Prior observations here are created in THIS run from original PDFs.
        labels=RasterLabelFallback(self.manifest,self.folder,list(self.points.observations.values()))
        stage("raster_labels",lambda q,p:labels.apply(q["question"],p))
        def checked(q,p,fn):
            c=fn(q["question"],p)
            issue=self.pipe.audit(q,p,c)
            if issue:
                raise RuntimeError("Claim audit: "+issue)
            return c
        stage("bilingual_slots",lambda q,p:checked(q,p,self.pipe.text))
        stage("compound_calculation",lambda q,p:checked(q,p,self.pipe.calc))
        def source(q,p,kind,expand):
            c=self.recovery.apply(q,p,kind,expand)
            issue=self.recovery.audit(q,p,c,kind,expand)
            if issue:
                raise RuntimeError("Source claim audit: "+issue)
            return c
        stage("source_field_search",lambda q,p:source(q,p,"verified_text_field",True))
        stage("scan_fixed_pages",lambda q,p:source(q,p,"verified_ocr_row",False))
        # Rejected global OCR search must not be reenabled via normalization.
        def normalized(q,p,transform):
            changed=transform(q["question"])
            if not changed or changed==q["question"]:
                return p
            t=dict(q,question=changed)
            out=[c for c in (source(t,p,"verified_text_field",True),
                              source(t,p,"verified_ocr_row",False)) if c["answer"] is not None]
            if len(out)!=1:
                return p
            c=out[0]
            return dict(c,review=dict(c["review"],original_question=q["question"],normalized_question=changed))
        stage("question_formatting",lambda q,p:normalized(q,p,formatting))
        stage("bounded_typo",lambda q,p:normalized(q,p,typo_variant))
        for q,p,t in zip(inputs,predictions,times):
            if len(p["hits"])>5 or len({identity(h) for h in p["hits"]})!=len(p["hits"]):
                raise RuntimeError("Invalid ranking")
            keys={identity(h) for h in p["hits"]}
            for h in p["hits"]+p["evidence"]:
                self.pipe.validate_hit(h,q["category"])
            if any(identity(e) not in keys for e in p["evidence"]) or bool(p["evidence"])!=(p["answer"] is not None):
                raise RuntimeError("Evidence invariant failed")
            # Not service latency: excludes batched embeddings and pre-index.
            p["latency_ms"]=round(t,2)
        return predictions
