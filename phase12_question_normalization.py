"""Conservative question formatting and one-edit task-term repair.

Only explicitly supported question endings and a unique known non-qualifier
task term; never change identifiers, numbers, months, negation or scope nouns.
"""
import re
from phase12_reasoning import BLOCK,ARITH
# Generic Korean question-ending forms; these are not field values.
ENDING=re.compile(r"(?:은|는|이|가)?\s*(?:얼마인가요|얼마입니까|몇\s*건인가요|몇\s*개인가요|몇\s*명인가요|무엇인가요|무엇입니까|알려\s*줘|알려\s*주세요)\s*[?？]?$")
# Bounded spelling normalization only for common task vocabulary, not subjects.
VOCAB=("검사","점검","주기","간격","기간","보존","보관","보고","신고","제출")

def formatting(q):
    q=" ".join(q.split())
    changed=ENDING.sub("",q).strip()
    return changed+"?" if changed and changed!=q else q

def one_edit(a,b):
    if a==b or abs(len(a)-len(b))>1:
        return False
    if len(a)==len(b):
        return sum(x!=y for x,y in zip(a,b))==1
    short,long=sorted((a,b),key=len)
    return any(long[:i]+long[i+1:]==short for i in range(len(long)))

def typo_variant(q):
    if BLOCK.search(q) or ARITH.search(q):
        return None
    # Whole two-syllable tokens only. No repair of a known token, number,
    # label, status, month, or subject. Ambiguous correction -> abstain.
    options=[]
    for m in re.finditer(r"(?<![가-힣A-Za-z0-9])[가-힣]{2}(?![가-힣A-Za-z0-9])",q):
        word=m[0]
        if word in VOCAB:
            continue
        candidates=[v for v in VOCAB if one_edit(word,v)]
        if len(candidates)==1:
            options.append(q[:m.start()]+candidates[0]+q[m.end():])
    return options[0] if len(options)==1 else None
