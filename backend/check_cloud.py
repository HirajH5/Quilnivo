"""Explicit live checks using only a synthetic document and a unique test workspace."""
import argparse
from array import array
from uuid import uuid4

import httpx

from . import auth, db_manager, rag_engine, sessions
from .config import DIMENSIONS, ServiceError, ai_enabled


def check_ai(owner, doc):
    if not ai_enabled():
        raise ServiceError("Set ENABLE_WORKERS_AI=true, CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN.")
    question = "What is the launch code? Include its exact digits and a source citation."
    result = rag_engine.analyze(owner, [doc.id], "ask", question)
    if "71425" not in result["answer"] or not result["sources"] or not doc.vectors:
        raise ServiceError("Gemma did not return the expected cited answer.")
    return sessions.Exchange((doc.id,), question, result)


def check_library(doc, turn, initialize):
    config = auth.library_config()
    if not config:
        raise ServiceError("Set SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY and DATABASE_URL.")
    options = db_manager.connection_options()
    if not options.get("host", "").endswith((".pooler.supabase.com", ".supabase.co")):
        raise ServiceError("Use the hosted Supabase database URI for this check.")
    try:
        response = httpx.get(config["url"] + "/auth/v1/settings",
                             headers={"apikey": config["key"]}, timeout=10)
        response.raise_for_status()
        enabled = response.json()["external"]["email"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise ServiceError("Check the Supabase project URL and publishable key.") from None
    if not enabled:
        raise ServiceError("Enable the email provider in Supabase Auth.")
    print("PASS Supabase Auth settings and email provider")
    if initialize:
        db_manager.initialize()
    account = str(uuid4())
    if turn is None:
        doc.vectors = [array("f", [1.0] + [0.0] * (DIMENSIONS - 1))]
        turn = sessions.Exchange((doc.id,), "Test question", {"answer": "Test", "sources": []})
    saved_id = db_manager.save(account, [doc], [turn])[doc.id]
    try:
        docs, turns = db_manager.load(account, [saved_id])
        if (len(docs) != 1 or docs[0].sections != [list(s) for s in doc.sections]
                or docs[0].vectors != doc.vectors or len(turns) != 1
                or turns[0].ids != (saved_id,) or turns[0].id != turn.id
                or turns[0].question != turn.question or turns[0].result != turn.result):
            raise ServiceError("Saved document, vector or chat failed the round trip.")
        other = str(uuid4())
        try:
            db_manager.load(other, [saved_id])
        except KeyError:
            pass
        else:
            raise ServiceError("A different workspace could open the saved document.")
        if db_manager.remove(other, saved_id):
            raise ServiceError("A different workspace could delete the saved document.")
        db_manager.check_isolation(other, saved_id)
    finally:
        if not db_manager.remove(account, saved_id):
            raise ServiceError("Could not remove the synthetic test document.")
    print("PASS PostgreSQL document, pgvector, chat recovery, row isolation and cleanup")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ai", action="store_true", help="Run BGE-M3 and Gemma 4 on synthetic text")
    parser.add_argument("--library", action="store_true", help="Save, reopen and remove a test document")
    parser.add_argument("--initialize", action="store_true", help="Install the library schema first")
    args = parser.parse_args()
    if not (args.ai or args.library) or (args.initialize and not args.library):
        parser.error("Select --ai or --library or both. Use --initialize only with --library.")
    owner = uuid4().hex
    item = rag_engine.ingest(owner, "connection-check.txt", b"The launch code is 71425.", "")
    doc, = sessions.current(owner).selected([item["id"]])
    turn = None
    failed = False
    if args.ai:
        try:
            turn = check_ai(owner, doc)
            print("PASS BGE-M3 and Gemma 4 cited answer")
        except ServiceError as exc:
            print("Workers AI unavailable -", exc)
            failed = True
    if args.library:
        try:
            check_library(doc, turn, args.initialize)
        except ServiceError as exc:
            print("Library unavailable -", exc)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
