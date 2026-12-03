import json
import os
import secrets
import subprocess
import sys
from threading import Lock
from pathlib import Path
from fastapi import FastAPI, HTTPException, Depends, Header
from pydantic import BaseModel, Field
from .records import validate, compare, overview
from . import synthetic_workspace
from fastapi.responses import FileResponse

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
app = FastAPI(title="Safety Agent Lab")
SYNC_LOCK = Lock()

def require_admin(authorization: str | None = Header(default=None)):
    token = os.environ.get("SAFETY_ADMIN_TOKEN", "")
    if len(token) < 32:
        raise HTTPException(503, "관리자 인증이 설정되지 않았습니다.")
    if not authorization or not secrets.compare_digest(authorization.encode("utf-8"), ("Bearer " + token).encode("utf-8")):
        raise HTTPException(401, "관리자 인증이 필요합니다.")

@app.get("/api/admin/session", dependencies=[Depends(require_admin)])
def admin_session():
    return {"authenticated": True}

@app.middleware("http")
async def prevent_cache(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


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
    ready = False
    if synthetic_workspace.enabled():
        try:
            synthetic_workspace.catalog()
            ready = True
        except Exception:
            pass
    return {"status": "ok", "engine_ready": ready, "mode": "offline", "scope": "synthetic"}

@app.get("/api/history", dependencies=[Depends(require_admin)])
def history():
    path = DATA / "history.json"
    if not path.exists():
        return {"status": "missing", "synced_at": None, "pulls": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(500, "병합 이력 파일을 읽지 못했어요.") from exc

@app.post("/api/history/sync", dependencies=[Depends(require_admin)])
def sync_history():
    if not SYNC_LOCK.acquire(blocking=False):
        raise HTTPException(409, "이미 병합 기록을 가져오고 있어요.")
    try:
        subprocess.run([sys.executable, str(ROOT / "scripts" / "sync_history.py")],
                       cwd=ROOT, capture_output=True, check=True, timeout=45)
        return history()
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "GitHub 인증 또는 연결을 확인하세요. 이전 기록은 유지됩니다.") from exc
    finally:
        SYNC_LOCK.release()

@app.get("/api/overview", dependencies=[Depends(require_admin)])
def current_overview():
    return overview(history(), list(records().values()))

@app.get("/api/runs", dependencies=[Depends(require_admin)])
def runs():
    return list(records().values())

@app.get("/api/compare", dependencies=[Depends(require_admin)])
def comparison(a: str, b: str):
    r = records()
    if a not in r or b not in r:
        raise HTTPException(404, "실행 기록 없음")
    return compare(r[a], r[b])

class Question(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    category: str | None = None

@app.post("/api/ask")
def ask(payload: Question):
    if not synthetic_workspace.enabled():
        raise HTTPException(503, "로컬 합성 문서 엔진이 비활성화되어 있어요.")
    if payload.category not in synthetic_workspace.CATEGORIES or not payload.question.strip():
        raise HTTPException(422, "문서 분야와 질문을 확인해 주세요.")
    try:
        return synthetic_workspace.ask(payload.question.strip(), payload.category)
    except Exception as exc:
        raise HTTPException(503, "로컬 문서 또는 검색 연결을 확인해 주세요.") from exc

@app.get("/api/documents")
def documents():
    try:
        return synthetic_workspace.public_docs(synthetic_workspace.catalog())
    except Exception as exc:
        raise HTTPException(503, "로컬 합성 문서를 확인해 주세요.") from exc

@app.get("/api/documents/{document_id}/pdf")
def original_pdf(document_id: str):
    try:
        docs = synthetic_workspace.catalog()
    except Exception as exc:
        raise HTTPException(503, "로컬 합성 문서를 확인해 주세요.") from exc
    if document_id not in docs:
        raise HTTPException(404, "문서 없음")
    return FileResponse(docs[document_id][1], media_type="application/pdf", headers={"X-Content-Type-Options":"nosniff"})
