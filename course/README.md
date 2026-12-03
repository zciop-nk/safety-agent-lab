# Chapter 15 PART 1 — 실습 리소스

교안 첫 쪽의 9 STEP / 26 실습, 6 PDF 유형, R1 검증 커밋 `d89ea7c`를 기준으로 한다. 출처: [튜터님 Starter Kit](https://github.com/GilbertMoon/ai-agent-practice/tree/d89ea7c2545bdb5463927360ff0cb442541b2501/practice/safety-agent-lab). [PART 1 원문](https://github.com/GilbertMoon/ai-agent-engineering-book/blob/main/book/chapter15/chapter15_part1.md).

## 가져오는 범위
우리 Git에는 매니페스트·준비 스크립트·실습 계획만 관리한다. 원본 라이선스/재배포 허락은 확인되지 않아 원본 소스 및 평가셋을 원격 저장소에 복제하지 않는다. `.course/`에 원본 커밋의 Chapter 15 폴더만 Git sparse checkout 한다. Git cone 모드 특성상 상위 폴더의 루트 파일 일부도 보일 수 있다. 원본 push 금지. 두 실습 폴더는 DB가 섞이지 않도록 분리한다.

| STEP | 파일·실행 자료 | 실습 목적 |
|---|---|---|
| 01 | preflight.ps1, setup.ps1, bootstrap.py, schema.sql, seed.py, generate_fixture.py | 두 환경, DB, 기본 자료 |
| 02 | generate_pdf_types.py, extraction.py, pdf_types_lab.py | 한글·영어·혼합 텍스트 |
| 03 | extraction.py, chunking.py | 표 추출·행 단위 검색 |
| 04 | extraction.py, chunking.py | 벡터 차트 데이터 |
| 05 | extraction.py, ocr.py, chunking.py | 이미지·도면 위치, 캡션, OCR |
| 06 | requirements-ocr.txt, ocr.py | 스캔 OCR, confidence, 보류 |
| 07 | extraction.py, chunking.py | 복합 레이아웃 및 adaptive |
| 08 | common.py, pipeline.py, schema.sql, large_pdf_lab.py | 임베딩, pgvector, 대용량 |
| 09 | retrieval.py, reader.py, evaluate.py, pdf_types_lab.py, evaluation/*.json | 검색·정답·근거 및 비교 |

기본 실습 12문항과 유형별 30문항은 독립 DB 사용. 검색 전용 16문항 별도. PDF 파일은 원본 생성 스크립트로 로컬 생성한다. 원본 보조 모듈/테스트/Streamlit 파일은 실행 의존성과 교수자 재현을 위해 함께 내려오나 우리 UI에는 사용하지 않는다. 기존 React/FastAPI와 결합은 후속 단계. 유료 호출/실제 문서/외부 배포 금지.

## Windows
저장소 루트에서:
```powershell
& .\scripts\prepare_chapter15.ps1
```
먼저 유형 실습만 필요하면 `-Profile Types`. 원본 폴더와 파일은 로컬에 생성되며 기존 폴더를 덮어쓰지 않는다. 준비 단계에서는 패키지 설치, DB 시작, 모델 호출을 하지 않는다. 실패해 부분 폴더가 생긴 경우 자동 삭제하지 않으며 경로를 확인 후 별도 조치한다.

기본 환경: `.course/chapter15-student/practice/safety-agent-lab` (55432).
유형 환경: `.course/chapter15-types/practice/safety-agent-lab` (55433).
각 환경에서 preflight 후 해당 포트로 setup, OCR/자료 생성, 비교를 순서대로 수행한다. 기존 DB를 지우지 않는다. 우리 서비스 API는 8002 / React 5173.

측정 결과는 실행별 SHA, corpus/dataset hash, 설정, 환경 및 실제 결과로 기록하고 교안 예시 숫자를 개인 실적으로 기록하지 않는다.
