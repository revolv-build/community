"""Platform admin: command centre, community management, user admin and impersonation."""
from flask import Blueprint, flash, redirect, render_template, request, session

from core import get_db, get_user_by_id, login_required, platform_admin_required

bp = Blueprint("admin", __name__)

# ══════════════════════════════════════════════════════════════════
#  PLATFORM ADMIN — /admin/...
# ══════════════════════════════════════════════════════════════════

@bp.route("/admin")
@platform_admin_required
def admin_dashboard():
    db = get_db()
    tab = request.args.get("tab", "communities")

    stats = {
        "total_users": db.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "total_communities": db.execute("SELECT COUNT(*) FROM communities").fetchone()[0],
        "total_posts": db.execute("SELECT COUNT(*) FROM posts").fetchone()[0],
        "total_comments": db.execute("SELECT COUNT(*) FROM comments").fetchone()[0],
        "new_users_7d": db.execute(
            "SELECT COUNT(*) FROM users WHERE created >= datetime('now', '-7 days')"
        ).fetchone()[0],
        "new_communities_7d": db.execute(
            "SELECT COUNT(*) FROM communities WHERE created >= datetime('now', '-7 days')"
        ).fetchone()[0],
    }

    communities = db.execute("""
        SELECT c.*, u.name AS owner_name,
               (SELECT COUNT(*) FROM memberships m WHERE m.community_id = c.id) AS member_count,
               (SELECT COUNT(*) FROM posts p WHERE p.community_id = c.id) AS post_count,
               (SELECT COUNT(*) FROM comments cm JOIN posts p2 ON cm.post_id = p2.id WHERE p2.community_id = c.id) AS comment_count
        FROM communities c JOIN users u ON c.owner_id = u.id
        ORDER BY c.created DESC
    """).fetchall()

    users = db.execute("""
        SELECT u.*,
               (SELECT COUNT(*) FROM communities c WHERE c.owner_id = u.id) AS communities_owned,
               (SELECT COUNT(*) FROM memberships m WHERE m.user_id = u.id) AS communities_joined
        FROM users u ORDER BY u.created DESC
    """).fetchall()

    # Platform-wide activity
    activity = []
    for u in db.execute("SELECT id AS user_id, name AS user_name, created FROM users ORDER BY created DESC LIMIT 20").fetchall():
        activity.append({"type": "signup", "user_name": u["user_name"], "user_id": u["user_id"],
                         "detail": None, "slug": None, "created": u["created"]})
    for c in db.execute("""
        SELECT c.name, c.slug, c.created, u.name AS user_name, u.id AS user_id
        FROM communities c JOIN users u ON c.owner_id = u.id ORDER BY c.created DESC LIMIT 20
    """).fetchall():
        activity.append({"type": "community", "user_name": c["user_name"], "user_id": c["user_id"],
                         "detail": c["name"], "slug": c["slug"], "created": c["created"]})
    for p in db.execute("""
        SELECT p.title, p.created, p.id, u.name AS user_name, u.id AS user_id, c.slug, c.name AS community_name
        FROM posts p JOIN users u ON p.user_id = u.id JOIN communities c ON p.community_id = c.id
        ORDER BY p.created DESC LIMIT 20
    """).fetchall():
        activity.append({"type": "post", "user_name": p["user_name"], "user_id": p["user_id"],
                         "detail": p["title"], "slug": p["slug"], "post_id": p["id"],
                         "community_name": p["community_name"], "created": p["created"]})

    activity.sort(key=lambda x: x["created"], reverse=True)
    activity = activity[:50]

    return render_template("admin.html", stats=stats, communities=communities,
                           users=users, activity=activity, tab=tab)

@bp.route("/admin/community/<int:cid>")
@platform_admin_required
def admin_community_detail(cid):
    db = get_db()
    community = db.execute("SELECT * FROM communities WHERE id = ?", (cid,)).fetchone()
    if not community:
        flash("Community not found.", "error")
        return redirect("/admin")

    stats = {
        "total_members": db.execute(
            "SELECT COUNT(*) FROM memberships WHERE community_id = ?", (cid,)
        ).fetchone()[0],
        "total_posts": db.execute(
            "SELECT COUNT(*) FROM posts WHERE community_id = ?", (cid,)
        ).fetchone()[0],
        "total_comments": db.execute("""
            SELECT COUNT(*) FROM comments c JOIN posts p ON c.post_id = p.id WHERE p.community_id = ?
        """, (cid,)).fetchone()[0],
    }

    members = db.execute("""
        SELECT u.*, m.role AS community_role, m.joined,
               (SELECT COUNT(*) FROM posts p WHERE p.user_id = u.id AND p.community_id = ?) AS post_count,
               (SELECT COUNT(*) FROM comments c JOIN posts p ON c.post_id = p.id
                WHERE c.user_id = u.id AND p.community_id = ?) AS comment_count
        FROM memberships m JOIN users u ON m.user_id = u.id
        WHERE m.community_id = ?
        ORDER BY m.role = 'owner' DESC, m.role = 'admin' DESC, m.joined DESC
    """, (cid, cid, cid)).fetchall()

    recent_posts = db.execute("""
        SELECT p.*, u.name AS author_name,
               (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count
        FROM posts p JOIN users u ON p.user_id = u.id
        WHERE p.community_id = ?
        ORDER BY p.created DESC LIMIT 20
    """, (cid,)).fetchall()

    return render_template("admin_community.html", community=community,
                           stats=stats, members=members, recent_posts=recent_posts)

@bp.route("/admin/community/<int:cid>/delete", methods=["POST"])
@platform_admin_required
def admin_delete_community(cid):
    db = get_db()
    db.execute("DELETE FROM communities WHERE id = ?", (cid,))
    db.commit()
    flash("Community deleted.", "success")
    return redirect("/admin")

@bp.route("/admin/community/<int:cid>/remove/<int:uid>", methods=["POST"])
@platform_admin_required
def admin_remove_community_member(cid, uid):
    db = get_db()
    db.execute("DELETE FROM memberships WHERE user_id=? AND community_id=?", (uid, cid))
    db.commit()
    flash("Member removed.", "success")
    return redirect(f"/admin/community/{cid}")

@bp.route("/admin/community/<int:cid>/role/<int:uid>", methods=["POST"])
@platform_admin_required
def admin_change_community_role(cid, uid):
    role = request.form.get("role", "member")
    if role not in ("member", "admin"):
        role = "member"
    db = get_db()
    db.execute("UPDATE memberships SET role=? WHERE user_id=? AND community_id=?", (role, uid, cid))
    db.commit()
    flash("Role updated.", "success")
    return redirect(f"/admin/community/{cid}")

@bp.route("/admin/users/<int:uid>/toggle-admin", methods=["POST"])
@platform_admin_required
def admin_toggle_platform_admin(uid):
    if uid == session["user_id"]:
        flash("Cannot change your own admin status.", "error")
        return redirect("/admin?tab=users")
    db = get_db()
    user = get_user_by_id(uid)
    if not user:
        flash("User not found.", "error")
        return redirect("/admin?tab=users")
    db.execute("UPDATE users SET is_admin = ? WHERE id = ?", (0 if user["is_admin"] else 1, uid))
    db.commit()
    flash(f"{'Removed' if user['is_admin'] else 'Granted'} platform admin for {user['name']}.", "success")
    return redirect("/admin?tab=users")

@bp.route("/admin/users/<int:uid>/delete", methods=["POST"])
@platform_admin_required
def admin_delete_user(uid):
    if uid == session["user_id"]:
        flash("Cannot delete yourself.", "error")
        return redirect("/admin?tab=users")
    db = get_db()
    db.execute("DELETE FROM users WHERE id = ?", (uid,))
    db.commit()
    flash("User deleted.", "success")
    return redirect("/admin?tab=users")

@bp.route("/admin/users/<int:uid>/impersonate", methods=["POST"])
@platform_admin_required
def admin_impersonate(uid):
    user = get_user_by_id(uid)
    if not user:
        flash("User not found.", "error")
        return redirect("/admin?tab=users")
    # Store real admin id so we can switch back
    session["impersonator_id"] = session["user_id"]
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    flash(f"Now viewing as {user['name']}. Use the banner to switch back.", "success")
    return redirect("/dashboard")

@bp.route("/admin/stop-impersonating", methods=["POST"])
@login_required
def admin_stop_impersonating():
    real_id = session.pop("impersonator_id", None)
    if real_id:
        user = get_user_by_id(real_id)
        if user:
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            flash("Switched back to your admin account.", "success")
            return redirect("/admin")
    return redirect("/dashboard")
