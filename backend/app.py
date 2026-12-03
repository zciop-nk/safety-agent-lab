import json
from pathlib import Path
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from .records import validate, compare

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
app = FastAPI(title="Safety Agent Lab")

def records():
    runs = {}
    for path in sorted((DATA / "runs").glob("*.json")):
        try:
            run = validate(json.loads(path.read_text(encoding="utf-8")))
            if run["run_id"] in runs:
                raise ValueError("duplicate run_id")
            runs[run["run_id"]] = run
        except (OSError, ValueError) as exc:
            raise HTTPException(500, "평가 기록 형식 오류: " + path.name) from exc
    return runs

@app.get("/api/health")
def health():
    return {"status": "ok", "engine_ready": False, "mode": "offline", "scope": "synthetic"}

@app.get("/api/history")
def history():
    path = DATA / "history.json"
    if not path.exists():
        return {"status": "missing", "synced_at": None, "pulls": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(500, "병합 이력 파일을 읽지 못했어요.") from exc

@app.get("/api/runs")
def runs():
    return list(records().values())

@app.get("/api/compare")
def comparison(a: str, b: str):
    r = records()
    if a not in r or b not in r:
        raise HTTPException(404, "실행 기록 없음")
    return compare(r[a], r[b])

class Question(BaseModel):
    question: str = Field(min_length=1, max_length=2000)

@app.post("/api/ask")
def ask(payload: Question):
    raise HTTPException(503, "RAG 엔진이 아직 연결되지 않았어요.")
