"""Platform pages outside any community: dashboard, create/join a community, legal pages, screenshots."""
import json
import subprocess
import sys

from datetime import datetime
from flask import Blueprint, abort, flash, redirect, render_template, request, session

from core import APP_DIR, get_community_by_slug, get_db, get_membership, get_user_communities, login_required, slugify

bp = Blueprint("platform", __name__)

# ── Platform: Dashboard ──────────────────────────────────────────

@bp.route("/dashboard")
@login_required
def dashboard():
    communities = get_user_communities(session["user_id"])
    return render_template("dashboard.html", communities=communities)

# ── Platform: Create Community ───────────────────────────────────

@bp.route("/communities/new", methods=["GET", "POST"])
@login_required
def create_community():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        slug = slugify(request.form.get("slug", "") or name)
        description = request.form.get("description", "").strip()

        if not name or not slug:
            flash("Community name is required.", "error")
            return redirect("/communities/new")

        if get_community_by_slug(slug):
            flash("That URL is already taken. Try a different one.", "error")
            return redirect("/communities/new")

        db = get_db()
        now = datetime.utcnow().isoformat()
        cursor = db.execute(
            "INSERT INTO communities (name, slug, description, owner_id, created) VALUES (?, ?, ?, ?, ?)",
            (name, slug, description, session["user_id"], now)
        )
        community_id = cursor.lastrowid
        db.execute(
            "INSERT INTO memberships (user_id, community_id, role, joined) VALUES (?, ?, ?, ?)",
            (session["user_id"], community_id, "owner", now)
        )
        db.commit()
        flash(f"'{name}' is live!", "success")
        return redirect(f"/c/{slug}/")

    return render_template("create_community.html")

# ── Platform: Join Community ─────────────────────────────────────

@bp.route("/join/<slug>", methods=["GET", "POST"])
@login_required
def join_community(slug):
    community = get_community_by_slug(slug)
    if not community:
        abort(404)
    existing = get_membership(session["user_id"], community["id"])
    if existing:
        return redirect(f"/c/{slug}/")
    invite_err = None
    if request.method == "POST":
        # Check invite code if community is invite-only
        if community["invite_only"] and community["invite_code"]:
            submitted_code = request.form.get("invite_code", "").strip()
            if submitted_code != community["invite_code"]:
                invite_err = "Invalid invite code."
                return render_template("join_community.html", community=community, invite_err=invite_err)

        db = get_db()
        now = datetime.utcnow().isoformat()
        db.execute(
            "INSERT INTO memberships (user_id, community_id, role, joined) VALUES (?, ?, ?, ?)",
            (session["user_id"], community["id"], "member", now)
        )
        if community["welcome_message"]:
            db.execute("""
                INSERT INTO notifications (user_id, community_id, post_id, type, message, created)
                VALUES (?, ?, NULL, ?, ?, ?)
            """, (session["user_id"], community["id"], "welcome",
                  community["welcome_message"], now))
        db.commit()
        flash(f"Welcome to {community['name']}!", "success")
        return redirect(f"/c/{slug}/")
    return render_template("join_community.html", community=community, invite_err=invite_err)

# ── Screenshots ──────────────────────────────────────────────────

SCREENSHOTS_DIR = APP_DIR / "static" / "screenshots"

@bp.route("/screenshots")
@login_required
def screenshots_page():
    manifest_path = SCREENSHOTS_DIR / "manifest.json"
    manifest = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
    return render_template("screenshots.html", manifest=manifest)

@bp.route("/screenshots/capture", methods=["POST"])
@login_required
def screenshots_capture():
    script = APP_DIR / "screenshots.py"
    try:
        subprocess.Popen(
            [sys.executable, str(script)],
            cwd=str(APP_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        flash("Screenshot capture started. Refresh in ~30 seconds to see results.", "success")
    except Exception as e:
        flash(f"Failed to start capture: {e}", "error")
    return redirect("/screenshots")

# ── Legal Pages ──────────────────────────────────────────────────

@bp.route("/terms")
def terms_page():
    return render_template("legal.html", title="Terms of Service",
                           content="These terms of service govern your use of the Community platform. By using this platform, you agree to these terms. This is a placeholder — full terms will be published before public launch.")

@bp.route("/privacy")
def privacy_page():
    return render_template("legal.html", title="Privacy Policy",
                           content="We collect your name, email, and content you post. We do not sell your data to third parties. Cookies are used for session management only. This is a placeholder — a full privacy policy will be published before public launch.")
