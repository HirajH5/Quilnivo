import asyncio
import hashlib
from contextlib import asynccontextmanager, suppress
import os
import re
from time import monotonic
from pathlib import PurePosixPath
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import auth, db_manager as db, rag_engine, sessions
from .config import MAX_BYTES, MAX_DOCUMENTS, DocumentError, ServiceError, ai_enabled

async def sweep_sessions():
    while True:
        await asyncio.sleep(60)
        sessions.expire()


@asynccontextmanager
async def lifespan(_):
    cleanup = asyncio.create_task(sweep_sessions())
    try:
        yield
    finally:
        cleanup.cancel()
        with suppress(asyncio.CancelledError):
            await cleanup


app = FastAPI(title="Document Analyzer", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
origin = os.getenv("FRONTEND_ORIGIN", "http://localhost:3000").rstrip("/")
origins = [origin]
if origin in ("http://localhost:3000", "http://127.0.0.1:3000"):
    origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
_requests = {}
_window = 0


def request_allowed(request):
    # Single-process safeguard. Use the server's client address, never raw forwarded headers.
    global _window
    window = int(monotonic() // 60)
    if _window != window:
        _requests.clear()
        _window = window
    key = request.client.host if request.client else "unknown"
    if key not in _requests and len(_requests) >= 4096:
        return False
    counts = _requests.setdefault(key, [0, 0])
    counts[0] += 1
    if request.method == "POST" and request.url.path in ("/analyze", "/documents"):
        counts[1] += 1
    return counts[0] <= 240 and counts[1] <= 30


@app.middleware("http")
async def protect(request, call_next):
    if request.url.path != "/health" and not request_allowed(request):
        response = JSONResponse({"detail": "Too many requests. Try again in a minute."},
                                status_code=429, headers={"Retry-After": "60"})
    elif request.method == "POST":
        length = request.headers.get("content-length", "")
        limit = MAX_BYTES + 65536 if request.url.path == "/documents" else 32768
        if not length.isascii() or not length.isdecimal() or len(length) > 12:
            response = JSONResponse({"detail": "A valid content length is required."}, status_code=411)
        elif int(length) > limit:
            response = JSONResponse({"detail": "Request too large."}, status_code=413)
        else:
            response = await call_next(request)
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Library-Token"],
)


@app.exception_handler(RequestValidationError)
async def invalid_input(_, exc):
    return JSONResponse(status_code=422, content={"detail": "Invalid request fields."})


@app.exception_handler(sessions.AccessDenied)
async def denied(_, exc):
    return JSONResponse(status_code=403, content={"detail": "Sign in to the account for this workspace."})


@app.exception_handler(DocumentError)
async def invalid(_, exc):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(ServiceError)
async def unavailable(_, exc):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


def workspace(account: Annotated[str | None, Depends(auth.optional_account)],
              authorization: Annotated[str, Header()] = "") -> sessions.Identity:
    if not re.fullmatch(r"Bearer [0-9a-f]{64}", authorization):
        raise HTTPException(401, "A private workspace key is required.")
    return sessions.Identity(hashlib.sha256(authorization[7:].encode()).hexdigest(), account)


Owner = Annotated[sessions.Identity, Depends(workspace)]


def required_account(owner: Owner):
    if not owner.account:
        raise HTTPException(401, "Sign in to access your saved library.")
    sessions.current(owner)
    return owner.account


Account = Annotated[str, Depends(required_account)]


class Selection(BaseModel, extra="forbid"):
    ids: list[UUID] = Field(min_length=1, max_length=MAX_DOCUMENTS)


class Query(Selection):
    mode: Literal["ask", "compare", "summary"] = "ask"
    reasoning: rag_engine.Reasoning | None = None
    question: str = Field(default="", max_length=2000)


def require_selection(owner, selection):
    try:
        return sessions.current(owner).selected(selection.ids)
    except KeyError:
        raise HTTPException(404, "Select available documents in this workspace.") from None


@app.get("/health")
def health():
    return {"status": "ok", "ai": ai_enabled(), "library": auth.library_config()}


@app.get("/documents")
def documents(owner: Owner):
    session = sessions.current(owner, create=False)
    if session is None:
        return []
    with session.lock:
        return [doc.info() for doc in session.documents.values()]


@app.delete("/session")
def clear_session(owner: Owner):
    sessions.clear(owner)
    return {"cleared": True}


@app.post("/documents")
def upload(owner: Owner, file: Annotated[UploadFile, File()], password: Annotated[str, Form()] = ""):
    name = PurePosixPath((file.filename or "").replace("\\", "/")).name
    if not name or len(name) > 220 or not name.isprintable():
        raise DocumentError("Choose a shorter, valid file name.")
    try:
        data = file.file.read(MAX_BYTES + 1)
    finally:
        file.file.close()
    return rag_engine.ingest(owner, name, data, password)


@app.delete("/documents/{doc_id}")
def remove(owner: Owner, doc_id: UUID):
    if not sessions.current(owner).remove(doc_id):
        raise HTTPException(404, "Document unavailable.")
    return {"deleted": True}


@app.get("/documents/{doc_id}/text")
def preview(owner: Owner, doc_id: UUID):
    doc, = require_selection(owner, Selection(ids=[doc_id]))
    return [dict(location=loc, content=text) for loc, text in doc.sections]


@app.post("/tables")
def tables(owner: Owner, request: Selection):
    return [dict(table, name=doc.name) for doc in require_selection(owner, request)
            for table in doc.tables]


@app.post("/history")
def history(owner: Owner, request: Selection):
    require_selection(owner, request)
    return sessions.current(owner).history(request.ids)


@app.post("/analyze")
def analyze(owner: Owner, request: Query):
    require_selection(owner, request)
    question = request.question.strip()
    result = rag_engine.analyze(owner, request.ids, request.mode, question, request.reasoning)
    label = {"compare": "Compare documents", "summary": "Summarize documents", "ask": ""}[request.mode]
    turn = sessions.Exchange(tuple(sorted(request.ids)), " · ".join(filter(None, (label, question))), result)
    sessions.current(owner).remember(turn)
    return result



@app.get("/library")
def library(owner: Owner, account: Account):
    return db.documents(account)


@app.post("/library/save")
def save(owner: Owner, account: Account, request: Selection):
    session = sessions.current(owner)
    docs = require_selection(owner, request)
    with session.lock:
        turns = list(session.messages)
    return {"saved": db.save(account, docs, turns)}


@app.post("/library/open")
def restore(owner: Owner, account: Account, request: Selection):
    session = sessions.current(owner)
    try:
        saved, turns = db.load(account, request.ids)
    except KeyError:
        raise HTTPException(404, "Saved document unavailable.") from None
    with session.lock:
        known = {doc.digest for doc in session.documents.values()}
        if len(known | {doc.digest for doc in saved}) > sessions.MAX_FILES:
            raise DocumentError("Remove a document before opening more files.")
        mapping = {doc.id: session.add(doc).id for doc in saved}
        for turn in turns:
            turn.ids = tuple(sorted(mapping[i] for i in turn.ids))
            session.remember(turn)
        return [dict(session.documents[local].info(), saved_id=remote)
                for remote, local in mapping.items()]


@app.delete("/library/{doc_id}")
def delete_saved(owner: Owner, account: Account, doc_id: UUID):
    if not db.remove(account, doc_id):
        raise HTTPException(404, "Saved document unavailable.")
    return {"deleted": True}
