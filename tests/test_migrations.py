import sqlite3

import pytest

import migrate


def tables(path):
    c = sqlite3.connect(path)
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}


def test_fresh_database_gets_full_schema(tmp_path):
    p = tmp_path / "fresh.db"
    assert migrate.run_migrations(p)[0] == "001_baseline.sql"
    t = tables(p)
    for name in ["users", "communities", "memberships", "posts", "jobs", "polls", "points_ledger",
                 "rewards", "reward_claims", "content_entries", "schema_migrations"]:
        assert name in t
    assert migrate.run_migrations(p) == []


def test_failed_migration_rolls_back(tmp_path, monkeypatch):
    mdir = tmp_path / "migrations"
    mdir.mkdir()
    (mdir / "001_ok.sql").write_text("CREATE TABLE a (id INTEGER);")
    (mdir / "002_bad.sql").write_text("CREATE TABLE b (id INTEGER); INSERT INTO missing VALUES (1);")
    monkeypatch.setattr(migrate, "MIGRATIONS_DIR", mdir)
    p = tmp_path / "x.db"
    with pytest.raises(sqlite3.OperationalError):
        migrate.run_migrations(p)
    assert "a" in tables(p) and "b" not in tables(p)
    applied = [r[0] for r in sqlite3.connect(p).execute("SELECT name FROM schema_migrations")]
    assert applied == ["001_ok.sql"]


def test_bad_filename_rejected(tmp_path, monkeypatch):
    mdir = tmp_path / "migrations"
    mdir.mkdir()
    (mdir / "add_stuff.sql").write_text("SELECT 1;")
    monkeypatch.setattr(migrate, "MIGRATIONS_DIR", mdir)
    with pytest.raises(RuntimeError):
        migrate.run_migrations(tmp_path / "y.db")
