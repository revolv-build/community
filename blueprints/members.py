"""Member directory and member profiles."""
from flask import Blueprint, flash, g, redirect, render_template, request

from core import community_member_required, get_db, get_membership, get_user_by_id

bp = Blueprint("members", __name__)

# ── Community: Members ───────────────────────────────────────────

@bp.route("/c/<slug>/members")
@community_member_required
def community_members(slug):
    db = get_db()
    community = g.community
    q = request.args.get("q", "").strip()
    if q:
        members = db.execute("""
            SELECT u.*, m.role AS community_role, m.joined
            FROM memberships m JOIN users u ON m.user_id = u.id
            WHERE m.community_id = ? AND (u.name LIKE ? OR u.bio LIKE ?)
            ORDER BY m.role = 'owner' DESC, m.role = 'admin' DESC, u.name
        """, (community["id"], f"%{q}%", f"%{q}%")).fetchall()
    else:
        members = db.execute("""
            SELECT u.*, m.role AS community_role, m.joined
            FROM memberships m JOIN users u ON m.user_id = u.id
            WHERE m.community_id = ?
            ORDER BY m.role = 'owner' DESC, m.role = 'admin' DESC, u.name
        """, (community["id"],)).fetchall()
    return render_template("community/members.html", community=community,
                           membership=g.membership, members=members, q=q)

@bp.route("/c/<slug>/members/<int:uid>")
@community_member_required
def community_profile(slug, uid):
    db = get_db()
    community = g.community
    user = get_user_by_id(uid)
    if not user:
        flash("User not found.", "error")
        return redirect(f"/c/{slug}/members")
    member = get_membership(uid, community["id"])
    if not member:
        flash("User is not a member of this community.", "error")
        return redirect(f"/c/{slug}/members")
    posts = db.execute("""
        SELECT p.*, u.name AS author_name,
               (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count
        FROM posts p JOIN users u ON p.user_id = u.id
        WHERE p.user_id = ? AND p.community_id = ?
        ORDER BY p.created DESC
    """, (uid, community["id"])).fetchall()
    return render_template("community/profile.html", community=community,
                           membership=g.membership, user=user,
                           member=member, posts=posts)
