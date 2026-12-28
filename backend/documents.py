"""Read untrusted documents into text sections with stable source locations."""
import io
import os
import re
import shutil
import subprocess
import tempfile
import threading
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import pdfplumber
import pypdfium2 as pdfium
from docx import Document
from docx.table import Table
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfplumber.utils.exceptions import PdfminerException
from PIL import Image

from .config import MAX_BYTES, MAX_CHARS, MAX_PAGES, DocumentError, ServiceError

# PDFium calls must not overlap in a process.
_pdf_lock = threading.Lock()


@dataclass
class Parsed:
    sections: list[tuple[str, str]] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    units: int = 0
    ocr_pages: int = 0
    size: int = 0

    def add(self, location, text):
        text = text.replace("\x00", "").strip()
        self.size += len(text)
        if self.size > MAX_CHARS:
            raise DocumentError("Too much text. Split the file into smaller documents.")
        if text:
            self.sections.append((location, text))

    def table(self, location, raw):
        rows = [[" ".join((v or "").split()) for v in row] for row in raw]
        rows = [row for row in rows if any(row)]
        if not rows or max(map(len, rows)) < 2:
            return
        tag = f"{location} · Table {len(self.tables) + 1}"
        self.tables.append({"location": tag, "rows": rows})
        header = " | ".join(rows[0])
        self.add(tag, header + "\n" + "\n".join(" | ".join(row) for row in rows[1:]))


def ocr(image: Image.Image) -> str:
    import tesserocr

    data = os.getenv("TESSDATA_PREFIX")
    if not data and Path(".local/eng.traineddata").is_file():
        data = str(Path(".local").resolve())
    try:
        with tesserocr.PyTessBaseAPI(lang=os.getenv("OCR_LANGUAGE", "eng"),
                                     **({"path": data} if data else {})) as engine:
            engine.SetImage(image.convert("RGB"))
            return engine.GetUTF8Text().strip()
    except RuntimeError as exc:
        raise ServiceError("OCR language data is unavailable on the server.") from exc


def _scan(raw, number, password):
    with _pdf_lock:
        pdf = pdfium.PdfDocument(raw, password=password or None)
        try:
            page = pdf[number]
            scale = min(3.0, 3000 / max(page.get_size()))
            image = page.render(scale=scale).to_pil().copy()
        finally:
            pdf.close()
    return ocr(image)


def _links(page):
    # Some annotations have no visible rectangle. Their URI still matters.
    for link in page.hyperlinks:
        uri = (link.get("uri") or "").strip()
        if not uri or not uri.isprintable() or len(uri) > 4096:
            continue
        try:
            target = urlsplit(uri)
        except ValueError:
            continue
        if target.scheme not in ("https", "http", "mailto"):
            continue
        if target.scheme != "mailto" and not target.hostname:
            continue
        box = tuple(link[key] for key in ("x0", "top", "x1", "bottom"))
        label = ""
        if link["width"] > 0 and link["height"] > 0:
            label = " ".join(page.crop(box, strict=False).extract_text().split())
        yield f"{label or 'Link'} — {uri}"


def _aligned_grid(rows):
    # Require repeated column boundaries and a numeric column, not dates in prose.
    if len(rows) < 3:
        return False
    layouts = Counter(tuple(i for i, value in enumerate(row) if value) for row in rows)
    columns, count = layouts.most_common(1)[0]
    if count < max(3, len(rows) * 0.75):
        return False
    return any(sum(bool(re.fullmatch(r"[+$€£₹(\-]?[\d,.]+[%)]?", row[i] or ""))
                   for row in rows) >= max(2, count - 1) for i in columns)


def _pdf(raw, password, result):
    with pdfplumber.open(io.BytesIO(raw), password=password or "") as pdf:
        result.units = len(pdf.pages)
        if result.units > MAX_PAGES:
            raise DocumentError(f"Maximum {MAX_PAGES} PDF pages per file.")
        for i, page in enumerate(pdf.pages):
            where = f"Page {i + 1}"
            text = page.extract_text() or ""
            large_image = any(im["width"] * im["height"] > page.width * page.height * 0.4
                              for im in page.images)
            if large_image and len(text.strip()) < 100:
                scanned = _scan(raw, i, password)
                result.ocr_pages += 1
                if scanned:
                    text = scanned if text.strip() in scanned else text + "\n" + scanned
            result.add(where, text)
            links = list(_links(page))
            if links:
                result.add(where + " · Links", "\n".join(links))
            # Try ruled cells first, then aligned borderless columns.
            grids = page.extract_tables()
            if not grids and page.chars:
                candidates = page.extract_tables({
                    "vertical_strategy": "text", "horizontal_strategy": "text",
                    "min_words_vertical": 3, "min_words_horizontal": 2,
                })
                for grid in candidates:
                    filled = [row for row in grid if sum(bool(v) for v in row) >= 2]
                    if _aligned_grid(filled):
                        grids.append(filled)
            for grid in grids:
                result.table(where, grid)
            page.close()


def _docx(raw, result):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if len(archive.filelist) > 2000 or sum(x.file_size for x in archive.filelist) > 50_000_000:
            raise DocumentError("The expanded Word file is too large.")
        if "word/document.xml" not in archive.namelist():
            raise DocumentError("Invalid Word document.")
    document = Document(io.BytesIO(raw))
    for i, block in enumerate(document.iter_inner_content(), 1):
        result.units = i
        if isinstance(block, Table):
            result.table(f"Block {i}", [[cell.text for cell in row.cells] for row in block.rows])
        else:
            result.add(f"Paragraph {i}", block.text)


def _convert_doc(raw):
    if not raw.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise DocumentError("Expected a Word 97–2003 DOC file.")
    tool = os.getenv("SOFFICE_PATH") or shutil.which("soffice") or shutil.which("libreoffice")
    if not tool:
        raise ServiceError("DOC conversion needs LibreOffice. Save as DOCX or configure SOFFICE_PATH.")
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        source = base / "input.doc"
        source.write_bytes(raw)
        try:
            subprocess.run([tool, "-env:UserInstallation=" + (base / "profile").as_uri(),
                            "--headless", "--norestore", "--convert-to", "docx",
                            "--outdir", directory, str(source)], timeout=60,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            target = source.with_suffix(".docx")
            if target.stat().st_size > MAX_BYTES:
                raise DocumentError("Converted DOC exceeds 10 MB.")
            return target.read_bytes()
        except (subprocess.SubprocessError, OSError) as exc:
            raise DocumentError("DOC conversion failed. Save as DOCX and try again.") from exc


def read_document(name: str, raw: bytes, password: str = "") -> Parsed:
    if not raw or len(raw) > MAX_BYTES:
        raise DocumentError("Choose a non-empty file of at most 10 MB.")
    kind = Path(name).suffix.lower()
    result = Parsed()
    try:
        if kind == ".pdf" and b"%PDF-" in raw[:1024]:
            _pdf(raw, password, result)
        elif kind in (".docx", ".doc"):
            _docx(_convert_doc(raw) if kind == ".doc" else raw, result)
        elif kind == ".txt":
            encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
            text = raw.decode(encoding)
            if "\x00" in text:
                raise DocumentError("Choose a valid text file.")
            lines = text.splitlines()
            result.units = len(lines)
            for i in range(0, len(lines), 30):
                result.add(f"Lines {i + 1}–{min(i + 30, len(lines))}", "\n".join(lines[i:i+30]))
        else:
            raise DocumentError("Choose a valid PDF, DOCX, DOC or TXT file.")
    except (DocumentError, ServiceError):
        raise
    except (PDFPasswordIncorrect, PdfminerException) as exc:
        if isinstance(exc, PDFPasswordIncorrect) or isinstance(exc.__context__, PDFPasswordIncorrect):
            raise DocumentError("This PDF needs a valid password.") from exc
        raise DocumentError("Could not read the PDF. Check its contents.") from exc
    except UnicodeError as exc:
        raise DocumentError("Save the text file as UTF-8 and try again.") from exc
    except Exception as exc:
        raise DocumentError("Could not read the file. Check its format and contents.") from exc
    if not result.sections:
        raise DocumentError("No readable text was found in this document.")
    return result
