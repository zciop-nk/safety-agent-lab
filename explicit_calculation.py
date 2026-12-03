"""Explicit two-field arithmetic over retrieved, verified text evidence.

No answer labels, guessed operands, implicit totals, unit conversions, OCR
numbers or engineering/safety decisions. Only nonnegative integer counts.
"""
import re
from itertools import permutations

FIELD=re.compile(r"^([^:\n]{1,100}):\s*([0-9]{1,9})\s*(개|건|명|items?|people|reports?)?$",re.I)

def clean(s):
    return " ".join(s.casefold().split())

def pattern(s):
    return re.escape(clean(s)).replace(r"\ ",r"\s+")

def operation(question,left,right):
    a,b=pattern(left),pattern(right)
    q=clean(question).rstrip("?？").strip()
    forms=[
        ("add",a+r"(?:과|와)\s*"+b+r"(?:의)?\s*(?:합계|합)(?:은|는|이|가)?"),
        ("difference",a+r"(?:과|와)\s*"+b+r"(?:의)?\s*차이(?:는|가)?"),
        ("subtract",a+r"에서\s*"+b+r"(?:을|를)?\s*(?:뺀\s*(?:수|값)|빼면)(?:은|는|가)?"),
        ("subtract",a+r"(?:이|가)?\s*"+b+r"보다\s*몇\s*(?:개|건|명)?\s*더\s*많(?:은가요|나요|습니까|은지)"),
        ("add",r"(?:what is )?(?:the )?sum of "+a+r" and "+b),
        ("difference",r"(?:what is )?(?:the )?difference between "+a+r" and "+b),
        ("subtract",r"(?:what is )?"+a+r" minus "+b),
        ("add",a+r" plus "+b),
    ]
    matches=[op for op,regex in forms if re.fullmatch(regex,q)]
    return matches[0] if len(matches)==1 else None

def field_candidates(hits):
    groups={}
    for hit in hits:
        if hit.get("content_type")!="text":
            continue
        doc=hit["document_id"]
        group=groups.setdefault(doc,{"fields":{},"titles":set()})
        for line in hit["content"].splitlines():
            line=line.strip()
            match=FIELD.fullmatch(line)
            if match:
                field=clean(match[1])
                identity=(hit["page"],clean(line))
                group["fields"].setdefault(field,{}).setdefault(identity,
                    {"name":match[1].strip(),"value":int(match[2]),"unit":(match[3] or "").casefold(),
                     "line":line,"hit":hit})
            elif ":" not in line and 4<=len(line)<=100:
                group["titles"].add(clean(line.strip("[]")))
    return groups

def solve(question,hits,verify):
    groups=field_candidates(hits)
    results=[]
    for group in groups.values():
        q=clean(question)
        variants={q}
        for title in group["titles"]:
            for suffix in ("에서 ","의 "):
                if q.startswith(title+suffix):
                    variants.add(q[len(title+suffix):])
        fields=group["fields"]
        # A repeated field on separate pages is ambiguous even if numbers agree.
        for a,b in permutations(fields,2):
            if len(fields[a])!=1 or len(fields[b])!=1:
                continue
            left=next(iter(fields[a].values()))
            right=next(iter(fields[b].values()))
            if left["hit"]["page"]==right["hit"]["page"] or left["unit"]!=right["unit"]:
                continue
            ops={op for v in variants if (op:=operation(v,left["name"],right["name"]))}
            if len(ops)!=1:
                continue
            op=next(iter(ops))
            if not verify(left) or not verify(right):
                continue
            x,y=left["value"],right["value"]
            value=x+y if op=="add" else abs(x-y) if op=="difference" else x-y
            if value<0:
                continue
            unit=left["unit"]
            result=str(value)+(unit if unit in ("개","건","명","") else " "+unit)
            results.append({"answer":result,"evidence":[left["hit"],right["hit"]],
                "review":{"method":"explicit_count_calculation","derived":True,"operation":op,
                          "operands":[{k:o[k] for k in ("name","value","unit","line")}|
                                      {"document_id":o["hit"]["document_id"],"page":o["hit"]["page"]}
                                      for o in (left,right)],"value":value,"unit":unit}})
    return results[0] if len(results)==1 else None

class CalculationFallback:
    def __init__(self,manifest,folder):
        from structured_fallback import StructuredFallback
        self.docs=StructuredFallback(manifest,folder).docs
        self.pages={}

    def verify(self,operand):
        import pymupdf
        hit=operand["hit"]
        doc=self.docs[hit["document_id"]]
        if hit.get("sha256")!=doc[1] or hit.get("category")!=doc[2]:
            raise RuntimeError("Evidence identity mismatch")
        key=(hit["document_id"],hit["page"])
        if key not in self.pages:
            with pymupdf.open(doc[0]) as pdf:
                if not 1<=hit["page"]<=len(pdf):
                    raise RuntimeError("Invalid page")
                self.pages[key]=[clean(line) for line in pdf[hit["page"]-1].get_text().splitlines()]
        return self.pages[key].count(clean(operand["line"]))==1

    def apply(self,question,prediction):
        if prediction["answer"] is not None:
            return prediction
        candidate=solve(question,prediction["hits"],self.verify)
        if candidate is None:
            return prediction
        ranks=[i for i,h in enumerate(prediction["hits"],1) if h in candidate["evidence"]]
        return dict(prediction,**candidate,answer_rank=min(ranks))
