# Safety Agent Lab

Chapter 15 R1 산업안전 RAG 실습을 바탕으로 개인 개선을 진행한다. **합성 자료 전용**이며 실제 산업안전 판단 또는 작업 허가에 사용하지 않는다.

## 프로젝트 구조
- 루트의 `common.py`, `extraction.py`, `ocr.py`, `chunking.py`, `pipeline.py`, `retrieval.py`, `reader.py`, `agent.py`, `app.py`: 교수님과 같은 구조의 핵심 엔진. `reader.py` 끝에 IMPROVE 01 후보를 분리해 추가했으며 원본 read()는 기준선이다.
- `scripts/`: 설치·PDF 생성·실습·평가·검증. `tests/`: 원본 및 자체 테스트.
- `evaluation/`: 교수님 평가셋. `docs/experiments/20261203/`: 사용자 로컬 실측 스냅샷과 임시 실험.
- `frontend/`, `backend/`: 자체 React UI와 관리자 API. 엔진 연결은 후속 과제.
- `data/`, `.lab/`, `.venv/`, `.env`: 로컬 전용, Git 제외.

## Windows 기존 환경 이전 (한 번만)
저장소 루트에서 실행. 기존 .course의 DB(55433)는 그대로 두고 루트 DB(55434)를 새로 구축한다. DB 내부 과거 실행 이력은 이전하지 않고, 동일 PDF 해시와 평가 결과를 보존하여 벡터 및 버전을 재구축한다. 기존 DB는 복구용으로 남긴다. 충돌 파일은 덮어쓰지 않는다.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
& .\.venv\Scripts\python.exe scripts/import_local_results.py
& .\scripts\preflight.ps1 -DbPort 55434
& .\scripts\setup.ps1 -Backend Local -DbPort 55434 -PgBin 'C:/Program Files/PostgreSQL/18/bin'
& .\.venv\Scripts\python.exe -m pip install -r requirements-ocr.txt
```
새 PC에서는 import_local_results 대신 setup 후 generate_pdf_types.py로 합성 자료를 생성한다. 기존 DB 포트 및 소유권을 임의 변경하지 않는다. 기존 환경을 삭제하지 않는다.

## 실행 및 평가
```powershell
$env:LAB_MODE = 'OFFLINE'
$env:LAB_DATA = 'synthetic'
$env:ENABLE_PAID_CALLS = '0'
& .\.venv\Scripts\python.exe scripts/pdf_types_lab.py seed --strategy advanced
& .\.venv\Scripts\python.exe scripts/evaluate_reader_v1.py
```
정식 Reader 후보는 동일 검색 결과 재생 평가를 사용한다. R1 기준 24/30 및 25/30 임시 실험은 과거 사용자 측정값이며, 이 통합 커밋의 재현 여부는 실제 검증 전 미확정이다. 큰 PDF 및 DB 통합 테스트는 별도 격리 환경에서 수행한다.

## UI 실행 (로컬 전용)
```powershell
$env:SAFETY_ADMIN_TOKEN = ([guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N'))
$env:SAFETY_ADMIN_TOKEN
& .\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8002
```
별도 터미널에서 `cd frontend; npm ci; npm run dev`. 사용자 화면 http://127.0.0.1:5173, 관리 화면 /admin. 키는 Git에 저장하지 않는다. 관리자 API 인증 및 no-store 유지. 공개 배포용 인증이 아니다. 엔진 준비 전 /api/ask는 503. 병합 이력은 인증된 GitHub CLI 또는 서버 GITHUB_TOKEN으로 `scripts/sync_history.py`를 사용한다.

## 검증
루트에서 `& .\scripts\verify.ps1` (DB 변경 테스트는 명시적 격리 승인 전 제외). GitHub Actions 수동 전용, 로컬 결과를 CI 성공으로 표시하지 않는다.
[교안 대응](docs/COURSE_MAP.md) · [출처/해시](docs/chapter15-source.json) · [출처 원칙](docs/REFERENCES.md) · [진행 현황](docs/PROGRESS.md) · [평가 정책](docs/EVALUATION_POLICY.md)

R1 원저자 GilbertMoon, [원본 커밋](https://github.com/GilbertMoon/ai-agent-practice/tree/d89ea7c2545bdb5463927360ff0cb442541b2501/practice/safety-agent-lab). 수업 활용 허용에 대한 사용자 설명에 따라 포함한 39개 파일을 재배치했다. 별도 공개 재배포 라이선스는 아직 확인되지 않았다. 실제 문서·비밀키·DB 미포함. 유료 모델 호출 및 교수님 저장소 변경 금지.

## IMPROVE 02 후보 평가
기존 Reader 평가 PASS 기록이 있는 루트 DB(55434)에서 `./.venv/Scripts/python.exe scripts/evaluate_ocr_v2.py` 실행. 원본 PDF SHA와 검색 순위 유지, 보류된 OCR 답만 여러 전처리로 재인식. 원본과 공백 제외 문자 동일 및 최소 두 관측 일치, 날짜/코드/영문 형식 검사, 원본 Reader 재검증. 실제 관측 텍스트만 사용하고 실패 시 보류한다. 결과는 data/results/ocr-v2-*.json에 저장. 28/30은 목표이지 실측값이 아니다. 서비스 연결 전 독립 검증 필요.

## Line OCR 후보 평가
PR #5 PASS 기록을 기준으로 `./.venv/Scripts/python.exe scripts/evaluate_ocr_v3.py` 실행. 원래 PDF 검출 박스의 고유한 행만 자르고 기존 모델로 최대 4개 전처리 재인식. 기존 답변과 합의 검증 유지. 데이터베이스 변경 없이 data/results/ocr-v3-*.json에 기록. 개발용 평가이며 실제 서비스 미연결.

## Recognition-only OCR 후보 평가
PR #6 PASS 기록을 기준으로 `./.venv/Scripts/python.exe scripts/evaluate_ocr_v4.py` 실행. 혼합 언어 행의 OCR 검출 박스를 사용하되 검출 재실행 없이 문자 인식만 적용, 이전 모델과 합의/검증 규칙 유지. 순차 실험 전용이며 서비스 연결하지 않음. 기존 모델 캐시 사용, 추가 모델 설치 없음. data/results/ocr-v4-*.json에 관측 및 결과 저장.

## 한국어 질문 정규화 후보 평가
PR #7 PASS 기록 기준 `./.venv/Scripts/python.exe scripts/evaluate_query_v5.py`. 원 검색 결과가 없을 때만 기존 Reader 조사 제거 규칙으로 1회 재검색. 원 질문으로 답변 검증, 기존 OCR 스택 동일, DB 재적재 없음. data/results/query-v5-*.json에 비교 및 재검색 기록 저장. 순차 DEV 평가 전용.

## 래스터 차트 후보 및 확장 계획
PR #8 PASS 기록 기준 `./.venv/Scripts/python.exe scripts/evaluate_chart_v6.py`. 원래 검색 결과 유지, 두 해상도에서 단일 계열 막대 차트 축 숫자·라벨·기하값 합의 시만 파생 근거 반환. 결과 data/results/chart-v6-*.json. DEV 30/30 목표, 미측정. [240문항 확장 계획](docs/RAG_ROADMAP_V2.md). 기존 DB 재적재 및 신규 모델 없음.

## 확장 DEV v1 (기존 DB 변경 없음)
`./.venv/Scripts/python.exe scripts/generate_expanded_dev.py --validate-only` 사양 확인. `./.venv/Scripts/python.exe scripts/generate_expanded_dev.py` 실행 시 data/expanded-dev-v1에 31개 신규 합성 PDF 및 질문/채점/manifest 생성. 기존 폴더 덮어쓰기 금지. 생성 및 원문·정답 검수 후 신규 격리 검색 평가를 개발한다. 현재 HOLDOUT 120 미생성, 성능 미측정.

## 확장 DEV 사양 검수와 기준선
기존 생성 결과 보존. `./.venv/Scripts/python.exe scripts/review_expanded_dev.py`로 별도 review-v1 생성 후 `./.venv/Scripts/python.exe scripts/evaluate_expanded_dev.py`. 기존 DB를 사용하지 않는 in-memory hash-v1 평가이며 실제 PostgreSQL 성능과 구분. 원문 이미지 시각 검수 대기, 엄격 문자열·페이지 단위 근거 채점, 신규 DEV 잠정 결과만 기록. 독립 HOLDOUT 미생성.

## 확장 DEV 검색 비교
`./.venv/Scripts/python.exe scripts/compare_expanded_hash.py` — 저장된 120문항 기준선과 동일 청크/Reader를 사용해 기존 hash-v1 및 한국어 글자 bigram hash-ko-v1 비교. 정답·검색 순위 재현, 검색 개선/정답 개선 구분. 신규 모델 없음, 기존 DB 변경 없음. 기준선 파일 및 해시 고정. 두 번째 실행의 warm OCR 캐시로 응답 속도는 공정하게 비교할 수 없음.

## Hybrid DEV 후보
`./.venv/Scripts/python.exe scripts/compare_expanded_hybrid.py` — hash-ko 단독 실패 이후 hash-v1/hash-ko-v1/BM25 각 top10, RRF k=60, 최종 top5 비교. 기존 120문항 기준선 재현 필수. `./.venv/Scripts/python.exe scripts/diagnose_expanded_dev.py`는 기존 결과의 실제 청크/보류 로그를 출력. 기존 DB·모델 설치·유료 호출 없음. 신규 실측 전.

## 구조화 답변 후보
`./.venv/Scripts/python.exe scripts/compare_expanded_structured.py` — 검증된 Hybrid top5 저장 결과를 재생, 기존 답변 유지 후 보류 문항에서만 단위 헤더 및 실제 PDF 벡터 막대 분석 비교. 검색·추출 인덱스 재생성 없음. 표와 차트 결과 각각 기록. 기존 결과의 응답 시간을 재사용하므로 속도 비교 금지. 래스터·다국어·계산 미개선, 독립 검증 전.

## 명시적 계산 후보
`./.venv/Scripts/python.exe scripts/compare_expanded_calculation.py` — 구조화 후보 PASS 결과 재생, 두 페이지의 원문 수치·동일 단위·명시된 연산을 확인하고 합/차만 계산. 기존 답변 보존, 두 근거 페이지 제출. 암묵적 추론·복합 단위·현장 판단은 지원하지 않음. PDF 재추출/OCR 전체 실행/유료 호출 없음.

## 실제 다국어 임베딩 후보 (검색 평가 완료)
모델: [intfloat/multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small), MIT, 384차원, query/passage 접두사 사용, safetensors 가중치 약 471 MB. 별도 Python 3.12 CPU 환경 및 로컬 모델 스냅샷 경로를 명시해야 실행 가능. 전체 저장소(다른 형식 포함)를 내려받지 않는다. 모델/패키지 설치는 사용자 승인 후 별도 절차로 진행. 평가 worker는 local_files_only, trust_remote_code=False, use_safetensors=True, HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1. 입력 질문과 추출 청크만 전달. 모델 파일 SHA, 패키지 버전, 랭킹 보존. 실행 `./.venv/Scripts/python.exe scripts/compare_expanded_semantic.py --python <별도 Python 경로> --model-path <로컬 모델 경로>`. Hybrid 재현, E5 단독 및 Hybrid+E5 RRF 비교. 필요한 페이지 손실 또는 이전 답변 근거 청크 손실 시 기각. 검색 실험일 뿐 실제 정답률/응답 속도 검증은 후속. 사용자 승인 후 로컬 설치 및 검색 실측 완료: E5와 Hybrid+E5 모두 All Pages@5 98/105, 기존 근거 손실 0. E5 단독 MRR .8765 우위. 답변 개선은 별도 평가.

## 다국어 검색 후 답변 재검증
`./.venv/Scripts/python.exe scripts/compare_expanded_semantic_answers.py` — 저장된 semantic 결과 3종 top5의 청크 내용을 실제 PDF 추출 결과와 확인한 뒤 동일 Reader/OCR/표·벡터/계산 스택으로 답변을 새로 생성. Hybrid 기준선 재현 및 정답/근거/오답 회귀 평가. 신규 모델 설치나 임베딩 재계산 불필요. 검색은 재생, 답변은 실제 실행. 서비스 채택 및 지연 측정 아님.

## 의미 기반 필드 Reader 후보
`./.venv/Scripts/python.exe scripts/compare_expanded_semantic_fields.py --python ./.venv-embedding/Scripts/python.exe --model-path ./data/models/multilingual-e5-small` — E5 답변 재생 기준선 63/120의 보류 문항에서만 원문 텍스트 수치/날짜 필드 후보 검증 및 E5 유사도 비교. 원문과 단위/기간 확인. 두 고정 운영점 평가, 기존 정답 보존. 유사도는 의미 함의의 증명이 아님. 래스터/OCR 및 암묵적 계산 미지원. 실제 측정 전.

## 래스터 차트 레이아웃 후보
`./.venv/Scripts/python.exe scripts/compare_expanded_raster_layout.py` — Strict 64/120 기준, 보류 질문의 검색된 페이지에서 실제 원본 이미지와 240 DPI 렌더링 비교. 제목·축·눈금·라벨 분리 OCR, 기존 기하 검증, 두 표현 합의 및 원문 텍스트 제목 확인. 지원 범위 단일 계열 양수 정수 막대. 실패 관찰 저장, 검색 순위/원본 변경 없음. 동일 이미지 관찰은 독립 검증이 아님. 사용자 실측 전.

## 래스터 개별 막대 검증 후보
`./.venv/Scripts/python.exe scripts/compare_expanded_raster_points.py` — 기존 Strict 기준, 실제 PDF 제목 및 두 표현의 개별 막대 라벨·수치·좌표를 대조. 다른 막대의 OCR 실패로 전체를 보류하지 않지만 대상 막대 라벨을 추정하지 않음. 전체 합의 v1은 보존. 평가 로그는 요약 및 막대별 진단, 상세 원본 관찰은 결과 JSON에 저장. 독립 시각 검수 전.

## 래스터 누락 라벨 재인식 후보
`./.venv/Scripts/python.exe scripts/compare_expanded_raster_labels.py` — v2 70/120 결과 재생. 원본 이미지의 누락 라벨만 검출 영역 내 잉크 크롭 및 4개 recognition-only 표현으로 재인식. 같은 라벨 2개 이상 일치하고 다른 이미지 표현의 라벨·수치·좌표와 일치할 때만 사용. 기존 정답 및 검색 고정, 미확인 라벨 추정 금지. 추가 모델 설치 없음. 독립 시각 검증 및 실제 서비스 통합 별도.

## Phase 1·2 통합 고도화
`& .\scripts\run_phase12.ps1 -IncludeCrossEncoder` — 단일 로컬 검증 및 통합 DEV 후보 평가. 옵션 없이 실행하면 추가 모델 다운로드 없음. OCR 일반/회전, 이중언어 슬롯, 명시적 계산, 페이지 다양화, 선택적 Cross-Encoder 순으로 전체 평가 게이트에 실패한 후보를 제외. 신규 답변만 원문/계산/관찰 근거 감사. 이전 답변은 재생, NLI 또는 독립 시각 검증 아님. Cross-Encoder는 Apache-2.0 `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` 고정 revision 265d6fb9678e8fc6b1adeda526533b2a1f1a7f07, 약 493MB 다운로드, 기존 .venv-embedding CPU 사용. 한국어 성능은 검증 대상. 결과 full 및 summary JSON 생성. 이 실험은 DEV 후보 선택이며 HOLDOUT/실제 서비스/지연 검증은 별도. 설치나 런타임 오류 시 해당 단계 표시, 실제 결과 미측정.

## Phase 1·2 통합 보완 실행
`& .\scripts\run_phase12_recovery.ps1` — PR #20 95/120 기준의 OCR/검색/계산 보완. 이미지 픽셀 기반 행 인식, 고정 전처리와 두 이미지 표현 합의, 원문 필드 색인(기존 검색 페이지 및 전체 동일 분야), 명시적 역할 합산. 각 후보별 전체 DEV 게이트 및 원문·관찰 검증, 실패 후보 제외. OCR 실패 진단과 요약 JSON 자동 생성. 추가 모델 설치 없음. 동일 이미지의 반복 인식은 독립 확인이 아님. 저장된 기존 답변 재생 및 DEV 후보 선택이며 HOLDOUT, 실시간 서비스, 속도 측정 별도.

## Phase 1·2 최종 DEV 보완
`& .\scripts\run_phase12_final.ps1` — 98/120 고정 기준. 전체 페이지 스캔의 이미지 참조/경계/픽셀 크기 진단, 단일 이미지 또는 전체 스캔 렌더링, OCR 재검증, 제한된 질문 종결어·오타 후보를 자동 게이트로 평가. 추가 다운로드 없음. 개선이 없어도 기존 98/120을 유지한다. 같은 PDF의 두 렌더링은 독립 확인 아님. 기존 답변 재생이며 fresh end-to-end 및 HOLDOUT 검증 별도.

## Phase 3 — 재생 없는 평가 및 새 문서 챌린지
`& .\scripts\run_phase3.ps1` — 원본 30문항(임시 복사/인메모리), 확장 DEV 120문항, 신규 author challenge 120문항. 기존 E5 모델 재사용, 저장 답변 없이 PDF 추출부터 새 실행. 새 문서는 별도 ID·SHA·레이아웃 및 출처 가족, 자체 작성이므로 독립 HOLDOUT 아님. 기존 106/120과 문항별 회귀, 원본 30/30을 비교하고 챌린지 결과는 별도 보고. 배치 처리 시간과 답변 처리 구간 p50/p95, 모델 및 데이터 해시, 그룹 점수, 실패를 저장. DB/API 호출 없음. `-ExternalPack <folder>` 옵션은 외부 평가자가 준비한 manifest.json/pdfs/, questions.json, evaluation.json, review.json(세 파일 SHA256 포함) 및 120문항을 기존 회귀 통과 후 평가. 출처 해시/ID 중복은 거부하나 의미상 독립성·검수자 진위는 별도 확인 필요. 페이지 단위 채점, 요소 좌표·OCR CER/WER·실시간 서비스 지연은 아직 미측정.
