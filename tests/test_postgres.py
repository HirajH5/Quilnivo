"""Run against an explicitly configured disposable local PostgreSQL database only."""
import os
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from backend import auth, db_manager as db, rag_engine as rag
from backend.check_local import check
from backend.main import app
from backend.test_rag import pdf_fixture


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="Needs a local test database")
def test_local_database(monkeypatch):
    url = os.environ["TEST_DATABASE_URL"]
    check(url)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("ENABLE_WORKERS_AI", "false")
    db.initialize()
    client = TestClient(app)
    client.headers["Authorization"] = "Bearer " + uuid4().hex + uuid4().hex
    other = TestClient(app)
    other.headers["Authorization"] = "Bearer " + uuid4().hex + uuid4().hex

    def upload(name, raw):
        response = client.post("/documents", files={"file": (name, raw)})
        assert response.status_code == 200, response.text
        return response.json()["id"]

    pdf_fixture_bytes = pdf_fixture()
    first = upload("data.pdf", pdf_fixture_bytes)
    assert first == upload("copy.pdf", pdf_fixture_bytes)
    second = upload("data.txt", b"Sample new report")
    data = {"ids": [first, second]}
    assert len(client.get("/documents").json()) == 2
    assert other.get("/documents").json() == []
    assert other.get("/documents/" + first + "/text").status_code == 404
    assert other.post("/tables", json=data).status_code == 404
    assert other.delete("/documents/"+first).status_code == 404
    assert client.post("/tables", json=data).json()[0]["rows"][1][1] == "420"

    with patch.object(rag, "ai_enabled", return_value=True), patch.object(
        rag.workers, "embed", side_effect=lambda texts: [[1.] + [0.]*1023 for _ in texts]
    ), patch.object(rag.workers, "generate", return_value="Report [1]"):
        response = client.post("/analyze", json=dict(data, question="Find the report"))
        assert response.status_code == 200, response.text
    user = str(uuid4())
    app.dependency_overrides[auth.optional_account] = lambda: user
    try:
        assert client.get("/library").json() == []
        result = client.post("/library/save", json=data)
        assert result.status_code == 200, result.text
        mapping = result.json()["saved"]
        assert client.post("/library/save", json=data).json()["saved"] == mapping
        with db.connection() as conn:
            assert conn.execute("SELECT count(embedding) AS count FROM analyzer.chunks "
                                "WHERE document_id=%s", (UUID(mapping[first]),)).fetchone()["count"] >= 2
        assert other.post("/library/open", json={"ids":list(mapping.values())}).status_code == 200
        assert len(other.post("/history", json={"ids":list(mapping.values())}).json()) == 1
        assert not db.documents(str(uuid4()))
    finally:
        for doc in db.documents(user):
            db.remove(user, doc["id"])
        app.dependency_overrides.clear()
