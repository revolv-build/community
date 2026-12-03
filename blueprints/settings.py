"""Community settings for owners and admins: details, banner, roles, invites, announcement, channels."""
from datetime import datetime
from flask import Blueprint, flash, g, redirect, render_template, request, session

from blueprints.channels import CHANNELS
from core import UPLOAD_DIR, community_admin_required, get_db, get_membership, get_user_by_email

bp = Blueprint("settings", __name__)

# ── Community: Admin / Settings ──────────────────────────────────

@bp.route("/c/<slug>/settings")
@community_admin_required
def community_settings(slug):
    db = get_db()
    community = g.community
    tab = request.args.get("tab", "overview")
    q = request.args.get("q", "").strip()

    stats = {
        "total_members": db.execute(
            "SELECT COUNT(*) FROM memberships WHERE community_id = ?", (community["id"],)
        ).fetchone()[0],
        "total_posts": db.execute(
            "SELECT COUNT(*) FROM posts WHERE community_id = ?", (community["id"],)
        ).fetchone()[0],
        "total_comments": db.execute("""
            SELECT COUNT(*) FROM comments c JOIN posts p ON c.post_id = p.id
            WHERE p.community_id = ?
        """, (community["id"],)).fetchone()[0],
        "total_events": db.execute(
            "SELECT COUNT(*) FROM events WHERE community_id = ?", (community["id"],)
        ).fetchone()[0],
        "new_members_7d": db.execute("""
            SELECT COUNT(*) FROM memberships
            WHERE community_id = ? AND joined >= datetime('now', '-7 days')
        """, (community["id"],)).fetchone()[0],
    }

    # Members with counts
    if q:
        members = db.execute("""
            SELECT u.*, m.role AS community_role, m.joined,
                   (SELECT COUNT(*) FROM posts p WHERE p.user_id = u.id AND p.community_id = ?) AS post_count,
                   (SELECT COUNT(*) FROM comments c JOIN posts p ON c.post_id = p.id
                    WHERE c.user_id = u.id AND p.community_id = ?) AS comment_count
            FROM memberships m JOIN users u ON m.user_id = u.id
            WHERE m.community_id = ? AND (u.name LIKE ? OR u.email LIKE ?)
            ORDER BY m.role = 'owner' DESC, m.role = 'admin' DESC, m.joined DESC
        """, (community["id"], community["id"], community["id"], f"%{q}%", f"%{q}%")).fetchall()
    else:
        members = db.execute("""
            SELECT u.*, m.role AS community_role, m.joined,
                   (SELECT COUNT(*) FROM posts p WHERE p.user_id = u.id AND p.community_id = ?) AS post_count,
                   (SELECT COUNT(*) FROM comments c JOIN posts p ON c.post_id = p.id
                    WHERE c.user_id = u.id AND p.community_id = ?) AS comment_count
            FROM memberships m JOIN users u ON m.user_id = u.id
            WHERE m.community_id = ?
            ORDER BY m.role = 'owner' DESC, m.role = 'admin' DESC, m.joined DESC
        """, (community["id"], community["id"], community["id"])).fetchall()

    # Activity
    activity = []
    joins = db.execute("""
        SELECT m.joined AS created, m.user_id, u.name AS user_name
        FROM memberships m JOIN users u ON m.user_id = u.id
        WHERE m.community_id = ? ORDER BY m.joined DESC LIMIT 20
    """, (community["id"],)).fetchall()
    for j in joins:
        activity.append({"type": "join", "user_id": j["user_id"],
                         "user_name": j["user_name"], "target_id": None,
                         "title": None, "created": j["created"]})

    post_events = db.execute("""
        SELECT p.id AS target_id, p.title, p.created, p.user_id, u.name AS user_name
        FROM posts p JOIN users u ON p.user_id = u.id
        WHERE p.community_id = ? ORDER BY p.created DESC LIMIT 20
    """, (community["id"],)).fetchall()
    for p in post_events:
        activity.append({"type": "post", "user_id": p["user_id"],
                         "user_name": p["user_name"], "target_id": p["target_id"],
                         "title": p["title"], "created": p["created"]})

    comment_events = db.execute("""
        SELECT c.created, c.user_id, u.name AS user_name, p.id AS target_id, p.title
        FROM comments c JOIN users u ON c.user_id = u.id
        JOIN posts p ON c.post_id = p.id
        WHERE p.community_id = ? ORDER BY c.created DESC LIMIT 20
    """, (community["id"],)).fetchall()
    for c in comment_events:
        activity.append({"type": "comment", "user_id": c["user_id"],
                         "user_name": c["user_name"], "target_id": c["target_id"],
                         "title": c["title"], "created": c["created"]})

    activity.sort(key=lambda x: x["created"], reverse=True)
    activity = activity[:50]

    return render_template("community/settings.html", community=community,
                           membership=g.membership, stats=stats, members=members,
                           activity=activity, tab=tab, q=q)

@bp.route("/c/<slug>/settings/update", methods=["POST"])
@community_admin_required
def community_update_settings(slug):
    db = get_db()
    community = g.community
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    if not name:
        flash("Community name is required.", "error")
        return redirect(f"/c/{slug}/settings?tab=general")

    # Handle banner upload
    banner = request.files.get("banner")
    if banner and banner.filename:
        ext = banner.filename.rsplit(".", 1)[-1].lower()
        if ext in ("jpg", "jpeg", "png", "webp", "gif"):
            banner_dir = UPLOAD_DIR / "banners"
            banner_dir.mkdir(exist_ok=True)
            banner_name = f"banner_{community['id']}.{ext}"
            banner.save(str(banner_dir / banner_name))
            db.execute("UPDATE communities SET banner_path=? WHERE id=?",
                       (f"banners/{banner_name}", community["id"]))

    welcome_message = request.form.get("welcome_message", "").strip()
    invite_only = 1 if request.form.get("invite_only") else 0
    invite_code = request.form.get("invite_code", "").strip()
    db.execute("UPDATE communities SET name=?, description=?, welcome_message=?, invite_only=?, invite_code=? WHERE id=?",
               (name, description, welcome_message, invite_only, invite_code, community["id"]))
    db.commit()
    flash("Settings updated.", "success")
    return redirect(f"/c/{slug}/settings?tab=general")

@bp.route("/c/<slug>/settings/role/<int:uid>", methods=["POST"])
@community_admin_required
def community_change_role(slug, uid):
    community = g.community
    if uid == session["user_id"]:
        flash("Cannot change your own role.", "error")
        return redirect(f"/c/{slug}/settings")
    target = get_membership(uid, community["id"])
    if not target:
        flash("User is not a member.", "error")
        return redirect(f"/c/{slug}/settings")
    if target["role"] == "owner":
        flash("Cannot change the owner's role.", "error")
        return redirect(f"/c/{slug}/settings")
    role = request.form.get("role", "member")
    if role not in ("member", "admin"):
        flash("Invalid role.", "error")
        return redirect(f"/c/{slug}/settings")
    db = get_db()
    db.execute("UPDATE memberships SET role=? WHERE user_id=? AND community_id=?",
               (role, uid, community["id"]))
    db.commit()
    flash("Role updated.", "success")
    return redirect(f"/c/{slug}/settings")

@bp.route("/c/<slug>/settings/remove/<int:uid>", methods=["POST"])
@community_admin_required
def community_remove_member(slug, uid):
    community = g.community
    if uid == session["user_id"]:
        flash("Cannot remove yourself.", "error")
        return redirect(f"/c/{slug}/settings")
    target = get_membership(uid, community["id"])
    if target and target["role"] == "owner":
        flash("Cannot remove the owner.", "error")
        return redirect(f"/c/{slug}/settings")
    db = get_db()
    db.execute("DELETE FROM memberships WHERE user_id=? AND community_id=?",
               (uid, community["id"]))
    db.commit()
    flash("Member removed.", "success")
    return redirect(f"/c/{slug}/settings")

@bp.route("/c/<slug>/settings/invite", methods=["POST"])
@community_admin_required
def community_invite_member(slug):
    community = g.community
    email = request.form.get("email", "").strip().lower()
    role = request.form.get("role", "member")
    if role not in ("member", "admin"):
        role = "member"
    user = get_user_by_email(email)
    if not user:
        flash("No account found with that email.", "error")
        return redirect(f"/c/{slug}/settings?tab=members")
    existing = get_membership(user["id"], community["id"])
    if existing:
        flash("Already a member.", "error")
        return redirect(f"/c/{slug}/settings?tab=members")
    db = get_db()
    db.execute(
        "INSERT INTO memberships (user_id, community_id, role, joined) VALUES (?, ?, ?, ?)",
        (user["id"], community["id"], role, datetime.utcnow().isoformat())
    )
    db.commit()
    flash(f"{user['name']} added to the community.", "success")
    return redirect(f"/c/{slug}/settings?tab=members")

@bp.route("/c/<slug>/settings/announcement", methods=["POST"])
@community_admin_required
def community_update_announcement(slug):
    db = get_db()
    community = g.community
    announcement = request.form.get("announcement", "").strip()
    db.execute("UPDATE communities SET announcement = ? WHERE id = ?",
               (announcement, community["id"]))
    db.commit()
    flash("Announcement updated." if announcement else "Announcement cleared.", "success")
    return redirect(f"/c/{slug}/settings?tab=general")

@bp.route("/c/<slug>/settings/channels", methods=["POST"])
@community_admin_required
def community_toggle_channel(slug):
    channel = request.form.get("channel", "")
    if channel not in CHANNELS:
        flash("Invalid channel.", "error")
        return redirect(f"/c/{slug}/settings?tab=general")
    db = get_db()
    community = g.community
    flag = CHANNELS[channel]["flag"]
    new_val = 0 if community[flag] else 1
    db.execute(f"UPDATE communities SET {flag} = ? WHERE id = ?", (new_val, community["id"]))
    db.commit()
    label = CHANNELS[channel]["label"]
    flash(f"{label} {'enabled' if new_val else 'disabled'}.", "success")
    return redirect(f"/c/{slug}/settings?tab=general")
