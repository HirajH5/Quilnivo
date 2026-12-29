"""Database and external network use are prohibited throughout these tests."""
import io
import json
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
    monkeypatch.setattr("backend.main._requests", {})
    monkeypatch.setattr(sessions, "_active", {})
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


@pytest.fixture
def resumes(monkeypatch):
    monkeypatch.setattr("backend.rag_engine.ai_enabled", lambda: True)
    c = client()
    ids = [upload(c, "A.txt", b"Built a Python pipeline for daily forecasts."),
           upload(c, "B.txt", b"Completed a Python tutorial. Built a React shop.")]
    return c, {"ids": ids, "mode": "compare", "question": "Which shows stronger Python skills?"}


def test_compare_uses_both_files_and_recovers_from_literal_fallback(resumes):
    c, data = resumes
    with patch.object(workers, "generate", side_effect=[FALLBACK, "Stronger project evidence in A [1] than B [2]."]) as generate:
        response = c.post("/analyze", json=data)
    assert response.status_code == 200
    result = response.json()
    assert result["reasoning"] == "analytical"
    assert [s["name"] for s in result["sources"]] == ["A.txt", "B.txt"]
    system, human = generate.call_args.args[0].to_messages()
    assert "Draw reasoned conclusions" in system.content
    assert "Python pipeline" in human.content and "React shop" in human.content
    assert "permits inference" in human.content
    assert c.post("/history", json={"ids": data["ids"]}).json()[0]["reasoning"] == "analytical"


def test_factual_override_and_invalid_reasoning(resumes):
    c, data = resumes
    with patch.object(workers, "generate", return_value=FALLBACK) as generate:
        answer = c.post("/analyze", json=dict(data, reasoning="factual")).json()
        assert answer == {"answer": FALLBACK, "sources": [], "reasoning": "factual"}
        assert "Report documented facts only" in generate.call_args.args[0].to_messages()[0].content
        assert c.post("/analyze", json=dict(data, reasoning="unknown")).status_code == 422
        assert generate.call_count == 1


def test_advisory_requires_cited_assessment_before_suggestions(resumes):
    c, data = resumes
    with patch.object(workers, "generate", side_effect=[
        "A project and tutorial.\nSuggestions\nAdd details [1] [2].",
        "A project [1] and tutorial [2].\n\n**Suggestions:**\nAdd measurable outcomes."
    ]) as generate:
        result = c.post("/analyze", json=dict(data, reasoning="advisory")).json()
    assert generate.call_count == 2
    assert result["reasoning"] == "advisory"
    assert "\nSuggestions\nAdd measurable outcomes." in result["answer"]


@pytest.mark.parametrize("bad", ["A alone [1].", "Unknown source [1] [2] [999].", "Uncited."])
def test_comparison_rejects_incomplete_citations(resumes, bad):
    c, data = resumes
    with patch.object(workers, "generate", return_value=bad) as generate:
        assert c.post("/analyze", json=data).status_code == 503
    assert generate.call_count == 2
    assert not c.post("/history", json={"ids": data["ids"]}).json()


def test_offline_has_no_invented_advice():
    c = client()
    key = upload(c)
    answer = c.post("/analyze", json={"ids": [key], "reasoning": "advisory", "question": "River"}).json()
    assert answer["reasoning"] == "excerpts"
    assert "River" in answer["answer"] and "Suggestions" not in answer["answer"]


def test_default_multi_file_ask_and_summary(resumes):
    c, data = resumes
    with patch.object(workers, "embed", side_effect=lambda batch: [[1.0]] * len(batch)), \
         patch.object(workers, "generate", return_value="Project [1], tutorial [2]."):
        assert c.post("/analyze", json=dict(data, mode="ask")).json()["reasoning"] == "analytical"
        assert c.post("/analyze", json=dict(data, mode="summary")).json()["reasoning"] == "factual"


def test_focused_comparison_keeps_relevant_late_passages(monkeypatch):
    monkeypatch.setattr("backend.rag_engine.ai_enabled", lambda: True)
    c = client()
    a = upload(c, "A.txt", (("Other details " * 3000) + "\n\nBuilt a forecasting pipeline").encode())
    b = upload(c, "B.txt", b"Forecasting tutorial")

    def embed(strings):
        return [[1., 0.] if "forecasting" in s else [0., 1.] for s in strings]

    def generate(prompt):
        evidence = json.loads(prompt.to_messages()[-1].content.split("Evidence (JSON):\n")[1])
        assert len(json.dumps(evidence)) < 24_000
        assert evidence[-1]["content"] == "Forecasting tutorial"
        hit = next(e for e in evidence if "pipeline" in e["content"])
        return f"Applied [{hit['sources'][0]}] versus coursework [{evidence[-1]['sources'][0]}]."

    with patch.object(workers, "embed", side_effect=embed), patch.object(workers, "generate", side_effect=generate):
        res = c.post("/analyze", json={"ids": [a, b], "mode": "compare", "question": "forecasting"})
        assert res.status_code == 200
        assert len(res.json()["sources"]) == 2


def test_full_compare_keeps_files_separate_during_reduction(monkeypatch):
    monkeypatch.setattr("backend.rag_engine.ai_enabled", lambda: True)
    c = client()
    first = upload(c, "long.txt", b"Applied Python project. " * 1400)
    second = upload(c, "short.txt", b"SQL course.")

    def generate(prompt):
        task, payload = prompt.to_messages()[-1].content.split("Evidence (JSON):\n")
        records = json.loads(payload)
        if "Condense" in task:
            assert len({r["file"] for r in records}) == 1
            return f"{records[0]['name']} [{records[0]['sources'][0]}]"
        assert {r["name"] for r in records} == {"long.txt", "short.txt"}
        return f"Project [1] and course [{records[-1]['sources'][0]}]."

    with patch.object(workers, "generate", side_effect=generate):
        response = c.post("/analyze", json={"ids": [first, second], "mode": "compare"})
        assert [s["name"] for s in response.json()["sources"]] == ["long.txt", "short.txt"]
