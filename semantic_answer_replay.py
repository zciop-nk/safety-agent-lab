"""Re-run the accepted answer stack on validated, precomputed search results.

This is a DEV experiment. Rankings are replayed, answers are freshly computed.
The runtime receives only a question and retrieved chunks, never expected answers.
"""
import copy
import math
from unittest.mock import patch
from expanded_hybrid import identity
import reader


def validate_hits(hits,category,index):
    if not isinstance(hits,list) or len(hits)>5:
        raise RuntimeError("Invalid top5 ranking")
    output=[]
    seen=set()
    for h in hits:
        key=identity(h)
        if key in seen or key not in index:
            raise RuntimeError("Duplicate or unknown chunk identity")
        seen.add(key)
        actual=index[key]
        if h["category"]!=category or actual["category"]!=category:
            raise RuntimeError("Category mismatch")
        for field in ("sha256","processing_version","version","content","content_type","page","chunk_index"):
            if h.get(field)!=actual.get(field):
                raise RuntimeError("Chunk mismatch: "+field)
        import json
        if json.dumps(h.get("metadata"),sort_keys=True)!=json.dumps(actual.get("metadata"),sort_keys=True):
            raise RuntimeError("Chunk metadata mismatch")
        score=h.get("score")
        if not isinstance(score,(int,float)) or isinstance(score,bool) or not math.isfinite(score):
            raise RuntimeError("Invalid score")
        output.append(dict(copy.deepcopy(actual),score=score))
    return output


def answer_ranked(question,hits,engine,structured,calculation):
    hits=copy.deepcopy(hits)
    review={}
    with patch.object(reader,"read",reader.build_reader(reader.read)):
        value,hit,rank=engine.answer(question,hits,review)
    prediction={"answer":value,"evidence":[hit] if hit else [],"hits":hits,
                "answer_rank":rank,"search_audit":[],"review":review}
    prediction=structured.apply(question,prediction,"table")
    prediction=structured.apply(question,prediction,"chart")
    prediction=calculation.apply(question,prediction)
    # All returned citations must belong to the supplied ranking. Derived values
    # may annotate the evidence, but cannot introduce an unretrieved source.
    keys={identity(h) for h in hits}
    if any(identity(h) not in keys for h in prediction["evidence"]):
        raise RuntimeError("Answer cited an unretrieved chunk")
    return prediction
