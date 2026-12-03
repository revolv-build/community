"""Numbered SQL migrations.

Files live in migrations/ as NNN_description.sql and run once each, in number order.
Applied versions are recorded in the schema_migrations table, so a migration may use
plain ALTER TABLE: it will never run twice.

Gunicorn runs several workers that all import the app at boot, so the runner holds an
exclusive file lock while it works: the first worker applies anything pending, the rest
wait and then find nothing to do.

Rules:
  - Never edit or renumber a migration once it is on main. Add a new one instead.
  - Keep each file self-contained SQL. Data fixes are fine; keep them idempotent if you can.
  - Run by hand with: python3 migrate.py   (prints what it applied)
"""
import fcntl
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_NAME = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")


def pending_files(applied):
    files = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        m = _NAME.match(path.name)
        if not m:
            raise RuntimeError(f"Bad migration filename: {path.name} (want NNN_description.sql)")
        if m.group(1) not in applied:
            files.append((m.group(1), path))
    versions = [v for v, _ in files]
    if len(versions) != len(set(versions)):
        raise RuntimeError("Two migrations share a number")
    return files


def run_migrations(db_path, verbose=False):
    """Apply pending migrations to the database at db_path. Returns the versions applied."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = db_path.parent / f".{db_path.name}.migrate.lock"
    with open(lock_path, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        db = sqlite3.connect(str(db_path))
        try:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                name    TEXT NOT NULL,
                applied TEXT NOT NULL
            )""")
            db.commit()
            applied = {r[0] for r in db.execute("SELECT version FROM schema_migrations")}
            done = []
            for version, path in pending_files(applied):
                sql = path.read_text()
                # executescript commits any open transaction first, then runs the file.
                # Wrap the file and its bookkeeping row in one transaction so a failure
                # leaves the migration unrecorded and rolled back.
                try:
                    db.executescript(
                        "BEGIN;\n" + sql + "\n;INSERT INTO schema_migrations (version, name, applied) VALUES ("
                        + f"'{version}', '{path.name}', '{datetime.now(timezone.utc).isoformat(timespec='seconds')}');\nCOMMIT;"
                    )
                except Exception:
                    if db.in_transaction:
                        db.rollback()
                    raise
                done.append(path.name)
                if verbose:
                    print(f"applied {path.name}")
            return done
        finally:
            db.close()
            fcntl.flock(lock, fcntl.LOCK_UN)


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    target = os.environ.get("COMMUNITY_DB_PATH") or str(Path(__file__).parent / "data" / "community.db")
    applied = run_migrations(target, verbose=True)
    print(f"{len(applied)} migration(s) applied to {target}" if applied else f"Up to date: {target}")
