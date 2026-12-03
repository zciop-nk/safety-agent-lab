# Chapter 15 수업 대응표

교수님 원본 커밋 b6e235f1ce3a95474c3176a76f07ca04ab5cc290.
[Starter Kit](https://github.com/GilbertMoon/ai-agent-practice/tree/b6e235f1ce3a95474c3176a76f07ca04ab5cc290/practice/safety-agent-lab)
[PART 1](https://github.com/GilbertMoon/ai-agent-engineering-book/blob/main/book/chapter15/chapter15_part1.md) · [PART 2](https://github.com/GilbertMoon/ai-agent-engineering-book/blob/main/book/chapter15/chapter15_part2.md)

| 수업 | 개인 실습 | 상태 |
|---|---|---|
| STEP 01 환경 | Python 3.12, React, 공통 평가 기록 | 초기 PR |
| STEP 02 문자 | 한국어/영어/혼합, CER, 숫자·순서 보존 | 미실행 |
| STEP 03 표 | 행/셀/헤더·각주, 파서 비교 | 미실행 |
| STEP 04 차트 | 값·단위·축, 추출 불가 구분 | 미실행 |
| STEP 05 이미지 | 캡션·위치·OCR | 미실행 |
| STEP 06 스캔 | OCR 오류 검증 및 보류 | 미실행 |
| STEP 07 복합 | 700/100 기준, 구조·요소별·크기·overlap 비교 | 미실행 |
| STEP 08 임베딩/DB | hash 기준선, 로컬 임베딩, pgvector | 미실행 |
| STEP 09 평가 | 12/30문항, 필수 근거, 비용/시간 | 미실행 |
| PART 2 | DataOps·MCP·Agent·LLMOps | 미실행 |

교수님 기본 checkout: C:\dev\chapter15-student\practice\safety-agent-lab (55432).
유형별 checkout: C:\dev\chapter15-types\practice\safety-agent-lab (55433).
개인 checkout: C:\dev\safety-agent-lab (DB 55434 후보, 사용 여부 확인 필요).
세 환경의 데이터 및 DB를 혼합하지 않는다. 수업의 synthetic/approved-real 및 OFFLINE/REAL_DATA/LIVE 승인 게이트 유지. 원본 준비는 별도 로컬에서 교안대로 수행하며 실제 경로 존재 여부는 아직 미확인.


PART 1 재현 원본은 교안 R1 커밋 d89ea7c2545bdb5463927360ff0cb442541b2501로 고정. [로컬 자료 준비](../course/README.md).

수업 원본 선별 파일은 engine/chapter15에 추적하며 .course에 실행 복사본을 만든다. 원본 코드와 자체 UI/백엔드는 분리한다.
