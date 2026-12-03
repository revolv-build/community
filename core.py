"""Shared core: paths, database, markdown, email, tokens, user/community helpers and auth decorators.

Blueprints import what they need from here. Nothing in this module needs the Flask app object at
import time; init_app() wires the template filters, context processor and teardown onto the app.
"""
import json
import os
import re
import sqlite3
import urllib.error
import urllib.request
from datetime import datetime
from functools import wraps
from pathlib import Path

import bleach
import markdown as md_lib
from flask import abort, current_app, flash, g, redirect, session, url_for
from itsdangerous import URLSafeTimedSerializer
from markupsafe import Markup
from werkzeug.security import generate_password_hash

from migrate import run_migrations


APP_DIR = Path(__file__).parent
DB_PATH = Path(os.environ.get("COMMUNITY_DB_PATH") or APP_DIR / "data" / "community.db")

UPLOAD_DIR = Path(os.environ.get("COMMUNITY_UPLOAD_DIR") or APP_DIR / "uploads")
UPLOAD_DIR.mkdir(exist_ok=True)
ALLOWED_EXTENSIONS = {"pdf", "doc", "docx", "ppt", "pptx", "xls", "xlsx", "txt", "csv", "zip",
                      "png", "jpg", "jpeg", "gif", "svg", "mp4", "mov", "webm"}
MAX_UPLOAD_MB = 50

(APP_DIR / "data").mkdir(exist_ok=True)

# ── Markdown Rendering ────────────────────────────────────────────

ALLOWED_TAGS = [
    "p", "br", "strong", "em", "a", "ul", "ol", "li", "code", "pre",
    "blockquote", "h1", "h2", "h3", "h4", "img", "hr", "del", "table",
    "thead", "tbody", "tr", "th", "td",
]
ALLOWED_ATTRS = {
    "a": ["href", "title", "rel"],
    "img": ["src", "alt", "title"],
}

def render_markdown(text):
    """Convert Markdown to sanitised HTML."""
    if not text:
        return ""
    raw_html = md_lib.markdown(text, extensions=["fenced_code", "tables", "nl2br"])
    clean = bleach.clean(raw_html, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS)
    # Make links open in new tab
    clean = clean.replace("<a ", '<a target="_blank" rel="noopener" ')
    return Markup(clean)

def markdown_filter(text):
    return render_markdown(text)

def strip_markdown(text):
    """Remove markdown syntax for plain text previews."""
    if not text:
        return ""
    t = re.sub(r'\*\*(.+?)\*\*', r'\1', text)  # **bold**
    t = re.sub(r'\*(.+?)\*', r'\1', t)          # *italic*
    t = re.sub(r'__(.+?)__', r'\1', t)
    t = re.sub(r'_(.+?)_', r'\1', t)
    t = re.sub(r'#{1,6}\s*', '', t)              # headings
    t = re.sub(r'^\s*[-*+]\s+', '', t, flags=re.MULTILINE)  # list items
    t = re.sub(r'^\s*\d+\.\s+', '', t, flags=re.MULTILINE)  # numbered lists
    t = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', t)  # [links](url)
    t = re.sub(r'`{1,3}[^`]*`{1,3}', '', t)    # code
    t = re.sub(r'^>\s*', '', t, flags=re.MULTILINE)  # blockquotes
    t = re.sub(r'---+', '', t)                   # horizontal rules
    t = re.sub(r'\n{2,}', ' ', t)                # collapse newlines
    return t.strip()

def timeago_filter(dt_str):
    """Convert ISO datetime string to relative time like '3h ago'."""
    if not dt_str:
        return ""
    try:
        dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return dt_str[:10] if dt_str else ""
    now = datetime.utcnow()
    diff = now - dt
    seconds = int(diff.total_seconds())
    if seconds < 60:
        return "just now"
    elif seconds < 3600:
        m = seconds // 60
        return f"{m}m ago"
    elif seconds < 86400:
        h = seconds // 3600
        return f"{h}h ago"
    elif seconds < 604800:
        d = seconds // 86400
        return f"{d}d ago"
    elif seconds < 2592000:
        w = seconds // 604800
        return f"{w}w ago"
    else:
        return dt_str[:10]

# ── Email (Resend) ────────────────────────────────────────────────

RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
EMAIL_FROM = os.environ.get("EMAIL_FROM", "Community <noreply@revolv.uk>")

def send_email(to, subject, html_body):
    """Send email via Resend API. Returns True on success."""
    if not RESEND_API_KEY:
        print(f"[EMAIL SKIPPED — no API key] To: {to}, Subject: {subject}")
        return False
    payload = json.dumps({
        "from": EMAIL_FROM,
        "to": [to],
        "subject": subject,
        "html": html_body
    }).encode()
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=payload,
        headers={"Authorization": f"Bearer {RESEND_API_KEY}", "Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200
    except urllib.error.URLError as e:
        print(f"[EMAIL ERROR] {e}")
        return False
def _serializer():
    # Signed with the app's secret key: changing SECRET_KEY invalidates outstanding tokens.
    return URLSafeTimedSerializer(current_app.secret_key)

def generate_token(data, salt="default"):
    return _serializer().dumps(data, salt=salt)

def verify_token(token, salt="default", max_age=3600):
    try:
        return _serializer().loads(token, salt=salt, max_age=max_age)
    except Exception:
        return None

# ── Database ──────────────────────────────────────────────────────

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

def close_db(exc):
    db = g.pop("db", None)
    if db:
        db.close()

def init_db():
    """Bring the schema up to date (see migrate.py), then seed a first admin on an empty install."""
    run_migrations(DB_PATH)
    db = sqlite3.connect(str(DB_PATH))
    # Create default platform admin if no users exist
    row = db.execute("SELECT COUNT(*) FROM users").fetchone()
    if row[0] == 0:
        db.execute(
            "INSERT INTO users (name, email, password_hash, is_admin, created) VALUES (?, ?, ?, ?, ?)",
            ("Platform Admin", "admin@example.com", generate_password_hash("changeme"), 1, datetime.utcnow().isoformat())
        )
        print("Default platform admin created — email: admin@example.com  password: changeme")

    db.commit()
    db.close()

# ── Helpers ───────────────────────────────────────────────────────

def get_user_by_id(uid):
    return get_db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()

def get_user_by_email(email):
    return get_db().execute("SELECT * FROM users WHERE email = ? COLLATE NOCASE", (email,)).fetchone()

def current_user():
    uid = session.get("user_id")
    if uid:
        return get_user_by_id(uid)
    return None

def login_user(user):
    """Set session for user with session regeneration to prevent fixation."""
    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    session.permanent = True

def get_community_by_slug(slug):
    return get_db().execute("SELECT * FROM communities WHERE slug = ?", (slug,)).fetchone()

def get_membership(user_id, community_id):
    return get_db().execute(
        "SELECT * FROM memberships WHERE user_id = ? AND community_id = ?",
        (user_id, community_id)
    ).fetchone()

def get_user_communities(user_id):
    return get_db().execute("""
        SELECT c.*, m.role AS my_role
        FROM communities c JOIN memberships m ON c.id = m.community_id
        WHERE m.user_id = ?
        ORDER BY c.name
    """, (user_id,)).fetchall()

def slugify(text):
    slug = re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')
    return slug[:60]

def get_user_flair(user_id, community_id):
    """Calculate user flair based on post activity within the community."""
    db = get_db()
    # Get total posts by all users in this community
    all_users = db.execute("""
        SELECT user_id, COUNT(*) AS cnt FROM posts
        WHERE community_id = ? GROUP BY user_id ORDER BY cnt DESC
    """, (community_id,)).fetchall()
    if not all_users:
        return None
    total_users = len(all_users)
    if total_users < 2:
        return None
    # Find this user's rank
    for i, row in enumerate(all_users):
        if row["user_id"] == user_id:
            percentile = (i / total_users) * 100
            post_count = row["cnt"]
            if post_count == 0:
                return None
            if percentile <= 1:
                return "Top 1% Contributor"
            elif percentile <= 5:
                return "Top 5% Contributor"
            elif percentile <= 10:
                return "Top 10% Contributor"
            elif percentile <= 25:
                return "Top 25% Contributor"
            return None
    return None

def get_unread_notification_count(user_id, community_id):
    return get_db().execute(
        "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND community_id = ? AND is_read = 0",
        (user_id, community_id)
    ).fetchone()[0]

def avatar_html(user, size=22):
    """Generate avatar HTML — photo if available, initial letter if not."""
    if user and user.get("avatar_path") if isinstance(user, dict) else (user and user["avatar_path"] if user else None):
        path = user["avatar_path"] if not isinstance(user, dict) else user.get("avatar_path", "")
        if path:
            return Markup(f'<img src="/uploads/{path}" class="avatar-img" style="width:{size}px;height:{size}px;" />')
    name = user["name"] if user else "?"
    return Markup(f'<span class="qa-avatar" style="width:{size}px;height:{size}px;font-size:{max(10, size//2)}px;">{name[0].upper()}</span>')

def inject_globals():
    return dict(current_user=current_user(), avatar_html=avatar_html)

# ── Auth decorators ───────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("auth.login_page"))
        return f(*args, **kwargs)
    return decorated

def platform_admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        user = current_user()
        if not user or not user["is_admin"]:
            flash("Platform admin access required.", "error")
            return redirect("/dashboard")
        return f(*args, **kwargs)
    return decorated

def community_member_required(f):
    """Ensures user is a member of the community in the URL slug."""
    @wraps(f)
    def decorated(slug, *args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("auth.login_page"))
        community = get_community_by_slug(slug)
        if not community:
            abort(404)
        membership = get_membership(session["user_id"], community["id"])
        if not membership:
            flash("You're not a member of this community.", "error")
            return redirect("/dashboard")
        g.community = community
        g.membership = membership
        g.notif_count = get_unread_notification_count(session["user_id"], community["id"])
        return f(slug, *args, **kwargs)
    return decorated

def community_admin_required(f):
    """Ensures user is owner or admin of the community."""
    @wraps(f)
    def decorated(slug, *args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("auth.login_page"))
        community = get_community_by_slug(slug)
        if not community:
            abort(404)
        membership = get_membership(session["user_id"], community["id"])
        if not membership or membership["role"] not in ("owner", "admin"):
            flash("Admin access required.", "error")
            return redirect(f"/c/{slug}/")
        g.community = community
        g.membership = membership
        return f(slug, *args, **kwargs)
    return decorated

def _detect_video_embed(url):
    """Extract embed URL from YouTube, Vimeo, or Loom links."""
    if not url:
        return None
    url = url.strip()
    # YouTube
    if "youtube.com/watch" in url:
        vid = url.split("v=")[1].split("&")[0] if "v=" in url else None
        return f"https://www.youtube.com/embed/{vid}" if vid else None
    if "youtu.be/" in url:
        vid = url.split("youtu.be/")[1].split("?")[0]
        return f"https://www.youtube.com/embed/{vid}"
    # Vimeo
    if "vimeo.com/" in url:
        parts = url.rstrip("/").split("/")
        vid = parts[-1] if parts[-1].isdigit() else None
        return f"https://player.vimeo.com/video/{vid}" if vid else None
    # Loom
    if "loom.com/share/" in url:
        vid = url.split("loom.com/share/")[1].split("?")[0]
        return f"https://www.loom.com/embed/{vid}"
    return None


# ── Wiring ────────────────────────────────────────────────────────

def init_app(app):
    app.add_template_filter(markdown_filter, "markdown")
    app.add_template_filter(timeago_filter, "timeago")
    app.context_processor(inject_globals)
    app.teardown_appcontext(close_db)
