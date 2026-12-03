"""Shared test fixtures.

Every test gets its own copy of a seeded SQLite database and never touches data/ or uploads/.
Seed (ids are stable, see SEED): one community "test-club" with an owner, an admin, a member,
plus an outsider who belongs to nothing and a platform admin. All channels are switched on.
"""
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_TMP = Path(tempfile.mkdtemp(prefix="community-tests-"))

# Must be set before the app is imported: the app reads them at import time.
os.environ["COMMUNITY_DB_PATH"] = str(_TMP / "boot.db")
os.environ["COMMUNITY_UPLOAD_DIR"] = str(_TMP / "uploads")
os.environ["FLASK_ENV"] = "testing"
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["RESEND_API_KEY"] = ""  # never send real email from tests
sys.path.insert(0, str(ROOT))

from werkzeug.security import generate_password_hash  # noqa: E402

from migrate import run_migrations  # noqa: E402

PASSWORD = "correct-horse-battery"
NOW = "2026-12-01T12:00:00"

SEED = {
    "community": 1, "slug": "test-club",
    "owner": 1, "cadmin": 2, "member": 3, "outsider": 4, "padmin": 5,
    "post": 1, "post_by_member": 2, "draft": 3,
    "comment": 1, "reply": 2,
    "event": 1, "resource_link": 1, "resource_file": 2,
    "job": 1, "poll": 1, "reward": 1, "entry": 1,
}


def _build_template_db(path):
    run_migrations(path)
    db = sqlite3.connect(path)
    pw = generate_password_hash(PASSWORD)
    users = [
        (1, "Olive Owner", "owner@test.dev", 0),
        (2, "Adam Admin", "cadmin@test.dev", 0),
        (3, "Mia Member", "member@test.dev", 0),
        (4, "Otto Outsider", "outsider@test.dev", 0),
        (5, "Pat Platform", "padmin@test.dev", 1),
    ]
    for uid, name, email, is_admin in users:
        db.execute("INSERT INTO users (id, name, email, password_hash, is_admin, email_verified, created) "
                   "VALUES (?, ?, ?, ?, ?, 1, ?)", (uid, name, email, pw, is_admin, NOW))
    db.execute("""INSERT INTO communities (id, name, slug, description, owner_id, created, welcome_message,
                  channel_podcasts, channel_news, channel_blog, channel_newsletter, channel_jobs, announcement)
                  VALUES (1, 'Test Club', 'test-club', 'A club for tests', 1, ?, 'Welcome!', 1, 1, 1, 1, 1, 'Hello all')""",
               (NOW,))
    for uid, role in [(1, "owner"), (2, "admin"), (3, "member")]:
        db.execute("INSERT INTO memberships (user_id, community_id, role, joined) VALUES (?, 1, ?, ?)", (uid, role, NOW))
    db.executemany("INSERT INTO posts (id, community_id, user_id, title, body, category, is_draft, created, updated) "
                   "VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?)", [
                       (1, 1, "Owner's first post", "Some **markdown** body", "general", 0, NOW, NOW),
                       (2, 3, "Member question", "How do I @Olive?", "question", 0, NOW, NOW),
                       (3, 3, "Unfinished draft", "draft body", "", 1, NOW, NOW),
                   ])
    db.execute("INSERT INTO comments (id, post_id, user_id, body, created) VALUES (1, 1, 3, 'Great post', ?)", (NOW,))
    db.execute("INSERT INTO comments (id, post_id, user_id, body, parent_id, created) VALUES (2, 1, 1, 'Thanks', 1, ?)", (NOW,))
    db.execute("INSERT INTO votes (post_id, user_id, value, created) VALUES (1, 3, 1, ?)", (NOW,))
    db.execute("INSERT INTO comment_votes (comment_id, user_id, value, created) VALUES (1, 1, 1, ?)", (NOW,))
    db.execute("INSERT INTO comment_awards (comment_id, user_id, emoji, created) VALUES (1, 1, 'fire', ?)", (NOW,))
    db.execute("INSERT INTO bookmarks (post_id, user_id, created) VALUES (1, 3, ?)", (NOW,))
    db.execute("INSERT INTO follows (post_id, user_id, created) VALUES (1, 3, ?)", (NOW,))
    db.execute("INSERT INTO notifications (user_id, community_id, post_id, type, message, created) "
               "VALUES (3, 1, 1, 'comment', 'Olive replied', ?)", (NOW,))
    db.execute("""INSERT INTO events (id, community_id, user_id, title, description, event_date, event_time, end_time,
                  location, location_type, link, created, capacity, speakers, event_type)
                  VALUES (1, 1, 1, 'Monthly meetup', 'Come along', '2027-01-15', '18:00', '20:00',
                  'Online', 'online', 'https://example.com/meet', ?, 2, 'Olive', 'event')""", (NOW,))
    db.execute("INSERT INTO rsvps (event_id, user_id, status, created) VALUES (1, 3, 'going', ?)", (NOW,))
    db.execute("""INSERT INTO resources (id, community_id, user_id, title, description, resource_type, url, tags, created)
                  VALUES (1, 1, 1, 'Intro video', 'Watch this', 'video', 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
                  'intro,video', ?)""", (NOW,))
    db.execute("""INSERT INTO resources (id, community_id, user_id, title, resource_type, file_path, file_name, file_size, created)
                  VALUES (2, 1, 1, 'Guide PDF', 'file', '1/guide.pdf', 'guide.pdf', 9, ?)""", (NOW,))
    db.execute("""INSERT INTO jobs (id, community_id, user_id, title, company, location, remote_type, job_type, category,
                  salary_min, salary_max, description, apply_url, created)
                  VALUES (1, 1, 1, 'Editor', 'Acme', 'London', 'remote', 'full-time', 'Content', 30000, 40000,
                  'Edit things', 'https://example.com/apply', ?)""", (NOW,))
    db.execute("INSERT INTO polls (id, community_id, user_id, title, description, points_reward, created) "
               "VALUES (1, 1, 1, 'What do you want?', 'Tell us', 10, ?)", (NOW,))
    db.executemany("INSERT INTO poll_questions (id, poll_id, question, question_type, options, sort_order) VALUES (?, 1, ?, ?, ?, ?)", [
        (1, "Your favourite topic?", "text", "", 0),
        (2, "Pick one", "choice", "Video,Audio,Text", 1),
        (3, "Rate us", "rating", "", 2),
    ])
    db.execute("INSERT INTO points_ledger (user_id, community_id, amount, reason, created) VALUES (3, 1, 100, 'Seed', ?)", (NOW,))
    db.execute("INSERT INTO rewards (id, community_id, title, description, cost, quantity, created) "
               "VALUES (1, 1, 'Sticker pack', 'Nice stickers', 50, 5, ?)", (NOW,))
    db.execute("""INSERT INTO content_entries (id, community_id, user_id, channel, title, body, excerpt, created)
                  VALUES (1, 1, 1, 'blog', 'Launch post', 'We launched', 'Launch', ?)""", (NOW,))
    db.commit()
    db.close()


_TEMPLATE_DB = _TMP / "template.db"
_build_template_db(str(_TEMPLATE_DB))

import app as app_module  # noqa: E402

_upload_dir = Path(os.environ["COMMUNITY_UPLOAD_DIR"])


@pytest.fixture
def app(tmp_path):
    flask_app = app_module.app
    db_path = tmp_path / "test.db"
    shutil.copy(_TEMPLATE_DB, db_path)
    flask_app.config.update(
        TESTING=True,
        DATABASE=str(db_path),
        WTF_CSRF_ENABLED=False,
        SESSION_COOKIE_SECURE=False,
        RATELIMIT_ENABLED=False,
    )
    _limiter().enabled = False
    (_upload_dir / "1").mkdir(parents=True, exist_ok=True)
    (_upload_dir / "1" / "guide.pdf").write_bytes(b"%PDF-1.4\n")
    yield flask_app


def _limiter():
    lim = getattr(app_module, "limiter", None)
    if lim is None:
        from extensions import limiter as lim
    return lim


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def db(app):
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


@pytest.fixture
def login(client):
    """login("member") puts that seeded user in the client's session and returns the client."""
    def _login(who):
        uid = SEED[who]
        with client.session_transaction() as s:
            s.clear()
            s["user_id"] = uid
        return client
    return _login
