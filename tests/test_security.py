"""Offline acceptance tests for guest, library, and provider failure boundaries."""
import secrets
import sys
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import auth, db_manager as db, main, sessions, workers
from backend.config import ServiceError


def client():
    return TestClient(main.app, headers={"Authorization": "Bearer " + secrets.token_hex(32)})


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.setattr(main, "_requests", {})
    monkeypatch.setattr(sessions, "_active", {})
    monkeypatch.setenv("DATABASE_URL", "postgresql://unreachable.invalid/example")
    monkeypatch.setenv("SUPABASE_URL", "https://test.invalid")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    monkeypatch.setenv("ENABLE_WORKERS_AI", "false")
    for name in ("psycopg.connect", "httpx.get", "httpx.post"):
        monkeypatch.setattr(name, Mock(side_effect=AssertionError("Unexpected network access")))
    yield
    main.app.dependency_overrides.clear()


def upload(c):
    result = c.post("/documents", files={"file": ("report.txt", b"Private workshop in May.")})
    assert result.status_code == 200
    return result.json()["id"]


def test_pdf_and_ocr_do_not_require_imagemath(monkeypatch):
    """Keep the affected Pillow arithmetic extension out of document handling."""
    from backend.test_rag import pdf_fixture

    for module in ("PIL.ImageMath", "PIL._imagingmath"):
        assert module not in sys.modules
        monkeypatch.setitem(sys.modules, module, None)
    c = client()
    for scanned in (False, True):
        result = c.post("/documents", files={"file": ("report.pdf", pdf_fixture(scan=scanned))})
        assert result.status_code == 200
        assert result.json()["ocr_pages"] == int(scanned)


def private_requests(c, doc):
    selection = {"ids": [doc]}
    return [
        c.get("/documents"), c.get(f"/documents/{doc}/text"),
        c.post("/documents", files={"file": ("new.txt", b"New document")}),
        c.post("/tables", json=selection), c.post("/history", json=selection),
        c.post("/analyze", json=dict(selection, question="When?")),
        c.delete(f"/documents/{doc}"), c.delete("/session")
    ]


def library_requests(c):
    doc = str(uuid4())
    return [c.get("/library"), c.post("/library/save", json={"ids": [doc]}),
            c.post("/library/open", json={"ids": [doc]}), c.delete(f"/library/{doc}")]


def test_private_routes_require_workspace_key():
    c = TestClient(main.app)
    for response in private_requests(c, str(uuid4())) + library_requests(c):
        assert response.status_code == 401
        assert response.headers["cache-control"] == "no-store"


def test_bound_workspace_requires_matching_user(monkeypatch):
    c = client()
    doc = upload(c)
    user, other = str(uuid4()), str(uuid4())
    monkeypatch.setattr(db, "documents", lambda owner: [])
    monkeypatch.setattr(auth, "account", lambda token: user if token == "first" else other)
    c.headers["X-Library-Token"] = "first"
    assert c.get("/library").status_code == 200
    del c.headers["X-Library-Token"]
    assert all(r.status_code == 403 for r in private_requests(c, doc))
    assert all(r.status_code == 401 for r in library_requests(c))
    c.headers["X-Library-Token"] = "other"
    assert all(r.status_code == 403 for r in private_requests(c, doc) + library_requests(c))
    c.headers["X-Library-Token"] = "first"
    assert c.get(f"/documents/{doc}/text").status_code == 200
    assert c.delete("/session").status_code == 200
    assert c.get("/documents").json() == []


@pytest.mark.parametrize("status,body,expected", [
    (401, {}, 401), (403, {}, 401), (500, {}, 503), (200, [], 503),
    (200, {"id": "invalid", "role": "authenticated"}, 503),
    (200, {"id": str(uuid4()), "role": "authenticated", "is_anonymous": True}, 403),
    (200, {"id": str(uuid4()), "role": "anon"}, 403),
])
def test_unverified_requests_never_read_library(monkeypatch, status, body, expected):
    c = client()
    c.headers["X-Library-Token"] = "fixture"
    monkeypatch.setattr(httpx, "get", Mock(return_value=httpx.Response(
        status, json=body, request=httpx.Request("GET", "https://test.invalid"))))
    assert all(r.status_code == expected for r in library_requests(c))
    assert c.get("/documents").status_code == expected


def test_auth_and_database_outages(monkeypatch):
    c = client()
    doc = upload(c)
    c.headers["X-Library-Token"] = "fixture"
    monkeypatch.setattr(httpx, "get", Mock(side_effect=httpx.ReadTimeout("private diagnostic")))
    response = c.get("/library")
    assert response.status_code == 503 and "private diagnostic" not in response.text
    user = str(uuid4())
    monkeypatch.setattr(auth, "account", lambda token: user)
    monkeypatch.setattr("psycopg.connect", Mock(side_effect=db.psycopg.OperationalError("private diagnostic")))
    for response in [c.get("/library"), c.post("/library/save", json={"ids": [doc]}),
                     c.post("/library/open", json={"ids": [doc]}), c.delete(f"/library/{doc}")]:
        assert response.status_code == 503 and "private diagnostic" not in response.text
    assert c.get(f"/documents/{doc}/text").status_code == 200


def test_validation_cache_cors_and_limits(monkeypatch):
    c = client()
    doc = upload(c)
    response = c.post("/history", json={"ids": [doc], "account": "sensitive-value"})
    assert response.status_code == 422 and "sensitive-value" not in response.text
    assert c.post("/history", json={"ids": [doc, doc]}).status_code == 404
    assert c.post("/history", json={"ids": ["a" * 33000]}).status_code == 413
    assert c.get("/health").json()["library"]["key"] == "sb_publishable_test"
    assert "DATABASE_URL" not in c.get("/health").text
    for origin, status in [("https://untrusted.invalid", 400), (main.origins[0], 200)]:
        response = c.options("/library", headers={"Origin": origin, "Access-Control-Request-Method": "GET"})
        assert response.status_code == status
    monkeypatch.setattr(main, "monotonic", lambda: 120)
    monkeypatch.setattr(main, "_window", 2)
    monkeypatch.setattr(main, "_requests", {"testclient": [30, 30]})
    assert c.post("/analyze", json={"ids": [doc], "question": "May"}).status_code == 429
    monkeypatch.setattr(main, "monotonic", lambda: 181)
    assert c.post("/analyze", json={"ids": [doc], "question": "May"}).status_code == 200


def test_workers_failure_does_not_commit_chat(monkeypatch):
    c = client()
    doc = upload(c)
    monkeypatch.setenv("ENABLE_WORKERS_AI", "true")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "test")
    selection = {"ids": [doc]}
    for status in [401, 403, 429, 503]:
        monkeypatch.setattr(httpx, "post", Mock(return_value=httpx.Response(
            status, text="sensitive", request=httpx.Request("POST", "https://test.invalid"))))
        reply = c.post("/analyze", json=dict(selection, question="When?"))
        assert reply.status_code == 503 and "sensitive" not in reply.text
    monkeypatch.setattr(workers, "generate", Mock(side_effect=ServiceError("Model offline.")))
    assert c.post("/analyze", json=dict(selection, mode="summary")).status_code == 503
    assert c.post("/history", json=selection).json() == []
    monkeypatch.setenv("ENABLE_WORKERS_AI", "false")
    assert c.post("/analyze", json=dict(selection, question="May")).status_code == 200
