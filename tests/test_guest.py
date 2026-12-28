"""Database and external network use are prohibited throughout these tests."""
import io
import secrets
from copy import deepcopy
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from backend import auth, db_manager as db, sessions, workers
from backend.documents import read_document
from backend.main import app
from backend.rag_engine import FALLBACK
from backend.test_rag import pdf_fixture


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setenv("ENABLE_WORKERS_AI", "false")
    monkeypatch.setenv("DATABASE_URL", "postgresql://unreachable.invalid/db")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    with patch("psycopg.connect", side_effect=AssertionError("Database called")), \
         patch("httpx.get", side_effect=AssertionError("Auth service called")), \
         patch("httpx.post", side_effect=AssertionError("Cloud service called")):
        yield
    app.dependency_overrides.clear()


def client():
    return TestClient(app, headers={"Authorization": "Bearer " + secrets.token_hex(32)})


def upload(c, name="notes.txt", data=b"The winning team is River."):
    response = c.post("/documents", files={"file": (name, data)})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def test_guest_lifecycle():
    a, b = client(), client()
    first = upload(a)
    assert upload(a) == first
    second = upload(a, "report.pdf", pdf_fixture())
    assert len(a.get("/documents").json()) == 2
    selection = {"ids": [first, second]}
    assert a.post("/tables", json=selection).json()[0]["rows"][1][1] == "420"
    assert b.get("/documents").json() == []
    assert b.get("/documents/"+first+"/text").status_code == 404
    assert b.post("/history", json=selection).status_code == 404
    assert b.delete("/documents/"+first).status_code == 404
    for mode in ("ask", "summary", "compare"):
        data = dict(selection, mode=mode, question="River" if mode=="ask" else "")
        answer = a.post("/analyze", json=data)
        assert answer.status_code == 200
        assert {s["name"] for s in answer.json()["sources"]} == {"notes.txt", "report.pdf"}
    assert len(a.post("/history",json={"ids":[second,first]}).json()) == 3
    assert a.post("/history",json={"ids":[first]}).json() == []
    assert a.post("/analyze",json={"ids":[first],"question":"Saturn"}).json()["answer"] == FALLBACK
    assert a.post("/analyze",json={"ids":[first],"mode":"compare"}).status_code == 422
    assert a.delete("/documents/"+first).status_code == 200
    assert a.delete("/session").status_code == 200
    assert a.get("/documents").json() == []


def test_expiry(monkeypatch):
    a = client()
    upload(a)
    now = sessions.monotonic()
    monkeypatch.setattr(sessions, "monotonic", lambda: now+sessions.IDLE_SECONDS+1)
    assert a.get("/documents").json() == []


def test_links_and_borderless_table():
    data = io.BytesIO()
    canvas = Canvas(data)
    canvas.drawString(20, 750, "Project")
    canvas.linkURL("https://example.org/docs", (20,740,90,770))
    canvas.linkURL("javascript:void(0)", (20,740,90,770))
    for index, (label, count) in enumerate([("Team","Count"), ("River","42"), ("Peak","12")]):
        canvas.drawString(20, 600-index*30, label)
        canvas.drawString(200, 600-index*30, count)
    canvas.save()
    parsed = read_document("test.pdf", data.getvalue())
    assert "https://example.org/docs" in parsed.sections[1][1]
    assert "javascript:" not in str(parsed.sections)
    assert parsed.tables[0]["rows"][-1] == ["Peak","12"]


def test_no_library_without_verified_account():
    a = client()
    key = upload(a)
    assert a.get("/library").status_code == 401
    assert a.post("/library/save",json={"ids":[key]}).status_code == 401
    assert a.get("/library",headers={"X-Library-Token":"guest"}).status_code == 503
    assert a.get("/documents").json()[0]["id"] == key


def test_library_boundary_and_restored_conversation():
    user = str(uuid4())
    app.dependency_overrides[auth.optional_account] = lambda: user
    a, b = client(), client()
    key = upload(a)
    data = {"ids":[key]}
    a.post("/analyze",json=dict(data,question="River"))
    remote = uuid4()
    with patch.object(db, "save", return_value={UUID(key):remote}) as save:
        response = a.post("/library/save",json=data)
        assert response.json()["saved"] == {key:str(remote)}
        account, docs, turns = save.call_args.args
        assert account == user and len(turns)==1
    docs, turns = deepcopy((docs, turns))
    docs[0].id = remote
    turns[0].ids = (remote,)
    with patch.object(db, "load", return_value=(docs,turns)), \
         patch("backend.rag_engine.read_document", side_effect=AssertionError("reparsed")):
        opened = b.post("/library/open",json={"ids":[str(remote)]}).json()
        assert opened[0]["saved_id"] == str(remote)
        assert b.post("/history",json={"ids":[opened[0]["id"]]}).json()==a.post("/history",json=data).json()
    app.dependency_overrides[auth.optional_account] = lambda: str(uuid4())
    assert b.get("/library").status_code == 403


def test_cloud_path_uses_only_session_memory(monkeypatch):
    a = client()
    key = upload(a)
    monkeypatch.setenv("ENABLE_WORKERS_AI", "true")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID","fixture")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN","fixture")
    with patch.object(workers,"embed",side_effect=lambda strings:[[1.,0.] for _ in strings]) as embed, \
         patch.object(workers,"generate",return_value="River [1]") as generate:
        for q in ("Which team won?", "What was its name?"):
            result = a.post("/analyze",json={"ids":[key],"question":q}).json()
            assert result["sources"][0]["location"].startswith("Lines")
        assert embed.call_count==3
        assert "Which team won?" in generate.call_args.args[0].to_messages()[-1].content
