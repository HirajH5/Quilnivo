"""Local connectivity check. Never change the target database."""
import os

import psycopg
from psycopg.conninfo import conninfo_to_dict

from .config import ServiceError


def check(url):
    config = conninfo_to_dict(url)
    host = config.get("host", "localhost")
    if (host not in {"localhost", "127.0.0.1", "::1"} or "service" in config
            or config.get("hostaddr", "127.0.0.1") not in {"127.0.0.1", "::1"}):
        raise ServiceError("Local check requires a loopback host.")
    config["hostaddr"] = "::1" if host == "::1" else "127.0.0.1"
    config["host"] = host
    config["connect_timeout"] = 5
    with psycopg.connect(**config) as db:
        db.execute("SET TRANSACTION READ ONLY")
        print("PostgreSQL:", db.execute(
            "SELECT current_database(), current_user, current_setting('server_version'), inet_server_port()"
        ).fetchone())
        row = db.execute("SELECT default_version, installed_version FROM pg_available_extensions "
                         "WHERE name='vector'").fetchone()
        print("pgvector (available, enabled):", row)
        if row and row[1]:
            db.execute("SET LOCAL search_path TO public, extensions")
            distance = db.execute("SELECT '[1,0]'::vector <=> '[0,1]'::vector").fetchone()[0]
            if abs(distance - 1.0) > 1e-6:
                raise ServiceError("Unexpected cosine distance.")
            print("PASS: pgvector cosine distance =", distance)
        else:
            print("The vector extension is not enabled in this database.")


if __name__ == "__main__":
    try:
        check(os.getenv("DATABASE_URL", "postgresql://postgres@127.0.0.1:5432/postgres"))
    except psycopg.OperationalError as exc:
        raise SystemExit(str(exc)) from None
