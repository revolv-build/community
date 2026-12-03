"""The signed-in user's own account: profile, password, avatar, GDPR export and delete."""
import json

from datetime import datetime
from flask import Blueprint, flash, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from core import UPLOAD_DIR, get_db, get_user_by_email, get_user_by_id, login_required

bp = Blueprint("account", __name__)

# ── Platform: Account ────────────────────────────────────────────

@bp.route("/account")
@login_required
def account_page():
    user = get_user_by_id(session["user_id"])
    return render_template("account.html", user=user)

@bp.route("/account/profile", methods=["POST"])
@login_required
def account_profile():
    db = get_db()
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    bio = request.form.get("bio", "").strip()
    location = request.form.get("location", "").strip()
    website = request.form.get("website", "").strip()

    existing = get_user_by_email(email)
    if existing and existing["id"] != session["user_id"]:
        flash("Email already in use.", "error")
        return redirect("/account")

    db.execute(
        "UPDATE users SET name=?, email=?, bio=?, location=?, website=? WHERE id=?",
        (name, email, bio, location, website, session["user_id"])
    )
    db.commit()
    session["user_name"] = name
    flash("Profile updated.", "success")
    return redirect("/account")

@bp.route("/account/password", methods=["POST"])
@login_required
def account_password():
    db = get_db()
    user = get_user_by_id(session["user_id"])
    if not check_password_hash(user["password_hash"], request.form.get("current", "")):
        flash("Current password incorrect.", "error")
        return redirect("/account")
    new_pw = request.form.get("new", "")
    if len(new_pw) < 8:
        flash("Password must be at least 8 characters.", "error")
        return redirect("/account")
    db.execute(
        "UPDATE users SET password_hash=? WHERE id=?",
        (generate_password_hash(new_pw), session["user_id"])
    )
    db.commit()
    flash("Password updated.", "success")
    return redirect("/account")

@bp.route("/account/avatar", methods=["POST"])
@login_required
def account_avatar():
    file = request.files.get("avatar")
    if not file or not file.filename:
        flash("No file selected.", "error")
        return redirect("/account")
    ext = file.filename.rsplit(".", 1)[-1].lower()
    if ext not in ("jpg", "jpeg", "png", "webp", "gif"):
        flash("Please upload a JPG, PNG, or WebP image.", "error")
        return redirect("/account")
    avatar_dir = UPLOAD_DIR / "avatars"
    avatar_dir.mkdir(exist_ok=True)
    avatar_name = f"avatar_{session['user_id']}.{ext}"
    file.save(str(avatar_dir / avatar_name))
    db = get_db()
    db.execute("UPDATE users SET avatar_path = ? WHERE id = ?",
               (f"avatars/{avatar_name}", session["user_id"]))
    db.commit()
    flash("Profile photo updated!", "success")
    return redirect("/account")

@bp.route("/account/export")
@login_required
def account_export():
    """GDPR data export — download all your data as JSON."""
    db = get_db()
    uid = session["user_id"]
    user = get_user_by_id(uid)

    data = {
        "account": {
            "id": user["id"], "name": user["name"], "email": user["email"],
            "bio": user["bio"], "location": user["location"], "website": user["website"],
            "created": user["created"]
        },
        "posts": [dict(r) for r in db.execute(
            "SELECT id, community_id, title, body, category, created FROM posts WHERE user_id = ?", (uid,)).fetchall()],
        "comments": [dict(r) for r in db.execute(
            "SELECT id, post_id, body, parent_id, created FROM comments WHERE user_id = ?", (uid,)).fetchall()],
        "votes": [dict(r) for r in db.execute(
            "SELECT post_id, value, created FROM votes WHERE user_id = ?", (uid,)).fetchall()],
        "bookmarks": [dict(r) for r in db.execute(
            "SELECT post_id, created FROM bookmarks WHERE user_id = ?", (uid,)).fetchall()],
        "follows": [dict(r) for r in db.execute(
            "SELECT post_id, created FROM follows WHERE user_id = ?", (uid,)).fetchall()],
        "rsvps": [dict(r) for r in db.execute(
            "SELECT event_id, status, created FROM rsvps WHERE user_id = ?", (uid,)).fetchall()],
        "memberships": [dict(r) for r in db.execute(
            "SELECT community_id, role, joined FROM memberships WHERE user_id = ?", (uid,)).fetchall()],
        "poll_responses": [dict(r) for r in db.execute(
            "SELECT poll_id, question_id, answer, created FROM poll_responses WHERE user_id = ?", (uid,)).fetchall()],
        "notifications": [dict(r) for r in db.execute(
            "SELECT community_id, type, message, created FROM notifications WHERE user_id = ? ORDER BY created DESC LIMIT 100", (uid,)).fetchall()],
        "exported_at": datetime.utcnow().isoformat()
    }

    return json.dumps(data, indent=2), 200, {
        "Content-Type": "application/json",
        "Content-Disposition": f"attachment; filename=my-data-{uid}.json"
    }

@bp.route("/account/delete", methods=["POST"])
@login_required
def account_delete():
    """GDPR right to deletion — delete account and all associated data."""
    uid = session["user_id"]
    db = get_db()
    db.execute("DELETE FROM users WHERE id = ?", (uid,))
    db.commit()
    session.clear()
    flash("Your account and all data have been permanently deleted.", "success")
    return redirect("/")
