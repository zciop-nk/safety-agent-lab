# 평가셋 운영

대표 DEV: 교수님 extended-v1 30문항 (텍스트 6, 표 5, 차트 5, 이미지 4, 스캔 5, 복합 5; 답변 가능 23, 보류 7).
synthetic-v1 12문항은 기본 Agent 회귀, retrieval-v1 16문항은 검색 전용. 서로 다른 평가 조건이므로 58문항 단일 정확도로 합산하지 않는다.
Holdout: 신규 합성 문서와 질문으로 별도 구성, 규모 미확정. 초기 30문항 제안. 개발 최적화에 사용하지 않는다.
출처 및 원본 파일 해시: chapter15-source.json. 실제 데이터/채점/환경/모드 고정 후 비교, 실제 결과만 저장.
2026-12-03 사용자 로컬 보고: R1 baseline 9/30, improved 14/30, advanced 24/30. IMPROVE 01 임시 실험 25/30. 원본 JSON과 임시 스크립트는 experiments/20261203에 보존했다. 새 통합 커밋의 재측정 결과가 아니다.

2026-12-03 업데이트: 확장 평가 신규 240문항(DEV 120, 잠금 HOLDOUT 120) 설계안 채택. 기존 교수님 30문항과 별도 집계. 자세한 분리, 검수, 지표, 잠금 조건은 [RAG 고도화 계획 v2](RAG_ROADMAP_V2.md). 아직 생성/실측하지 않았다.

확장 DEV v1 사양: evaluation/expanded/dev-v1.json. 개발용이며 정답이 포함되어 있어 런타임에 제공하지 않는다. 생성 후 questions.json(입력 전용), evaluation.json(채점 전용), manifest.json(원문 해시), generation.json 분리. 신규 PDF의 자동 좌표는 검수 전 후보이며 일반화 점수 산정 전 원문 확인 필요. HOLDOUT은 별도 문서군/별도 평가자로 잠금 필요.
