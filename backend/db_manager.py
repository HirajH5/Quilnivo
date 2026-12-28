"""Server-only PostgreSQL access. Library operations use the verified Supabase account ID."""
import json
import os
from array import array
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .config import ServiceError
from .sessions import Document, Exchange


def connection_options():
    url = os.getenv("DATABASE_URL")
    if not url:
        raise ServiceError("The saved library is not configured.")
    try:
        options = conninfo_to_dict(url)
    except psycopg.Error:
        raise ServiceError("Invalid DATABASE_URL. Check the URI and password encoding.") from None
    host = options.get("host", "")
    if host.endswith((".pooler.supabase.com", ".supabase.co")):
        ca = options.get("sslrootcert") or os.getenv("PGSSLROOTCERT")
        if ca:
            options["sslrootcert"] = ca if ca == "system" else str(Path(__file__).resolve().parents[1] / ca)
            options["sslmode"] = "verify-full"
        elif options.get("sslmode") not in {"verify-ca", "verify-full"}:
            options["sslmode"] = "require"
        project = os.getenv("SUPABASE_URL", "").rstrip("/")
        if project.startswith("https://") and project.endswith(".supabase.co"):
            ref = project.removeprefix("https://").split(".")[0]
            target = (options.get("user", "").rpartition(".")[2]
                      if host.endswith(".pooler.supabase.com") else host.split(".")[1])
            if target != ref:
                raise ServiceError("DATABASE_URL and SUPABASE_URL must use the same project.")
    return options


@contextmanager
def connection(account=None):
    options = connection_options()
    options.update(connect_timeout=6, prepare_threshold=None, row_factory=dict_row)
    try:
        with psycopg.connect(**options) as db:
            db.execute("SET LOCAL search_path TO public, extensions")
            if account is not None:
                db.execute("SET LOCAL ROLE quillnivo_runtime")
                db.execute("SELECT set_config('quillnivo.account', %s, true)", (str(UUID(account)),))
            yield db
    except psycopg.Error as exc:
        raise ServiceError("Database unavailable. Check the connection and schema.") from exc


def initialize():
    with connection() as db:
        db.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))


FIELDS = "id, name, units, ocr_pages, jsonb_array_length(tables) AS table_count"


def documents(owner):
    with connection(owner) as db:
        return db.execute(f"SELECT {FIELDS} FROM analyzer.documents WHERE workspace=%s "
                          "ORDER BY created_at", (owner,)).fetchall()


def save(account, docs, messages):
    """Persist the selected files and only conversations covered by that selection."""
    mapping = {}
    with connection(account) as db:
        for doc in sorted(docs, key=lambda item: item.digest):
            row = db.execute(
                "INSERT INTO analyzer.documents(workspace,name,digest,units,ocr_pages,tables,sections) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(workspace,digest) DO UPDATE "
                "SET sections=excluded.sections, tables=excluded.tables, units=excluded.units, "
                "ocr_pages=excluded.ocr_pages RETURNING id",
                (account, doc.name, doc.digest, doc.units, doc.ocr_pages, Jsonb(doc.tables),
                 Jsonb(doc.sections))).fetchone()
            mapping[doc.id] = row["id"]
            with db.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO analyzer.chunks(document_id,position,location,content,embedding) "
                    "VALUES(%s,%s,%s,%s,%s::vector) ON CONFLICT(document_id,position) DO UPDATE "
                    "SET embedding=CASE WHEN analyzer.chunks.content=excluded.content THEN "
                    "coalesce(excluded.embedding, analyzer.chunks.embedding) ELSE excluded.embedding END, "
                    "content=excluded.content, location=excluded.location",
                    [(row["id"], i, loc, text, json.dumps(list(doc.vectors[i])) if doc.vectors else None)
                     for i, (loc, text) in enumerate(doc.chunks)])
            db.execute("DELETE FROM analyzer.chunks WHERE document_id=%s AND position >= %s",
                       (row["id"], len(doc.chunks)))
        for turn in messages:
            if set(turn.ids) <= mapping.keys():
                ids = sorted(mapping[i] for i in turn.ids)
                db.execute("INSERT INTO analyzer.conversations(workspace,document_ids,question,result,turn_id) "
                           "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (workspace,turn_id) DO NOTHING",
                           (account, ids, turn.question, Jsonb(turn.result), turn.id))
    return mapping


def load(account, ids):
    """Rehydrate stored passages, embeddings and conversations without extraction."""
    docs = []
    with connection(account) as db:
        rows = db.execute("SELECT * FROM analyzer.documents WHERE workspace=%s AND id=ANY(%s) "
                          "ORDER BY created_at FOR SHARE", (account, ids)).fetchall()
        if len(rows) != len(ids):
            raise KeyError("Unavailable document")
        for row in rows:
            data = db.execute("SELECT location,content,embedding::text AS vec FROM analyzer.chunks "
                              "WHERE document_id=%s ORDER BY position", (row["id"],)).fetchall()
            chunks = [(r["location"], r["content"]) for r in data]
            vectors = ([array("f", json.loads(r["vec"])) for r in data]
                       if all(r["vec"] for r in data) else None)
            docs.append(Document(row["digest"], row["name"], row["units"], row["ocr_pages"],
                                 row["tables"], row["sections"] or chunks, chunks, vectors, row["id"]))
        history = db.execute(
            "SELECT document_ids,question,result,turn_id FROM analyzer.conversations "
            "WHERE workspace=%s AND document_ids <@ %s::uuid[] ORDER BY id DESC LIMIT 100",
            (account, ids)).fetchall()
    return docs, [Exchange(tuple(row["document_ids"]), row["question"], row["result"], row["turn_id"])
                  for row in reversed(history)]


def remove(owner, doc_id):
    with connection(owner) as db:
        deleted = db.execute("DELETE FROM analyzer.documents WHERE workspace=%s AND id=%s",
                             (owner, doc_id)).rowcount
        if deleted:
            db.execute("DELETE FROM analyzer.conversations WHERE workspace=%s AND %s=ANY(document_ids)",
                       (owner, doc_id))
        return bool(deleted)


def check_isolation(other, test_document):
    """Check database policy enforcement for one synthetic document, independently of API filters."""
    with connection(other) as db:
        checks = db.execute("""
            SELECT row_security_active('analyzer.documents') AND
                   row_security_active('analyzer.chunks') AND
                   row_security_active('analyzer.conversations') AS protected,
                   EXISTS (SELECT 1 FROM analyzer.documents WHERE id = %s) OR
                   EXISTS (SELECT 1 FROM analyzer.chunks WHERE document_id = %s) OR
                   EXISTS (SELECT 1 FROM analyzer.conversations WHERE %s = ANY(document_ids)) AS visible
        """, (test_document, test_document, test_document)).fetchone()
        if not checks["protected"] or checks["visible"]:
            raise ServiceError("The database did not enforce workspace isolation.")


if __name__ == "__main__":
    initialize()
    print("Document schema initialized.")
