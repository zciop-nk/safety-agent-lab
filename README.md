# Safety Agent Lab

Chapter 15 기반 개인 산업안전 RAG 개발 실습. **교육용 합성 문서 전용**이며 실제 작업 허가, 산업안전 판단 또는 현장 지침으로 사용하지 않습니다.

## 두 작업 공간
- **Safety Agent**: 문서 근거 질의 및 인용 확인 (RAG 연결 전에는 질의 비활성).
- **Engineering Lab**: 우리 저장소 main 병합 이력, 실제 평가 실행 A/B, 문항별 전이·근거 추적.

## Windows 실행 (STEP 01)
Python 3.12와 Node.js 22 권장. 저장소 루트에서 PowerShell 두 개를 사용합니다.
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8002
```
다른 터미널:
```powershell
cd frontend
npm install
npm run dev
```
http://127.0.0.1:5173 에서 확인. 외부 공개 금지. 테스트: 루트에서 ` .\.venv\Scripts\python.exe -m unittest discover -s tests -v `.

## 개발 현황과 병합 이력
`python scripts/sync_history.py`는 GitHub CLI 인증 또는 서버 환경 변수 GITHUB_TOKEN으로 **이 저장소만** 읽어 실제 main 병합 PR을 data/history.json으로 저장합니다. 토큰은 프런트엔드로 전달하지 않습니다. GitHub Actions는 비용 방지를 위해 수동 실행 전용으로 전환했습니다. 로컬에서 이력을 갱신하며, 명시적으로 수동 실행한 main 작업만 스냅샷을 산출물로 보관합니다. 로컬 화면의 [GitHub 병합 기록 가져오기] 버튼도 같은 스크립트를 호출합니다. 인증되지 않으면 기존 기록을 유지합니다. 자동 CI 산출물은 로컬로 자동 배포되지 않습니다.
`data/runs/*.json`에는 실제 평가 결과만 기록합니다. 현재 평가 실행은 없습니다. 개발 현황은 직전/최신 병합 고정, 실행 비교는 A/B 선택. [평가 기준 제안](docs/EVALUATION_POLICY.md).

[수업 대응표](docs/COURSE_MAP.md) · [기술/출처](docs/REFERENCES.md) · [설계](docs/ARCHITECTURE.md) · [진행 현황](docs/PROGRESS.md)

교수님 R1 원본은 출처 및 해시를 보존한 `engine/chapter15/`와 별도 로컬 실행 복사본으로 관리. 승인되지 않은 실제 문서 및 유료 모델 호출, 타 팀 코드 복제는 하지 않습니다.

## 개인 관리자 화면
사용자 화면은 /, 관리 화면은 /admin 에 분리. 관리자 API는 SAFETY_ADMIN_TOKEN (32자 이상)을 서버 환경에 설정하기 전에는 503, 인증 불일치 시 401을 반환합니다. 키는 Git에 저장하지 않습니다. 브라우저 메모리에서만 사용하며 새로고침 시 재로그인합니다. 로컬 전용이며 공개 배포용 인증은 아닙니다.
```powershell
# 백엔드 시작 전 같은 터미널에서 실행 (키는 본인만 보관)
$env:SAFETY_ADMIN_TOKEN = ([guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N'))
$env:SAFETY_ADMIN_TOKEN
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8002
```
http://127.0.0.1:5173/admin 에서 키로 로그인. 공개 서비스 메뉴에는 관리 링크 없음. 합성 데이터의 출처와 실행 모드는 기록에서 유지하며 사용자 화면에 실습용 장식 문구를 노출하지 않습니다.

## 비용 없는 로컬 검증
GitHub Actions 자동 실행은 중지. 추가 지출을 승인하지 않습니다. Windows에서 Python 및 npm 의존성 설치 후 저장소 루트에서 `& .\scripts\verify.ps1`을 실행하세요. 현재 커밋 SHA, Python 테스트, React 빌드를 검증합니다. 실패 시 즉시 중단하며, 실제 통과 결과와 커밋 SHA를 PR에 기록합니다. 로컬 검증은 GitHub CI 통과로 표시하지 않습니다. 병합 뒤 관리자 화면에서 GitHub 병합 기록을 갱신합니다.

## Chapter 15 실습 자료 준비
교안 R1 선별 원본은 `engine/chapter15/`에 포함합니다. `& .\scripts\prepare_chapter15.ps1`로 `.course/`에 독립 실행 복사본을 준비합니다. [파일 구성 및 진행 순서](course/README.md). 원저자와 커밋 명시, 실제 문서·키·DB 제외.

## IMPROVE 01 — 다국어 Reader DEV 실험
원본 Reader와 평가셋은 수정하지 않습니다. `improvements/reader_v1.py`는 차트 제목의 제한된 한영 용어 매핑으로 원본 Reader를 재시도합니다. 다른 콘텐츠 유형과 OCR 검증 정책은 유지합니다. 실제 서비스의 범용 번역 기능은 아닙니다.

Windows 저장소 루트에서 유형 실습 DB(55433)가 실행 중이고 STEP 09 기준 결과를 `data/results/pdf-types-compare-r1-reference.json`으로 **실습 폴더 내에** 보존한 상태에서:
```powershell
& .\scripts\verify.ps1
& .\.course\chapter15-types\practice\safety-agent-lab\.venv\Scripts\python.exe .\scripts\evaluate_reader_v1.py
```
두 Reader는 동일한 검색 결과를 사용합니다. 원본 파일 해시, OFFLINE/hash-v1, 처리 버전, 기준선 문항 결과 일치, 개선 및 회귀 여부를 확인합니다. 결과는 로컬 실습 폴더의 `data/results/reader-v1-*.json`에 별도로 기록합니다. 재생 검색 시간은 비교 지표에서 제외합니다. 유료 API 없음. 독립 Holdout 및 서비스 연결은 후속 작업입니다.
