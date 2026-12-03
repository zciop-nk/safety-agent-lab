# Chapter 15 PART 1 — 수업 원본 재현

교안 R1 기준 `d89ea7c2545bdb5463927360ff0cb442541b2501`. [원본 출처](https://github.com/GilbertMoon/ai-agent-practice/tree/d89ea7c2545bdb5463927360ff0cb442541b2501/practice/safety-agent-lab). 사용자 지시에 따라 수업용 원본 중 필수 파일을 `engine/chapter15/`에 포함한다. 원저자·커밋·파일 blob SHA는 매니페스트에 남긴다. 별도 라이선스 확인은 되지 않았으며 원본의 권리를 주장하지 않는다. 실제 문서, 비밀키, 승인 목록, 실행 DB 및 산출물은 제외한다.

| STEP | 실습 | 핵심 자료 |
|---|---|---|
| 01 | 환경 준비 | setup.ps1, bootstrap.py, schema.sql, generate_fixture.py, seed.py |
| 02 | 한글/영어/혼합 | generate_pdf_types.py, extraction.py, pdf_types_lab.py |
| 03 | 표 | extraction.py, chunking.py |
| 04 | 차트 | extraction.py, chunking.py |
| 05 | 이미지/도면 | extraction.py, ocr.py |
| 06 | 스캔 OCR | ocr.py, requirements-ocr.txt |
| 07 | 복합 레이아웃 | extraction.py, chunking.py |
| 08 | 임베딩/pgvector/대용량 | common.py, pipeline.py, schema.sql, large_pdf_lab.py |
| 09 | 검색 및 평가 | retrieval.py, reader.py, evaluate.py, evaluation/*.json |

## 실행 구조
원본은 추적하고 실습 실행은 별도 로컬 복사본에 둔다. 준비 스크립트는 매니페스트의 원본 파일만 복사하고 기존 실행 환경을 덮어쓰지 않는다. 두 DB는 55432/55433으로 분리. 생성 데이터 및 키는 .course 아래에 있고 Git 제외. 원본 저장소에는 쓰지 않는다.

```powershell
& .\scripts\prepare_chapter15.ps1
```

유형 실습:
```powershell
cd .course\chapter15-types\practice\safety-agent-lab
& .\scripts\preflight.ps1 -DbPort 55433
& .\scripts\setup.ps1 -Backend Local -DbPort 55433 -PgBin 'C:/Program Files/PostgreSQL/18/bin'
.\.venv\Scripts\python.exe -m pip install -r requirements-ocr.txt
.\.venv\Scripts\python.exe scripts/generate_pdf_types.py
.\.venv\Scripts\python.exe scripts/pdf_types_lab.py verify
.\.venv\Scripts\python.exe scripts/pdf_types_lab.py compare
```

기본 환경은 chapter15-student 및 55432에서 seed.py 실행. DB 설치 및 포트 확인 필요. 기존 DB 삭제 금지. 원본 lock 유지, Windows 의존성 설치 확인 필요. Streamlit UI 제외; 자체 React/FastAPI 연결은 후속 작업. 유료 API 호출 금지, 합성 자료 전용. 교안 예시 수치를 실제 결과로 기록하지 않는다.
