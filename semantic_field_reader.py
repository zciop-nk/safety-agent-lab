"""Experimental semantic field matching for explicit text-layer facts.

E5 scores are ranking signals, not entailment probabilities. No generated
answers, OCR recovery, arbitrary arithmetic, or safety authorization.
"""
import re
from collections import Counter
from expanded_hybrid import identity

# General field categories, not fixture answer values or document IDs.
INTENTS={
    "required_quantity":r"\brequired\b|필요\s*수량|요구\s*수량",
    "actual_quantity":r"\bactual\b|실제\s*수량|실물|실재\s*수량",
    "duration":r"\b(?:interval|retention|duration|retained)\b|주기|간격|보존|보관\s*기간|며칠|몇\s*일",
    "due_date":r"\b(?:due|deadline|scheduled)\b|예정일|예정\s*날|기한|마감|제출\s*예정",
    "load":r"\bload\b|하중|시험\s*무게",
    "count":r"\b(?:count|counts|how many|quantity|reports)\b|건수|수량|몇\s*건|몇\s*개",
}
EXCLUDED=re.compile(r"법정|법률|승인|허용|안전한가|실제\s*완료일|전화번호|제조사|담당자|원인|\b(?:legal|approve|authorized|manufacturer|phone|address|cause|why|actual completion)\b",re.I)
ARITHMETIC=re.compile(r"합계|합산|차이|더\s*많|더\s*적|뺀|\b(?:sum|difference|minus|plus|across both|remain after|how many more)\b",re.I)
FIELD=re.compile(r"^([^:\n]{3,100}):\s*(.{1,80})$")
MONTHS="january february march april may june july august september october november december".split()

def intent(text):
    for kind,regex in INTENTS.items():
        if re.search(regex,text,re.I):
            return kind
    return None

def periods(text):
    result=set()
    for i,m in enumerate(MONTHS,1):
        if re.search(r"\b(?:"+m+"|"+m[:3]+r")\b",text,re.I):
            result.add(("month",i))
    result.update(("month",int(m)) for m in re.findall(r"(?<!\d)(1[0-2]|[1-9])\s*월",text))
    result.update(("quarter",int(m)) for m in re.findall(r"(?<!\d)([1-4])\s*분기|(?!)",text))
    result.update(("quarter",int(m)) for m in re.findall(r"\bQ([1-4])\b",text,re.I))
    return result

def compatible_value(kind,value):
    if kind=="due_date":
        from datetime import date
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
            return False
        try:
            date.fromisoformat(value)
        except ValueError:
            return False
        return True
    if kind=="duration":
        return bool(re.fullmatch(r"\d{1,8}\s*(?:일|days?|시간|hours?|개월|months?|주|weeks?)",value,re.I))
    if kind=="load":
        return bool(re.fullmatch(r"\d{1,8}(?:\.\d{1,3})?\s*(?:kg|g|N|kN)",value,re.I))
    return bool(re.fullmatch(r"\d{1,9}\s*(?:개|건|명|items?|reports?|people)?",value,re.I))

def eligible(question):
    return bool(intent(question) and not EXCLUDED.search(question) and not ARITHMETIC.search(question))

def candidates(question,hits,verify):
    if not eligible(question):
        return []
    kind=intent(question)
    requested=periods(question)
    seen=set()
    out=[]
    for rank,hit in enumerate(hits,1):
        if hit["content_type"]!="text":
            continue
        lines=[line.strip() for line in hit["content"].splitlines() if line.strip()]
        # A title may add context, but no answer values are embedded.
        titles=[line for line in lines if ":" not in line and not re.search(r"\d",line)
                and not line.startswith("SYNTHETIC") and len(line)<=100]
        for line in lines:
            m=FIELD.fullmatch(line)
            if not m:
                continue
            key,value=m[1].strip(),m[2].strip()
            if intent(key)!=kind or not compatible_value(kind,value):
                continue
            # Explicitly requested periods must match the field, not merely the page.
            if requested!=periods(key):
                continue
            if not verify(hit,line):
                continue
            ident=(hit["document_id"],hit["page"],key.casefold(),value)
            if ident in seen:
                continue
            seen.add(ident)
            out.append({"key":key,"value":value,"line":line,"hit":hit,"rank":rank,
                        "passage":key,"context":" | ".join(titles[-2:]+[key])})
    return out

# Predeclared operating points. These are experimental cosine cutoffs, not calibrated probabilities.
POLICIES={
    "strict":{"minimum":.86,"context_minimum":.86,"margin":.035},
    "balanced":{"minimum":.82,"context_minimum":.84,"margin":.025},
}

def select(scored,policy):
    if not scored:
        return None
    ordered=sorted(scored,key=lambda s:(-s["score"],s["rank"],s["key"]))
    best=ordered[0]
    if best["key_score"]<policy["minimum"] or best["context_score"]<policy["context_minimum"]:
        return None
    # Compare distinct original facts. No single-field case is called high confidence.
    margin=best["score"]-ordered[1]["score"] if len(ordered)>1 else None
    if margin is not None and margin<policy["margin"]:
        return None
    return best,margin

def predict(original,scored,policy):
    if original["answer"] is not None:
        return original
    picked=select(scored,policy)
    if picked is None:
        return original
    best,margin=picked
    return dict(original,answer=best["value"],evidence=[best["hit"]],answer_rank=best["rank"],
                review={"method":"semantic_field_candidate","source_line":best["line"],
                        "source_key":best["key"],"key_similarity":best["key_score"],
                        "context_similarity":best["context_score"],"margin":margin,
                        "candidate_count":len(scored),"policy":dict(policy),
                        "semantic_entailment_verified":False})
