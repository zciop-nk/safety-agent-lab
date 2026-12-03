# 개인 프로젝트 설계

React/Vite + FastAPI, 로컬 우선. PostgreSQL/pgvector는 수업 STEP 08에서 연결. 프런트는 사용자 질의 공간과 내부 Engineering Lab으로 분리. Pretendard 우선/시스템 서체 fallback, 흰색·먹색·선, 2px 이하 모서리, 상태는 색+기호+문구. 모바일에서는 분할 패널을 순서대로 배치. 팀 계정/순위/다른 프로젝트 없음. 개인 관리자 공간만 제공.

## 평가 데이터 계약 (RunRecord v1)
Run: run_id, commit_sha(40자리), status(success/failed), mode(offline 등), source(측정 출처), conditions(dataset_sha256, corpus_sha256, grader_sha256, environment_id, mode), config(변경 후보), metrics(이름: {value,unit,definition}), items.
Item: item_id, group, input, output, outcome(pass/fail/null), rank(정수 또는 null), stages(단계 이름: retained true/false/null), evidence_refs(원본 위치).
같은 평가셋/문서/채점/환경/모드만 직접 비교한다. 조건이 없거나 다르면 차이 계산 금지. 중복 ID 금지. 누락은 null. 문항 전이 개선/회귀/유지 통과/유지 실패/기록 없음. 실제 실행 SHA와 병합 SHA는 따로 저장하며 병합=성능 개선 아님. 실험 설정은 비교의 독립 변수. 실제 측정값만 저장. 오프라인·실모델 결과 분리. 수동 CI 및 실행 결과 산출물; 성능 평가 자동화는 엔진 구현 단계에서 연결.

## API (초기)
GET /api/health, /api/history, /api/runs, /api/compare?a=&b=.
POST /api/ask는 엔진 준비 전 503; 실제 답변인 척하지 않는다.
향후 원본 PDF·청크 위치, 단계 잔존 지도, 순위 변화, 답변 검증, 토큰·시간, 문서 버전, MCP.
로컬 서버 바인딩 127.0.0.1. 공개 배포/유료 API/실제 안전 판단 금지.

## 개발 현황 / 실행 비교
개발 현황은 최신 및 직전 main 병합 SHA 고정. 해당 SHA의 실행만 연결하고 평가셋/모드별 분리. 복수 실행이면 임의 선정 금지. 실행 비교는 A/B 직접 선택, 전체 지표·조건·문항·근거·단계 표시. 조건 불일치 시 원시 값만 표시하고 전이 및 증감 계산 금지. GET /api/overview. GitHub 인증 동기화 후 최신 기록을 표시하며 실패하면 기존 스냅샷을 유지한다.

관리 경계: /admin 별도 진입·인증, 비인가 API 요청 차단, 토큰 브라우저 메모리 보관, no-store. 현재 로컬 단일 관리자용이며 외부 공개 금지. 합성 데이터 출처/모드와 안전 제한은 유지.
 
## 루트 통합
교수님 R1 엔진과 자체 UI/관리자 API는 하나의 루트 아래 관리한다. 실행 DB는 루트 55434, 이전 .course DB는 보존용이며 혼용하지 않는다. 원본 read() 기준선과 후보 build_reader()를 구분한다.
