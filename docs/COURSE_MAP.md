# Chapter 15 수업 대응표

[교수님 R1 원본](https://github.com/GilbertMoon/ai-agent-practice/tree/d89ea7c2545bdb5463927360ff0cb442541b2501/practice/safety-agent-lab) · [출처/해시](chapter15-source.json)

| STEP | 루트 실습 코드 | 사용자 로컬 진행 |
|---|---|---|
| 01 | scripts/setup.ps1, schema.sql | 환경 구축 완료(기존 DB) |
| 02 | extraction.py, scripts/pdf_types_lab.py | 일반 텍스트 CER 0% |
| 03 | extraction.py, chunking.py | 표 25/25셀 |
| 04 | extraction.py | 벡터 4/4, 래스터 0/3 |
| 05 | extraction.py, ocr.py | 이미지 OCR 및 보류 검증 |
| 06 | ocr.py | 스캔 3페이지 분석 |
| 07 | chunking.py | 구조별 청크 비교 |
| 08 | common.py, pipeline.py | 8문서 27청크 적재 |
| 09 | retrieval.py, reader.py, evaluate.py | 30문항 9/14/24 정답 |
| IMPROVE 01 | reader.py, scripts/evaluate_reader_v1.py | 임시 실험 25/30; 정식 재평가 대기 |
| 대용량 및 PART 2 | scripts/large_pdf_lab.py, MCP, agent | 미완료 |

루트 DB는 55434, 이전 .course의 55433은 보존. 기본 12문항과 유형 30문항은 별도 평가 조건으로 관리한다. 대용량 문서 및 기본 데이터 seed는 유형별 평가 DB에 섞지 않는다.
