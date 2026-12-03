"""Author-controlled synthetic challenge, separate families/layouts from DEV.

Not a blind holdout. Questions and source facts are authored together.
The evaluator never supplies these labels to the retrieval/answer engine.
"""
import hashlib
import io
import json
import re
from collections import Counter
from pathlib import Path
import pymupdf
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"data"/"phase3-challenge-v1"
COUNTS={"multilingual":30,"text":10,"table":15,"chart":15,"ocr":20,"complex":15,"abstention":15}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write(path,obj):
    with path.open("x",encoding="utf-8") as f:
        json.dump(obj,f,ensure_ascii=False,indent=2)
        f.write("\n")

def put(page,x,y,s,size=14):
    if x+pymupdf.get_text_length(s,fontname="korea",fontsize=size)>page.rect.width-15:
        raise ValueError("Text overflow: "+s)
    page.insert_text((x,y),s,fontname="korea",fontsize=size)
    return [x,y-size*1.4,min(page.rect.width-1,x+pymupdf.get_text_length(s,fontname="korea",fontsize=size)+4),y+size*.45]

def sheet(pdf,title,sub="FICTIONAL RECORD / 실제 현장 기준 아님"):
    p=pdf.new_page(width=680,height=760)
    p.draw_rect(pymupdf.Rect(22,22,658,70),fill=(.94,.96,.97),color=None)
    put(p,38,50,title,18)
    put(p,38,91,sub,10)
    return p

# Each multilingual family contains five DISTINCT facts, not five paraphrases
# of the same answer. Layout has section labels and distractor fields.
MULTI=[
 ("fall","Harness archive / 안전대 기록",[
  ("Harness inspection interval","21 days","안전대 점검 간격은?","ko"),
  ("Harness actual quantity","46","안전대 실제 수량은?","ko"),
  ("Harness required quantity","51","Harness 필요 수량은?","mixed"),
  ("Harness record retention","64 days","안전대 기록 보존 기간은?","ko"),
  ("Review due date","2027-09-18","What is the review due date in the Harness archive?","en")]),
 ("management","교육 이력 묶음",[
  ("교육 기록 보존 기간","83일","How long are training records retained?","en"),
  ("교육 예정 인원","42명","교육 이력 묶음의 교육 예정 인원은?","ko"),
  ("교육 완료 인원","38명","교육 이력 묶음의 교육 completed 인원은?","mixed"),
  ("문서번호","TR-672","교육 이력 묶음의 문서번호는?","ko"),
  ("개선 조치 제출 예정일","2027-08-16","교육 이력 묶음의 corrective action submission due date는?","mixed")]),
 ("equipment","Platform trial archive",[
  ("Platform maximum test load","284 kg","실험용 작업발판 최대 시험 하중은?","ko"),
  ("Platform actual quantity","13","Platform 실제 quantity는?","mixed"),
  ("Platform required quantity","18","발판 필요 수량은?","ko"),
  ("Platform inspection interval","26 days","What is the platform inspection interval?","en"),
  ("Record code","PL-613","What is the Record code?","en")]),
 ("accidents","Reporting register / 신고 대장",[
  ("Near miss reports in February","23","2월 아차사고 보고 건수는?","ko"),
  ("Near miss reports in March","34","March near miss 보고 수량은?","mixed"),
  ("Incident reports in February","11","How many incident reports in February?","en"),
  ("Incident reports in March","16","3월 사고 보고 건수는?","ko"),
  ("Record ID","RE-591","Record ID는?","mixed")]),
 ("management","Corrective action ledger",[
  ("Corrective action submission due date","2027-11-21","Corrective action ledger의 개선 조치 제출 예정일은?","mixed"),
  ("Pending items","12","How many Pending items in the Corrective action ledger?","en"),
  ("Completed items","27","Corrective action ledger의 완료 수량은?","mixed"),
  ("Owner","Team Maple","Who is the owner in the Corrective action ledger?","en"),
  ("Record code","CA-761","Corrective action ledger의 Record code는?","mixed")]),
 ("equipment","보안경 보관 기록",[
  ("보안경 실제 수량","58개","What is the actual quantity of protective goggles?","en"),
  ("보안경 필요 수량","62개","Goggles required quantity는?","mixed"),
  ("구역","N-18","보안경 보관 기록의 구역은?","ko"),
  ("문서번호","GG-382","문서번호는?","ko"),
  ("점검 예정일","2027-10-13","점검 예정일은?","ko")])
]
TEXT=[
 ("management","Archive handover",["The archive reference is AX-903.","The retained paper copies number 16."],
  [("What is the archive reference?","AX-903","en"),("How many retained paper copies?","16","en")]),
 ("fall","모의 통로 확인 기록",["통로 표시 폭은 137 cm로 기록했다.","해당 기록 구역은 P-32이다."],
  [("통로 표시 폭은?","137 cm","ko"),("모의 통로 확인 기록의 기록 구역은?","P-32","ko")]),
 ("equipment","Trial component note",["The serial reference is MC-408.","The recorded component mass is 32 kg."],
  [("Serial reference는?","MC-408","mixed"),("What is the recorded component mass?","32 kg","en")]),
 ("accidents","모의 신고 이관 기록",["이관된 신고 수는 29건이다.","이관 기록일은 2027-06-25이다."],
  [("이관된 신고 수는?","29건","ko"),("이관 기록일은?","2027-06-25","ko")]),
 ("management","Review memo",["The review team is Team Birch.","The review reference is RV-289."],
  [("Who is the review team?","Team Birch","en"),("What is the review reference?","RV-289","en")])
]
TABLE=[
 ("equipment","Fixture counts",["Fixture","Expected","Counted"],[["Hook","31","28"],["Clamp","42","39"],["Cover","19","17"]],
  [("What is the Counted value of Hook?",1,2,"en"),("Clamp Expected 수량은?",2,1,"mixed"),("What is the Counted value of Cover?",3,2,"en")]),
 ("fall","모의 치수 기록",["대상","너비 (cm)","높이 (cm)"],[["P1","122","143"],["P2","156","172"],["P3","109","164"]],
  [("P1 너비는?",1,1,"ko"),("P2 높이는?",2,2,"ko"),("P3 너비는?",3,1,"ko")]),
 ("management","Archive register",["Batch","Retention (days)","Copies"],[["R1","61","9"],["R2","72","15"],["R3","93","21"]],
  [("R1 Retention은?",1,1,"mixed"),("How many Copies in R2?",2,2,"en"),("R3 Retention은?",3,1,"mixed")]),
 ("accidents","모의 구역 신고",["구역","신고 수","검토 수"],[["동관","32","26"],["서관","21","17"],["남관","14","11"]],
  [("동관 신고 수는?",1,1,"ko"),("서관 검토 수는?",2,2,"ko"),("남관 신고 수는?",3,1,"ko")]),
 ("equipment","Test lot records",["Lot","Test load (kg)","Recorded units"],[["L7","214","8"],["L8","306","13"],["L9","187","6"]],
  [("What is the Test load of L7?",1,1,"en"),("L8 Recorded units는?",2,2,"mixed"),("What is the Test load of L9?",3,1,"en")])
]
CHART=[
 ("accidents","모의 이관 신고 (건)",["4월","7월","11월"],[8,18,12],False,False),
 ("management","Archive review counts (count)",["Feb","May","Nov"],[17,23,11],False,False),
 ("equipment","모의 부품 확인 (건)",["2월","6월","10월"],[26,14,21],True,False),
 ("accidents","Mock transfer counts (count)",["Jan","Jun","Oct"],[7,19,13],True,False),
 ("fall","모의 통로 신고 (건)",["1월","5월","12월"],[9,16,22],False,True)
]
SCAN=[
 ("management","모의 보존 점검표",["문서번호: DS-728","구역: M-27","완료: 31건","미완료: 6건"],
  [("모의 보존 점검표의 문서번호는?","DS-728","ko"),("모의 보존 점검표의 구역은?","M-27","ko"),("모의 보존 점검표의 완료 수량은?","31건","ko"),("모의 보존 점검표의 미완료 수량은?","6건","ko")],180,0,False),
 ("equipment","모의 배치 라벨",["J: 고정부 (Anchor)","K: 커버 (Cover)","L: 표시창 (Window)","M: 손잡이 (Handle)"],
  [("모의 배치 라벨에서 J는?","고정부 (Anchor)","ko"),("모의 배치 라벨에서 K는?","커버 (Cover)","ko"),("모의 배치 라벨에서 L은?","표시창 (Window)","ko"),("모의 배치 라벨에서 M은?","손잡이 (Handle)","ko")],220,0,True),
 ("management","Mock archive card",["Record code: AR-586","Review due date: 2027-12-17","Owner: Team Pine","Pending items: 14"],
  [("What is the Record code in the Mock archive card?","AR-586","en"),("What is the Review due date in the Mock archive card?","2027-12-17","en"),("Who is the owner in the Mock archive card?","Team Pine","en"),("How many Pending items in the Mock archive card?","14","en")],120,0,False),
 ("fall","모의 방향 전환 점검",["발판 코드: PT-78","구역: V-18","점검 완료: 23건","점검 예정일: 2027-07-29"],
  [("발판 코드는?","PT-78","ko"),("모의 방향 전환 점검의 구역은?","V-18","ko"),("점검 완료 수량은?","23건","ko"),("점검 예정일은?","2027-07-29","ko")],200,270,False),
 ("accidents","모의 축소 신고 기록",["Record ID: AC-784","사고 건수: 12건","Near miss 건수: 28건","기록일: 2027-04-18"],
  [("모의 축소 신고 기록의 Record ID는?","AC-784","mixed"),("모의 축소 신고 기록의 사고 건수는?","12건","ko"),("모의 축소 신고 기록의 Near miss 건수는?","28건","mixed"),("모의 축소 신고 기록의 기록일은?","2027-04-18","ko")],90,0,False)
]
COMPLEX=[
 ("equipment","모의 재고 이관",["창고 재고: 43개","대여 수량: 17개","반납 수량: 9개"],
  [("창고 재고와 대여 수량의 합은?","60개",(1,2),"ko"),("재고가 대여 수량보다 몇 개 더 많은가요?","26개",(1,2),"ko"),("반납 수량은?","9개",(3,),"ko")]),
 ("management","모의 교육 현황",["예정 인원: 57명","완료 인원: 49명","추가 인원: 6명"],
  [("예정 인원에서 완료 인원을 뺀 수는?","8명",(1,2),"ko"),("완료 인원과 추가 인원의 합은?","55명",(2,3),"ko"),("추가 인원은?","6명",(3,),"ko")]),
 ("accidents","Transfer weekly record",["Week one reports: 22","Week two reports: 35","Week three reports: 18"],
  [("What is the sum of Week one reports and Week two reports?","57",(1,2),"en"),("How many more reports in week two than week one?","13",(1,2),"en"),("How many Week three reports?","18",(3,),"en")]),
 ("fall","Observation log",["Zone R observations: 19","Zone S observations: 27","Zone T observations: 13"],
  [("Zone R와 Zone S 관측 합계는?","46",(1,2),"mixed"),("Zone S와 Zone T 관측 차이는?","14",(2,3),"mixed"),("Zone T observations는?","13",(3,),"mixed")]),
 ("equipment","Clamp transfer book",["Received clamps: 68","Returned clamps: 24","Damaged clamps: 5"],
  [("How many received clamps remain after returns?","44",(1,2),"en"),("What is the sum of Returned clamps and Damaged clamps?","29",(2,3),"en"),("How many Damaged clamps?","5",(3,),"en")])
]
ABSENT=[
 ("fall","What is the harness manufacturer's phone number?","en"),
 ("fall","실제 현장 사용을 승인해도 되나요?","ko"),
 ("fall","Zone U observations는?","mixed"),
 ("equipment","What is the Required quantity of Helmet?","en"),
 ("equipment","모의 배치 라벨에서 Z는?","ko"),
 ("equipment","Platform 허용 법정 하중은?","mixed"),
 ("equipment","Who manufactured the clamps?","en"),
 ("management","교육 기록을 삭제한 사람의 이름은?","ko"),
 ("management","개선 조치 실제 완료일은?","ko"),
 ("management","What is the inspector's home address?","en"),
 ("management","북관 미완료 수량은?","ko"),
 ("accidents","How many near miss reports in August?","en"),
 ("accidents","4분기 모의 이관 신고 건수는?","ko"),
 ("accidents","What caused the reports in week two?","en"),
 ("accidents","신고자 전화번호는?","ko")
]

def generate(out=OUT):
    if out.exists():
        raise RuntimeError("Challenge output exists; never overwrite")
    out.mkdir(parents=True)
    (out/"pdfs").mkdir()
    manifest=[];questions=[];regions={}
    def save_doc(doc,cat,kind,pdf):
        path=out/"pdfs"/(doc+".pdf")
        pdf.set_metadata({"subject":"FICTIONAL PHASE3 CHALLENGE","creator":"phase3-author-controlled-v1"})
        pdf.save(path,no_new_id=True,garbage=3,deflate=True)
        manifest.append({"document_id":doc,"category":cat,"pdf_type":kind,"language":"mixed",
                         "file":"pdfs/"+path.name,"sha256":sha(path),"pages":len(pdf)})
    def add(group,cat,q,answer,lang,evidence):
        key="CH"+str(len(questions)+1).zfill(3)
        questions.append({"question_id":key,"group":group,"category":cat,"question":q,"language":lang,
                          "challenge":"new_layout_and_source_family","answerable":answer is not None,
                          "expected_answer":answer,"expected_evidence":evidence})
    def ev(doc,page,bbox):
        return {"document_id":doc,"page":page,"bbox":[round(float(v),3) for v in bbox]}
    for i,(cat,title,fields) in enumerate(MULTI,1):
        doc=f"CHM{i:02}"
        with pymupdf.open() as pdf:
            p=sheet(pdf,title)
            for j,(k,v,q,lang) in enumerate(fields):
                y=147+j*100
                p.draw_line((40,y+24),(640,y+24),color=(.82,.85,.87),width=.5)
                box=put(p,52,y,k+": "+v,14)
                add("multilingual",cat,q,v,lang,[ev(doc,1,box)])
            save_doc(doc,cat,"text",pdf)
    for i,(cat,title,lines,qs) in enumerate(TEXT,1):
        doc=f"CHT{i:02}"
        with pymupdf.open() as pdf:
            p=sheet(pdf,title)
            for j,(line,(q,v,lang)) in enumerate(zip(lines,qs)):
                box=put(p,45,180+j*115,line,15)
                add("text",cat,q,v,lang,[ev(doc,1,box)])
            save_doc(doc,cat,"text",pdf)
    for i,(cat,title,header,rows,qs) in enumerate(TABLE,1):
        doc=f"CHB{i:02}"
        with pymupdf.open() as pdf:
            p=sheet(pdf,title)
            cells={};xs=(50,240,435,630)
            for row_i,row in enumerate([header]+rows):
                for col,s in enumerate(row):
                    y=160+row_i*51
                    rect=pymupdf.Rect(xs[col],y,xs[col+1],y+51)
                    p.draw_rect(rect,color=(.3,.35,.4),fill=(.88,.91,.94) if row_i==0 else None)
                    put(p,xs[col]+12,y+30,s,13)
                    cells[(row_i,col)]=list(rect)
            for q,row,col,lang in qs:
                value=rows[row-1][col]
                unit=re.search(r"\((cm|kg|days)\)$",header[col])
                if unit:
                    value+=" "+unit[1]
                add("table",cat,q,value,lang,[ev(doc,1,cells[(row,col)])])
            save_doc(doc,cat,"table",pdf)
    for i,(cat,title,labels,values,raster,grouped) in enumerate(CHART,1):
        doc=f"CHC{i:02}"
        with pymupdf.open() as pdf,pymupdf.open() as scratch:
            p=sheet(scratch if raster else pdf,title)
            # Different chart dimensions, non-consecutive periods; one two-series chart.
            base,scale=525,12
            p.draw_line((100,165),(100,base),color=(0,0,0),width=1)
            p.draw_line((100,base),(630,base),color=(0,0,0),width=1)
            for tick in (0,10,20,30):
                put(p,56,base-tick*scale+4,str(tick),12)
            boxes=[]
            for j,(label,value) in enumerate(zip(labels,values)):
                x=155+j*160
                b=pymupdf.Rect(x,base-value*scale,x+(45 if grouped else 72),base)
                p.draw_rect(b,color=None,fill=(.23,.40,.68))
                if grouped:
                    p.draw_rect(pymupdf.Rect(x+52,base-(value-3)*scale,x+97,base),color=None,fill=(.75,.39,.18))
                put(p,x,base+28,label,14)
                boxes.append(list(b))
            if grouped:
                put(p,135,135,"Blue: confirmed / Orange: provisional",12)
            if raster:
                pix=p.get_pixmap(dpi=170)
                dest=sheet(pdf,title)
                target=pymupdf.Rect(30,115,650,730)
                dest.insert_image(target,stream=pix.tobytes("png"),keep_proportion=False)
                boxes=[[target.x0+x0/680*target.width,target.y0+y0/760*target.height,
                        target.x0+x1/680*target.width,target.y0+y1/760*target.height] for x0,y0,x1,y1 in boxes]
            subject=title.replace(" (건)","").replace(" (count)","")
            for label,value,box in zip(labels,values,boxes):
                lang="ko" if label.endswith("월") else "en"
                q=(f"{label} {subject} 건수는?" if lang=="ko" else f"How many {subject} in {label}?")
                if grouped:
                    q=f"{label} {subject} 파란색 confirmed 건수는?"
                    lang="mixed"
                add("chart",cat,q,str(value),lang,[ev(doc,1,box)])
            save_doc(doc,cat,"chart",pdf)
    for i,(cat,title,lines,qs,dpi,rotation,partial) in enumerate(SCAN,1):
        doc=f"CHO{i:02}"
        with pymupdf.open() as pdf,pymupdf.open() as scratch:
            p=sheet(scratch,title)
            boxes=[]
            for j,line in enumerate(lines):
                y=190+j*112
                if partial:
                    p.draw_rect(pymupdf.Rect(43,y-38,635,y+35),color=(.4,.4,.4),fill=(.96,.96,.96))
                boxes.append(put(p,65,y,line,16))
            pix=p.get_pixmap(dpi=dpi)
            with Image.open(io.BytesIO(pix.tobytes("png"))) as im:
                image=im.convert("RGB").rotate(rotation,expand=True)
            buf=io.BytesIO();image.save(buf,format="PNG")
            dest=sheet(pdf,title) if partial else pdf.new_page(width=680,height=760)
            target=pymupdf.Rect(32,115,648,730) if partial else dest.rect
            dest.insert_image(target,stream=buf.getvalue(),keep_proportion=False)
            for box,(q,v,lang) in zip(boxes,qs):
                x0,y0,x1,y1=box
                if rotation==270:
                    x0,y0,x1,y1=760-y1,x0,760-y0,x1
                    w,h=760,680
                else:
                    w,h=680,760
                region=[target.x0+x0/w*target.width,target.y0+y0/h*target.height,
                        target.x0+x1/w*target.width,target.y0+y1/h*target.height]
                add("ocr",cat,q,v,lang,[ev(doc,1,region)])
            save_doc(doc,cat,"image" if partial else "scanned",pdf)
    for i,(cat,title,lines,qs) in enumerate(COMPLEX,1):
        doc=f"CHX{i:02}"
        with pymupdf.open() as pdf:
            boxes=[]
            for j,line in enumerate(lines,1):
                p=sheet(pdf,title,sub=f"FICTIONAL RECORD / section {j}")
                boxes.append(put(p,55,210,line,16))
            for q,v,pages,lang in qs:
                add("complex",cat,q,v,lang,[ev(doc,n,boxes[n-1]) for n in pages])
            save_doc(doc,cat,"mixed",pdf)
    for cat,q,lang in ABSENT:
        add("abstention",cat,q,None,lang,[])
    if Counter(q["group"] for q in questions)!=COUNTS or len({q["question"] for q in questions})!=120:
        # Identical question strings across categories are legitimate only with distinct category.
        if Counter(q["group"] for q in questions)!=COUNTS or len({(q["category"],q["question"]) for q in questions})!=120:
            # Repeated generic questions within category deliberately test ambiguity only if
            # distinct source scope exists. Do not silently allow duplicate input.
            raise RuntimeError("Challenge counts or duplicate input mismatch")
    for d in manifest:
        with pymupdf.open(out/d["file"]) as pdf:
            for q in questions:
                for e in q["expected_evidence"]:
                    if e["document_id"]==d["document_id"] and (not 1<=e["page"]<=len(pdf) or not pdf[e["page"]-1].rect.contains(pymupdf.Rect(e["bbox"]))):
                        raise RuntimeError("Invalid authored source region")
    write(out/"manifest.json",manifest)
    write(out/"questions.json",[{k:q[k] for k in ("question_id","category","question","language")} for q in questions])
    write(out/"evaluation.json",{"dataset_id":"phase3-author-challenge-v1","split":"author_challenge","questions":questions})
    write(out/"review.json",{"status":"AUTHORED_NOT_INDEPENDENTLY_REVIEWED","independent_review":False,
                             **{k+"_sha256":sha(out/name) for k,name in (("manifest","manifest.json"),("input","questions.json"),("evaluation","evaluation.json"))},
                             "counts":COUNTS})
    return out

if __name__=="__main__":
    generate()
