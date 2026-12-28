"""Verify provider contracts without contacting external services."""
import sys
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest

from backend import check_cloud, db_manager as db, sessions
from backend.config import DIMENSIONS, ServiceError


@pytest.fixture
def configured(monkeypatch):
    settings = {
        "ENABLE_WORKERS_AI": "true",
        "CLOUDFLARE_ACCOUNT_ID": "test",
        "CLOUDFLARE_API_TOKEN": "fixture-token",
        "SUPABASE_URL": "https://demo.supabase.co",
        "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_fixture",
        "DATABASE_URL": "postgresql://postgres.demo@region.pooler.supabase.com:5432/postgres",
    }
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr("psycopg.connect", Mock(side_effect=AssertionError("Unexpected database call")))


def test_supabase_connection_options(configured, monkeypatch):
    monkeypatch.delenv("PGSSLROOTCERT", raising=False)
    assert db.connection_options()["sslmode"] == "require"
    monkeypatch.setenv("PGSSLROOTCERT", "trusted-ca.crt")
    assert db.connection_options()["sslmode"] == "verify-full"
    monkeypatch.delenv("PGSSLROOTCERT")
    monkeypatch.setenv("DATABASE_URL", "postgresql://postgres@db.demo.supabase.co/postgres?sslmode=verify-full")
    assert db.connection_options()["sslmode"] == "verify-full"
    monkeypatch.setenv("SUPABASE_URL", "https://other.supabase.co")
    with pytest.raises(ServiceError, match="same project"):
        db.connection_options()


def test_gemma_request(configured, monkeypatch):
    def post(url, json, headers, timeout):
        assert headers["Authorization"] == "Bearer fixture-token"
        if url.endswith("/@cf/baai/bge-m3"):
            result = {"data": [[1.0] * DIMENSIONS for _ in json["text"]]}
        else:
            assert url.endswith("/@cf/google/gemma-4-26b-a4b-it")
            assert "71425" in json["messages"][-1]["content"]
            assert json["max_completion_tokens"] == 2400
            assert json["chat_template_kwargs"] == {"enable_thinking": False}
            result = {"choices": [{"message": {"content": "71425 [1]"}}]}
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"success": True, "result": result})
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(sys, "argv", ["check_cloud", "--ai"])
    assert check_cloud.main() == 0


def test_library_cleanup_on_failed_recovery(configured, monkeypatch):
    doc = sessions.Document("digest", "sample.txt", 1, 0, [], [], [("Line", "sample")])
    saved_id = uuid4()
    get = Mock(return_value=httpx.Response(200, request=httpx.Request("GET", "https://example.invalid"),
                                           json={"external": {"email": True}}))
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(db, "save", Mock(return_value={doc.id: saved_id}))
    monkeypatch.setattr(db, "load", Mock(return_value=([], [])))
    remove = Mock(return_value=True)
    monkeypatch.setattr(db, "remove", remove)
    with pytest.raises(ServiceError, match="round trip"):
        check_cloud.check_library(doc, None, False)
    remove.assert_called_once_with(db.save.call_args.args[0], saved_id)
