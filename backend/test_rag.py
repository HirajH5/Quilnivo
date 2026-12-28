"""Synthetic fixtures only. These tests never call a model service."""
import io
from unittest.mock import patch

import pytest
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from . import rag_engine as rag, workers
from .config import DocumentError, ServiceError
from .documents import read_document
from .main import app


def pdf_fixture(scan=False, password=None):
    out = io.BytesIO()
    canvas = Canvas(out, pagesize=(500, 500), encrypt=password)
    if scan:
        image = Image.new("RGB", (1000, 1000), "white")
        ImageDraw.Draw(image).text((30, 100), "PROJECT ALPHA", fill="black",
                                   font=ImageFont.load_default(size=75))
        canvas.drawImage(ImageReader(image), 0, 0, 500, 500)
    else:
        canvas.drawString(10, 470, "Quarterly report")
        canvas.showPage()
        canvas.grid([50, 170, 290], [100, 150, 200])
        for i, row in enumerate([["Team", "Units"], ["River", "420"]]):
            for j, value in enumerate(row):
                canvas.drawString(60 + j * 120, 170 - 50 * i, value)
    canvas.save()
    return out.getvalue()


def test_pdf_table_and_sources():
    parsed = read_document("test.pdf", pdf_fixture())
    assert parsed.units == 2
    assert parsed.tables[0]["rows"][1] == ["River", "420"]
    assert parsed.tables[0]["location"] == "Page 2 · Table 1"


def test_pdf_password():
    data = pdf_fixture(password="sample")
    with pytest.raises(DocumentError, match="password"):
        read_document("sample.pdf", data)
    assert read_document("sample.pdf", data, "sample").units == 2


def test_scan():
    parsed = read_document("scan.pdf", pdf_fixture(scan=True))
    assert parsed.ocr_pages == 1
    assert "ALPHA" in parsed.sections[0][1]


def test_word():
    output = io.BytesIO()
    document = Document()
    document.add_paragraph("Project plan")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Team"
    table.cell(0, 1).text = "Units"
    document.save(output)
    parsed = read_document("test.DOCX", output.getvalue())
    assert parsed.sections[0] == ("Paragraph 1", "Project plan")
    assert parsed.tables[0]["rows"] == [["Team", "Units"]]


@pytest.mark.parametrize("name,raw", [("bad.doc", b"wrong"), ("bad.pdf", b"fake"),
                                       ("bad.docx", b"abc"), ("empty.txt", b" "), ("bad.exe", b"abc")])
def test_invalid(name, raw):
    with pytest.raises(DocumentError):
        read_document(name, raw)


def test_text():
    parsed = read_document("notes.txt", ("Notes\n" * 62).encode("utf-16"))
    assert rag.split(parsed)[-1][0] == "Lines 61–62"


def test_disabled(monkeypatch):
    monkeypatch.setenv("ENABLE_WORKERS_AI", "false")
    with patch("httpx.post") as network, pytest.raises(ServiceError):
        workers.embed(["sample"])
    network.assert_not_called()


def test_contract():
    with patch.object(workers, "_run", return_value={"data": [[1.0]*1024]}):
        assert len(workers.embed(["sample"])[0]) == 1024
    with patch.object(workers, "_run", return_value={"choices": [{"message": {"content": "Test [1]"}}]}):
        assert rag._call("Explain", []) == "Test [1]"


def test_summary_covers_all_groups(monkeypatch):
    monkeypatch.setattr(rag, "BUDGET", 600)
    items = [{"sources": [i], "content": "x"*300} for i in range(1, 4)]
    with patch.object(rag, "_call", side_effect=["First [1]", "Second [2]", "Third [3]"]):
        assert [x["sources"][0] for x in rag._reduce(items)] == [1, 2, 3]


def test_references(monkeypatch):
    monkeypatch.setattr(rag, "ai_enabled", lambda: True)
    monkeypatch.setattr(rag.sessions, "passages", lambda owner, doc: [
        {"name": doc, "content": "report", "location": "Page 1"}])
    with patch.object(rag, "_call", return_value="Same [1] [2]"):
        result = rag.analyze("user", ["a", "b"], "compare", "")
        assert [s["name"] for s in result["sources"]] == ["a", "b"]
    with patch.object(rag, "_call", return_value="Bad [99]"), pytest.raises(ServiceError):
        rag.analyze("user", ["a"], "summary", "")
    with patch.object(rag, "_call", return_value=rag.FALLBACK):
        assert rag.analyze("user", ["a"], "summary", "")["sources"] == []


def test_auth():
    assert TestClient(app).get("/documents").status_code == 401
