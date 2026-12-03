"""Conservative bilingual field slots and two-field arithmetic for DEV.

A small explicit lexicon, not a trained NLI or general translation model.
No question IDs, expected answers, generator data or per-question exceptions.
"""
import re
from collections import defaultdict
import reader
from semantic_field_reader import periods
from explicit_calculation import field_candidates,clean,operation

# Common document vocabulary; qualifiers are kept distinct.
ALIASES={
 "near_miss":r"near[\s-]*miss(?:es)?|아차\s*사고|사고\s*직전\s*상황",
 "incident":r"incidents?|accidents?|사고",
 "harness":r"harness(?:es)?|추락\s*방지용\s*안전대|안전대",
 "inspection":r"inspections?|inspect(?:ed|ion)?|checks?|검사|점검|확인",
 "interval":r"intervals?|주기|간격|며칠마다",
 "training":r"training|교육",
 "record":r"records?|기록",
 "retention":r"retention|retained|retain|보존|보관|남겨\s*두",
 "platform":r"platforms?|작업\s*발판|발판",
 "test":r"tests?|시험|실험용",
 "maximum":r"maximum|max|최대|상한",
 "load":r"loads?|하중|무게",
 "report":r"reports?|보고|신고",
 "correction":r"corrective\s+action|개선\s*(?:조치|action)|시정\s*조치",
 "submit":r"submission|submit(?:ted)?|제출",
 "due":r"due\s*date|due|deadline|예정일|예정\s*날|하기로\s*한\s*날|기한|마감",
 "goggles":r"protective\s*goggles|goggles|눈\s*보호용\s*장비|보안경",
 "required":r"required|requirement|필요|요구",
 "actual":r"actual|실제|실물|실재",
 "pending":r"pending|incomplete|미완료|미처리",
 "completed":r"completed?|완료",
 "planned":r"planned|scheduled|예정",
 "document_code":r"document\s*(?:id|code|number)|문서\s*번호",
 "record_code":r"record\s*code",
 "record_id":r"record\s*id",
 "code":r"codes?|코드",
 "zone":r"zones?|구역",
 "owner":r"owner|소유자|담당자",
 "review":r"review|검토",
 "date":r"date|기록일",
 "scan":r"scans?|스캔",
 "rotation":r"rotated|rotation|회전",
 "low_resolution":r"low[\s-]*resolution|저해상도",
 "equipment":r"equipment|장비",
 "label":r"labels?|라벨",
 "inventory":r"warehouse\s+inventory|inventory|창고\s*재고|재고",
 "receipt":r"received|receipts?|입고",
 "return":r"returned|returns?|반납",
 "observations":r"observations?|관측",
 "weekone":r"week\s*(?:one|1)|1\s*주차",
 "weektwo":r"week\s*(?:two|2)|2\s*주차",
 "people":r"people|persons?|인원",
}
# Longer/more specific phrases first; do not match inside English words.
ORDER=["near_miss","incident","document_code","record_code","record_id","correction","due","goggles","pending","completed",
       "inventory","receipt","return","weekone","weektwo","low_resolution","harness","inspection","interval","training",
       "record","retention","platform","test","maximum","load","report","submit","required","actual","planned","code",
       "zone","owner","review","date","scan","rotation","equipment","label","observations","people"]
STOP=set(reader.STOPWORDS)|set("""what when where who how many much long is are was were does do the a an of in on
for to and or has have be been please tell me according to from per at it its as by
quantity count counts number items item period days day value total duration
모의 보고서 점검표 결과 기간 건수 수량 개 건 명 일 값 몇 며칠 며칠간 얼마 언제 무엇
인가요 인가 은 는 이 가 을 를 의 에 에서 으로 로 와 과 도 알려줘 알려주세요 있나요 있나
하나요 하나요 두나요 두나 표시된 표시 결과 자료""".split())
# Explicitly unsupported high-consequence and missing-field requests.
BLOCK=re.compile(r"법정|법률|승인|허용|안전한가|사용해도|전화번호|주소|제조사|삭제한|실제\s*완료일|원인|"
                 r"\b(?:legal|approve|authorized|manufacturer|phone|address|cause|why|deleted|actual completion)\b",re.I)
ARITH=re.compile(r"합계|합산|차이|더\s*많|더\s*적|뺀|\b(?:sum|difference|minus|plus|across both|remain after|how many more)\b",re.I)
FIELD=re.compile(r"^\s*([^:\n]{1,100}):\s*(.{1,100})\s*$")

def terms(text):
    s=text.casefold()
    s=re.sub(r"(?:얼마인가요|얼마인가|얼마입니까|얼마예요|무엇인가요|무엇입니까|알려\s*주세요|알려\s*줘)\s*[?？.!]*$"," ",s)
    # Periods are checked separately, including cross-language month names.
    s=re.sub(r"(?<!\d)(?:1[0-2]|[1-9])\s*월|(?<!\d)[1-4]\s*분기|\bq[1-4]\b"," ",s,flags=re.I)
    for m in "january february march april may june july august september october november december".split():
        s=re.sub(r"\b(?:"+m+"|"+m[:3]+r")\b"," ",s,flags=re.I)
    # Single pass so an already normalized concept cannot be rewritten.
    pattern="|".join("(?P<"+name+">(?<![a-z])(?:"+ALIASES[name]+")(?![a-z]))" for name in ORDER)
    s=re.sub(pattern,lambda m:" §"+m.lastgroup.replace("_","0")+"§ ",s,flags=re.I)
    # Protect canonical words from the Reader's Korean particle trimming.
    vals=[]
    for v in re.findall(r"§[a-z0-9]+§|[^\W_]+",s):
        if v.startswith("§"):
            vals.append(v[1:-1])
        else:
            vals.extend(reader.tokens(v))
    return {v for v in vals if v and v not in STOP}

def slot_match(question,key,title=""):
    if BLOCK.search(question) or ARITH.search(question):
        return False
    q,k,t=terms(question),terms(key),terms(title)
    if not q or not k or not k<=q or not q<=k|t:
        return False
    if periods(question)!=periods(key):
        return False
    # Require the field itself, not just a document title; distinguish qualifiers.
    qualifiers={"required","actual","pending","completed","planned","maximum","test","near0miss","incident","due","record0id","record0code","document0code"}
    if (q&qualifiers)!=(k&qualifiers):
        return False
    return True

def simple_value(value):
    from datetime import date
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        try:
            date.fromisoformat(value)
            return True
        except ValueError:
            return False
    # Explicit original codes, counts, duration, load, or a short label/name.
    return bool(re.fullmatch(r"[A-Za-z]{1,8}-[0-9]{1,12}|[0-9]{1,9}(?:\.[0-9]{1,3})?\s*(?:개|건|명|일|kg|g|days?|hours?|items?|reports?|people)?",value,re.I)
                or re.fullmatch(r"[가-힣A-Za-z][가-힣A-Za-z ]{0,55}(?:\s*\([A-Za-z0-9 -]{1,25}\))?",value))

def text_facts(hits,verify):
    out=[];seen=set()
    for rank,h in enumerate(hits,1):
        if h["content_type"]!="text":
            continue
        lines=[s.strip() for s in h["content"].splitlines() if s.strip()]
        titles=[s for s in lines if ":" not in s and len(s)<=100]
        for line in lines:
            m=FIELD.fullmatch(line)
            if not m:
                continue
            key,value=m[1].strip(),m[2].strip()
            if not simple_value(value) or not verify(h,line):
                continue
            ident=(h["document_id"],h["page"],key.casefold(),value)
            if ident in seen:
                continue
            seen.add(ident)
            out.append({"key":key,"value":value,"line":line,"title":" ".join(titles[-2:]),"hit":h,"rank":rank})
    return out

def pick_fact(question,facts):
    selected=[f for f in facts if slot_match(question,f["key"],f.get("title",""))]
    return selected[0] if len(selected)==1 else None

def apply_fact(question,p,facts,method):
    if p["answer"] is not None:
        return p
    f=pick_fact(question,facts)
    if not f:
        return p
    return dict(p,answer=f["value"],evidence=[f["hit"]],answer_rank=f["rank"],
                review={"method":method,"source_line":f["line"],"source_key":f["key"],
                        "scope_terms":sorted(terms(question)),"source_title":f.get("title",""),
                        "verification":f.get("verification",{}),"semantic_entailment_verified":False})

def expanded_operation(question,a,b,complete_two_pages):
    # Existing exact grammar first.
    old=operation(question,a,b)
    if old:
        return old
    q=clean(question)
    if BLOCK.search(q):
        return None
    ta,tb,tq=terms(a),terms(b),terms(q)
    common=ta&tb
    onlya,onlyb=ta-tb,tb-ta
    if not ta or not tb or ta==tb:
        return None
    # Explicit shared-measure phrasing, e.g. "Zone A와 Zone B 관측 합계".
    if re.search(r"합계|합산|\b(?:sum|plus)\b",q) and onlya and onlyb and onlya|onlyb<=tq and common<=tq:
        residual=tq-(ta|tb|{"합계","합산","sum","plus"})
        if not residual:
            return "add"
    if re.search(r"차이|\bdifference\b",q) and onlya and onlyb and onlya|onlyb<=tq and common<=tq:
        residual=tq-(ta|tb|{"차이","difference","between"})
        if not residual:
            return "difference"
    # For ordered subtraction, compare the actual clauses separately.
    match=re.fullmatch(r"(.+?)(?:이|가)?\s+(.+?)보다\s*몇\s*(?:개|건|명)?\s*더\s*많(?:은가요|나요|습니까|은지)\??",q)
    if match and ta<=terms(match[1]) and tb<=terms(match[2]):
        return "subtract"
    # "Across both" and relative week questions need the complete two-page
    # source and two distinct period fields with the same measure.
    if complete_two_pages and common and onlya=={"weekone"} and onlyb=={"weektwo"}:
        if re.fullmatch(r"how many .+ across both weeks\??",q) and common<=tq:
            return "add"
    if complete_two_pages and common and onlya=={"weektwo"} and onlyb=={"weekone"}:
        if re.fullmatch(r"how many more .+ in week two\??",q) and common<=tq:
            return "subtract"
    if complete_two_pages and common and {frozenset(onlya),frozenset(onlyb)}=={frozenset({"receipt"}),frozenset({"return"})}:
        match=re.fullmatch(r"how many (.+?) are counted in (.+?) plus (.+?)\??",q)
        if match and terms(match[1])==common and {frozenset(terms(match[2])),frozenset(terms(match[3]))}=={frozenset(onlya),frozenset(onlyb)}:
            return "add"
    if complete_two_pages and common and onlya=={"receipt"} and onlyb=={"return"}:
        if re.fullmatch(r"how many .+ remain after returns\??",q) and ta|tb<=tq|{"return"}:
            return "subtract"
    return None

def calculate(question,p,verify,complete):
    if p["answer"] is not None or not ARITH.search(question):
        return p
    from itertools import permutations
    found={}
    for doc,group in field_candidates(p["hits"]).items():
        fields=group["fields"]
        for a,b in permutations(fields,2):
            if len(fields[a])!=1 or len(fields[b])!=1:
                continue
            left,right=next(iter(fields[a].values())),next(iter(fields[b].values()))
            if left["hit"]["page"]==right["hit"]["page"] or left["unit"]!=right["unit"]:
                continue
            variants={clean(question)}
            for title in group["titles"]:
                for suffix in ("에서 ","의 "):
                    if clean(question).startswith(title+suffix):
                        variants.add(clean(question)[len(title+suffix):])
            ops={op for v in variants if (op:=expanded_operation(v,left["name"],right["name"],complete(doc,left,right)))}
            if len(ops)!=1 or not verify(left["hit"],left["line"]) or not verify(right["hit"],right["line"]):
                continue
            op=next(iter(ops));x,y=left["value"],right["value"]
            val=x+y if op=="add" else abs(x-y) if op=="difference" else x-y
            if val<0:
                continue
            unit=left["unit"]
            identity=(doc,op,tuple(sorted((a,b))) if op!="subtract" else (a,b),val,unit)
            answer=str(val)+(unit if unit in ("개","건","명","") else " "+unit)
            evidence=[left["hit"],right["hit"]]
            found[identity]=dict(p,answer=answer,evidence=evidence,
                answer_rank=min(i for i,h in enumerate(p["hits"],1) if h in evidence),
                review={"method":"expanded_explicit_calculation","derived":True,"operation":op,
                        "operands":[{"name":o["name"],"value":o["value"],"unit":o["unit"],"line":o["line"],
                                     "document_id":doc,"page":o["hit"]["page"]} for o in (left,right)],"value":val,"unit":unit})
    return next(iter(found.values())) if len(found)==1 else p
