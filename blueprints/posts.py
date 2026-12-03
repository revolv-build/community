"""The Q&A feed: posts, comments, votes, awards, pins, drafts, bookmarks, follows and notifications."""
import re

from datetime import datetime
from flask import Blueprint, flash, g, redirect, render_template, request, session

from core import community_admin_required, community_member_required, current_user, get_db, get_unread_notification_count, get_user_by_id, get_user_flair, render_markdown, strip_markdown

bp = Blueprint("posts", __name__)

# ══════════════════════════════════════════════════════════════════
#  COMMUNITY-SCOPED ROUTES — /c/<slug>/...
# ══════════════════════════════════════════════════════════════════

# ── Community: Feed ──────────────────────────────────────────────

@bp.route("/c/<slug>/")
@community_member_required
def community_feed(slug):
    db = get_db()
    community = g.community
    sort = request.args.get("sort", "new")
    category = request.args.get("category", "")
    q = request.args.get("q", "").strip()

    order = "p.is_pinned DESC, p.created DESC"
    if sort == "top":
        order = "p.is_pinned DESC, vote_score DESC, p.created DESC"
    elif sort == "discussed":
        order = "p.is_pinned DESC, comment_count DESC, p.created DESC"

    where = "p.community_id = ? AND p.is_draft = 0"
    params = [community["id"]]
    if category:
        where += " AND p.category = ?"
        params.append(category)
    if q:
        where += " AND (p.title LIKE ? OR p.body LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]

    posts = db.execute(f"""
        SELECT p.*, u.name AS author_name,
               (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count,
               (SELECT COALESCE(SUM(v.value), 0) FROM votes v WHERE v.post_id = p.id) AS vote_score
        FROM posts p JOIN users u ON p.user_id = u.id
        WHERE {where}
        ORDER BY {order} LIMIT 50
    """, params).fetchall()

    # Get all categories for this community
    categories_raw = db.execute("""
        SELECT category, COUNT(*) AS cnt FROM posts
        WHERE community_id = ? AND category != ''
        GROUP BY category ORDER BY cnt DESC
    """, (community["id"],)).fetchall()
    categories = [(r["category"], r["cnt"]) for r in categories_raw]

    # Get current user's votes, bookmarks, follows
    post_ids = [p["id"] for p in posts]
    my_votes = {}
    my_bookmarks = set()
    my_follows = set()
    if post_ids:
        ph = ",".join("?" * len(post_ids))
        uid = session["user_id"]
        rows = db.execute(
            f"SELECT post_id, value FROM votes WHERE user_id = ? AND post_id IN ({ph})",
            [uid] + post_ids
        ).fetchall()
        my_votes = {r["post_id"]: r["value"] for r in rows}
        rows = db.execute(
            f"SELECT post_id FROM bookmarks WHERE user_id = ? AND post_id IN ({ph})",
            [uid] + post_ids
        ).fetchall()
        my_bookmarks = {r["post_id"] for r in rows}
        rows = db.execute(
            f"SELECT post_id FROM follows WHERE user_id = ? AND post_id IN ({ph})",
            [uid] + post_ids
        ).fetchall()
        my_follows = {r["post_id"] for r in rows}

    posts_enriched = []
    for p in posts:
        d = dict(p)
        body = d.get("body") or ""
        plain = strip_markdown(body)
        d["preview"] = plain[:200] + ("..." if len(plain) > 200 else "")
        d["my_vote"] = my_votes.get(p["id"], 0)
        d["is_bookmarked"] = p["id"] in my_bookmarks
        d["is_following"] = p["id"] in my_follows
        d["flair"] = get_user_flair(p["user_id"], community["id"])
        d["author_initial"] = p["author_name"][0].upper() if p["author_name"] else "?"
        posts_enriched.append(d)

    member_count = db.execute(
        "SELECT COUNT(*) FROM memberships WHERE community_id = ?", (community["id"],)
    ).fetchone()[0]
    notif_count = get_unread_notification_count(session["user_id"], community["id"])

    # Onboarding checklist
    user = current_user()
    onboarding = None
    has_bio = bool(user["bio"])
    has_post = db.execute("SELECT 1 FROM posts WHERE user_id = ? AND community_id = ? AND is_draft = 0 LIMIT 1",
                          (session["user_id"], community["id"])).fetchone() is not None
    has_rsvp = db.execute("""
        SELECT 1 FROM rsvps r JOIN events e ON r.event_id = e.id
        WHERE r.user_id = ? AND e.community_id = ? LIMIT 1
    """, (session["user_id"], community["id"])).fetchone() is not None
    has_comment = db.execute("""
        SELECT 1 FROM comments c JOIN posts p ON c.post_id = p.id
        WHERE c.user_id = ? AND p.community_id = ? LIMIT 1
    """, (session["user_id"], community["id"])).fetchone() is not None
    checklist = [
        {"done": has_bio, "label": "Complete your profile", "url": "/account", "icon": "👤"},
        {"done": has_post, "label": "Publish your first post", "url": f"/c/{slug}/posts/new", "icon": "✍️"},
        {"done": has_comment, "label": "Comment on a discussion", "url": f"/c/{slug}/", "icon": "💬"},
        {"done": has_rsvp, "label": "RSVP to an event", "url": f"/c/{slug}/events", "icon": "📅"},
    ]
    completed = sum(1 for c in checklist if c["done"])
    if completed < len(checklist):
        onboarding = {"checklist": checklist, "completed": completed, "total": len(checklist),
                      "percent": int(completed / len(checklist) * 100)}

    return render_template("community/feed.html", community=community,
                           posts=posts_enriched, membership=g.membership,
                           member_count=member_count, sort=sort, notif_count=notif_count,
                           categories=categories, current_category=category, search_q=q,
                           onboarding=onboarding)

# ── Community: Posts ─────────────────────────────────────────────

@bp.route("/c/<slug>/posts/new", methods=["GET", "POST"])
@community_member_required
def community_new_post(slug):
    community = g.community
    db = get_db()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        body = request.form.get("body", "").strip()
        category = request.form.get("category", "").strip()
        is_draft = 1 if request.form.get("save_draft") else 0
        if not title:
            flash("Title is required.", "error")
            return redirect(f"/c/{slug}/posts/new")
        now = datetime.utcnow().isoformat()
        cursor = db.execute(
            "INSERT INTO posts (community_id, user_id, title, body, category, is_draft, created, updated) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (community["id"], session["user_id"], title, body, category, is_draft, now, now)
        )
        db.commit()
        if is_draft:
            flash("Draft saved!", "success")
            return redirect(f"/c/{slug}/drafts")
        return redirect(f"/c/{slug}/posts/{cursor.lastrowid}")
    # Get existing categories for autocomplete
    cats = db.execute(
        "SELECT DISTINCT category FROM posts WHERE community_id = ? AND category != '' ORDER BY category",
        (community["id"],)
    ).fetchall()
    existing_cats = [c["category"] for c in cats]
    return render_template("community/new_post.html", community=community,
                           membership=g.membership, post=None, existing_categories=existing_cats)

@bp.route("/c/<slug>/posts/<int:pid>")
@community_member_required
def community_view_post(slug, pid):
    db = get_db()
    community = g.community
    post = db.execute("""
        SELECT p.*, u.name AS author_name,
               (SELECT COALESCE(SUM(v.value), 0) FROM votes v WHERE v.post_id = p.id) AS vote_score
        FROM posts p JOIN users u ON p.user_id = u.id
        WHERE p.id = ? AND p.community_id = ?
    """, (pid, community["id"])).fetchone()
    if not post:
        flash("Post not found.", "error")
        return redirect(f"/c/{slug}/")
    my_vote = db.execute(
        "SELECT value FROM votes WHERE post_id = ? AND user_id = ?",
        (pid, session["user_id"])
    ).fetchone()
    comments_raw = db.execute("""
        SELECT c.*, u.name AS author_name,
               (SELECT COALESCE(SUM(cv.value), 0) FROM comment_votes cv WHERE cv.comment_id = c.id) AS vote_score
        FROM comments c JOIN users u ON c.user_id = u.id
        WHERE c.post_id = ? ORDER BY c.created ASC
    """, (pid,)).fetchall()

    # Build enriched comment list with votes, awards, tree structure
    comment_ids = [c["id"] for c in comments_raw]
    my_cv = {}
    awards_map = {}
    my_awards = {}
    is_admin = g.membership["role"] in ("owner", "admin")
    emoji_map = {"fire": "\U0001f525", "love": "\u2764\ufe0f", "brain": "\U0001f9e0",
                 "clap": "\U0001f44f", "star": "\u2b50", "hundred": "\U0001f4af"}
    if comment_ids:
        ph = ",".join("?" * len(comment_ids))
        uid = session["user_id"]
        for r in db.execute(f"SELECT comment_id, value FROM comment_votes WHERE user_id=? AND comment_id IN ({ph})", [uid] + comment_ids).fetchall():
            my_cv[r["comment_id"]] = r["value"]
        for r in db.execute(f"SELECT comment_id, emoji, COUNT(*) AS cnt FROM comment_awards WHERE comment_id IN ({ph}) GROUP BY comment_id, emoji", comment_ids).fetchall():
            awards_map.setdefault(r["comment_id"], []).append({"emoji": r["emoji"], "symbol": emoji_map.get(r["emoji"], r["emoji"]), "count": r["cnt"]})
        for r in db.execute(f"SELECT comment_id, emoji FROM comment_awards WHERE user_id=? AND comment_id IN ({ph})", [uid] + comment_ids).fetchall():
            my_awards.setdefault(r["comment_id"], set()).add(r["emoji"])

    comments_enriched = []
    by_id = {}
    for c in comments_raw:
        cid = c["id"]
        ca = awards_map.get(cid, [])
        ma = my_awards.get(cid, set())
        node = {
            "id": cid, "user_id": c["user_id"], "body": c["body"],
            "parent_id": c["parent_id"], "created": c["created"],
            "author_name": c["author_name"], "vote_score": c["vote_score"],
            "my_vote": my_cv.get(cid, 0),
            "can_delete": c["user_id"] == session["user_id"] or is_admin,
            "awards": [{"emoji": a["emoji"], "symbol": a["symbol"], "count": a["count"], "mine": a["emoji"] in ma} for a in ca],
            "has_awards": len(ca) > 0,
            "children": []
        }
        by_id[cid] = node
        comments_enriched.append(node)

    # Build tree
    comment_tree = []
    for node in comments_enriched:
        pid_ref = node["parent_id"]
        if pid_ref and pid_ref in by_id:
            by_id[pid_ref]["children"].append(node)
        else:
            comment_tree.append(node)

    flair = get_user_flair(post["user_id"], community["id"])
    is_bookmarked = db.execute(
        "SELECT 1 FROM bookmarks WHERE post_id = ? AND user_id = ?",
        (pid, session["user_id"])
    ).fetchone() is not None
    is_following = db.execute(
        "SELECT 1 FROM follows WHERE post_id = ? AND user_id = ?",
        (pid, session["user_id"])
    ).fetchone() is not None
    follow_count = db.execute(
        "SELECT COUNT(*) FROM follows WHERE post_id = ?", (pid,)
    ).fetchone()[0]
    return render_template("community/post.html", community=community,
                           membership=g.membership, post=post, comment_tree=comment_tree,
                           my_vote=my_vote["value"] if my_vote else 0, flair=flair,
                           is_bookmarked=is_bookmarked, is_following=is_following,
                           follow_count=follow_count)

@bp.route("/c/<slug>/posts/<int:pid>/json")
@community_member_required
def community_post_json(slug, pid):
    db = get_db()
    community = g.community
    post = db.execute("""
        SELECT p.*, u.name AS author_name,
               (SELECT COALESCE(SUM(v.value), 0) FROM votes v WHERE v.post_id = p.id) AS vote_score
        FROM posts p JOIN users u ON p.user_id = u.id
        WHERE p.id = ? AND p.community_id = ?
    """, (pid, community["id"])).fetchone()
    if not post:
        return {"error": "not found"}, 404
    my_vote = db.execute(
        "SELECT value FROM votes WHERE post_id = ? AND user_id = ?",
        (pid, session["user_id"])
    ).fetchone()
    comments_raw = db.execute("""
        SELECT c.id, c.user_id, c.body, c.parent_id, c.created, u.name AS author_name,
               (SELECT COALESCE(SUM(cv.value), 0) FROM comment_votes cv WHERE cv.comment_id = c.id) AS vote_score
        FROM comments c JOIN users u ON c.user_id = u.id
        WHERE c.post_id = ? ORDER BY c.created ASC
    """, (pid,)).fetchall()

    # Get current user's comment votes
    comment_ids = [c["id"] for c in comments_raw]
    my_comment_votes = {}
    awards_map = {}
    my_awards = {}
    if comment_ids:
        ph = ",".join("?" * len(comment_ids))
        uid = session["user_id"]
        for r in db.execute(f"SELECT comment_id, value FROM comment_votes WHERE user_id=? AND comment_id IN ({ph})", [uid] + comment_ids).fetchall():
            my_comment_votes[r["comment_id"]] = r["value"]
        for r in db.execute(f"SELECT comment_id, emoji, COUNT(*) AS cnt FROM comment_awards WHERE comment_id IN ({ph}) GROUP BY comment_id, emoji", comment_ids).fetchall():
            awards_map.setdefault(r["comment_id"], []).append({"emoji": r["emoji"], "count": r["cnt"]})
        for r in db.execute(f"SELECT comment_id, emoji FROM comment_awards WHERE user_id=? AND comment_id IN ({ph})", [uid] + comment_ids).fetchall():
            my_awards.setdefault(r["comment_id"], set()).add(r["emoji"])

    flair = get_user_flair(post["user_id"], community["id"])
    is_bookmarked = db.execute(
        "SELECT 1 FROM bookmarks WHERE post_id = ? AND user_id = ?",
        (pid, session["user_id"])
    ).fetchone() is not None
    is_following = db.execute(
        "SELECT 1 FROM follows WHERE post_id = ? AND user_id = ?",
        (pid, session["user_id"])
    ).fetchone() is not None
    follow_count = db.execute(
        "SELECT COUNT(*) FROM follows WHERE post_id = ?", (pid,)
    ).fetchone()[0]
    is_admin = g.membership["role"] in ("owner", "admin")

    emoji_map = {"fire": "\U0001f525", "love": "\u2764\ufe0f", "brain": "\U0001f9e0", "clap": "\U0001f44f", "star": "\u2b50", "hundred": "\U0001f4af"}

    comments_out = []
    for c in comments_raw:
        cid = c["id"]
        ca = awards_map.get(cid, [])
        ma = my_awards.get(cid, set())
        comments_out.append({
            "id": cid, "user_id": c["user_id"], "body": c["body"],
            "body_html": str(render_markdown(c["body"])),
            "parent_id": c["parent_id"], "created": c["created"],
            "author_name": c["author_name"],
            "author_initial": c["author_name"][0].upper(),
            "vote_score": c["vote_score"],
            "my_vote": my_comment_votes.get(cid, 0),
            "can_delete": c["user_id"] == session["user_id"] or is_admin,
            "awards": [{"emoji": a["emoji"], "symbol": emoji_map.get(a["emoji"], a["emoji"]), "count": a["count"], "mine": a["emoji"] in ma} for a in ca],
            "has_awards": len(ca) > 0
        })

    return {
        "id": post["id"], "title": post["title"], "body": post["body"],
        "body_html": str(render_markdown(post["body"])),
        "is_pinned": bool(post["is_pinned"]) if "is_pinned" in post.keys() else False,
        "category": post["category"] or "", "created": post["created"],
        "updated": post["updated"], "user_id": post["user_id"],
        "author_name": post["author_name"],
        "author_initial": post["author_name"][0].upper(),
        "vote_score": post["vote_score"],
        "my_vote": my_vote["value"] if my_vote else 0,
        "flair": flair, "is_bookmarked": is_bookmarked,
        "is_following": is_following, "follow_count": follow_count,
        "is_owner": post["user_id"] == session["user_id"],
        "is_admin": is_admin,
        "current_user_id": session["user_id"],
        "current_user_initial": current_user()["name"][0].upper(),
        "award_emojis": [{"key": k, "symbol": v} for k, v in emoji_map.items()],
        "comments": comments_out
    }

@bp.route("/c/<slug>/posts/<int:pid>/edit", methods=["GET", "POST"])
@community_member_required
def community_edit_post(slug, pid):
    db = get_db()
    community = g.community
    post = db.execute("SELECT * FROM posts WHERE id = ? AND community_id = ?",
                      (pid, community["id"])).fetchone()
    if not post or post["user_id"] != session["user_id"]:
        flash("Not allowed.", "error")
        return redirect(f"/c/{slug}/")
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        body = request.form.get("body", "").strip()
        if not title:
            flash("Title is required.", "error")
            return redirect(f"/c/{slug}/posts/{pid}/edit")
        db.execute(
            "UPDATE posts SET title=?, body=?, updated=? WHERE id=?",
            (title, body, datetime.utcnow().isoformat(), pid)
        )
        db.commit()
        flash("Post updated.", "success")
        return redirect(f"/c/{slug}/posts/{pid}")
    return render_template("community/new_post.html", community=community,
                           membership=g.membership, post=post)

@bp.route("/c/<slug>/posts/<int:pid>/delete", methods=["POST"])
@community_member_required
def community_delete_post(slug, pid):
    db = get_db()
    community = g.community
    post = db.execute("SELECT * FROM posts WHERE id = ? AND community_id = ?",
                      (pid, community["id"])).fetchone()
    is_admin = g.membership["role"] in ("owner", "admin")
    if not post or (post["user_id"] != session["user_id"] and not is_admin):
        flash("Not allowed.", "error")
        return redirect(f"/c/{slug}/")
    db.execute("DELETE FROM posts WHERE id = ?", (pid,))
    db.commit()
    flash("Post deleted.", "success")
    return redirect(f"/c/{slug}/")

@bp.route("/c/<slug>/posts/<int:pid>/pin", methods=["POST"])
@community_admin_required
def community_pin_post(slug, pid):
    db = get_db()
    community = g.community
    post = db.execute("SELECT is_pinned FROM posts WHERE id = ? AND community_id = ?",
                      (pid, community["id"])).fetchone()
    if not post:
        flash("Post not found.", "error")
        return redirect(f"/c/{slug}/")
    new_val = 0 if post["is_pinned"] else 1
    db.execute("UPDATE posts SET is_pinned = ? WHERE id = ?", (new_val, pid))
    db.commit()
    flash(f"Post {'pinned' if new_val else 'unpinned'}.", "success")
    referrer = request.referrer or f"/c/{slug}/"
    return redirect(referrer)

@bp.route("/c/<slug>/posts/<int:pid>/vote", methods=["POST"])
@community_member_required
def community_vote(slug, pid):
    value = int(request.form.get("value", 0))
    if value not in (1, -1):
        return redirect(f"/c/{slug}/")
    db = get_db()
    existing = db.execute(
        "SELECT id, value FROM votes WHERE post_id = ? AND user_id = ?",
        (pid, session["user_id"])
    ).fetchone()
    now = datetime.utcnow().isoformat()
    if existing:
        if existing["value"] == value:
            # Toggle off — remove vote
            db.execute("DELETE FROM votes WHERE id = ?", (existing["id"],))
        else:
            # Switch vote direction
            db.execute("UPDATE votes SET value = ?, created = ? WHERE id = ?",
                       (value, now, existing["id"]))
    else:
        db.execute("INSERT INTO votes (post_id, user_id, value, created) VALUES (?, ?, ?, ?)",
                   (pid, session["user_id"], value, now))
    db.commit()
    # Return to wherever they came from
    referrer = request.referrer or f"/c/{slug}/"
    return redirect(referrer)

@bp.route("/c/<slug>/posts/<int:pid>/bookmark", methods=["POST"])
@community_member_required
def community_bookmark(slug, pid):
    db = get_db()
    existing = db.execute(
        "SELECT id FROM bookmarks WHERE post_id = ? AND user_id = ?",
        (pid, session["user_id"])
    ).fetchone()
    if existing:
        db.execute("DELETE FROM bookmarks WHERE id = ?", (existing["id"],))
    else:
        db.execute("INSERT INTO bookmarks (post_id, user_id, created) VALUES (?, ?, ?)",
                   (pid, session["user_id"], datetime.utcnow().isoformat()))
    db.commit()
    referrer = request.referrer or f"/c/{slug}/"
    return redirect(referrer)

@bp.route("/c/<slug>/posts/<int:pid>/follow", methods=["POST"])
@community_member_required
def community_follow(slug, pid):
    db = get_db()
    existing = db.execute(
        "SELECT id FROM follows WHERE post_id = ? AND user_id = ?",
        (pid, session["user_id"])
    ).fetchone()
    if existing:
        db.execute("DELETE FROM follows WHERE id = ?", (existing["id"],))
    else:
        db.execute("INSERT INTO follows (post_id, user_id, created) VALUES (?, ?, ?)",
                   (pid, session["user_id"], datetime.utcnow().isoformat()))
    db.commit()
    referrer = request.referrer or f"/c/{slug}/"
    return redirect(referrer)

@bp.route("/c/<slug>/posts/<int:pid>/comment", methods=["POST"])
@community_member_required
def community_add_comment(slug, pid):
    body = request.form.get("body", "").strip()
    parent_id = request.form.get("parent_id", "")
    parent_id = int(parent_id) if parent_id else None
    if not body:
        flash("Comment cannot be empty.", "error")
        return redirect(f"/c/{slug}/posts/{pid}")
    db = get_db()
    community = g.community
    now = datetime.utcnow().isoformat()
    db.execute(
        "INSERT INTO comments (post_id, user_id, body, parent_id, created) VALUES (?, ?, ?, ?, ?)",
        (pid, session["user_id"], body, parent_id, now)
    )
    # Notify followers (except the commenter)
    post = db.execute("SELECT title, user_id FROM posts WHERE id = ?", (pid,)).fetchone()
    commenter = get_user_by_id(session["user_id"])
    followers = db.execute(
        "SELECT user_id FROM follows WHERE post_id = ? AND user_id != ?",
        (pid, session["user_id"])
    ).fetchall()
    # Also notify the post author if they're not the commenter
    notify_ids = set(f["user_id"] for f in followers)
    if post and post["user_id"] != session["user_id"]:
        notify_ids.add(post["user_id"])
    for uid in notify_ids:
        db.execute("""
            INSERT INTO notifications (user_id, community_id, post_id, type, message, created)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (uid, community["id"], pid, "comment",
              f'{commenter["name"]} commented on "{post["title"]}"', now))

    # @mentions — find @Name patterns and notify mentioned users
    mentions = re.findall(r'@(\w[\w\s]{1,30}?)(?=\s|$|[.,!?])', body)
    for mention_name in mentions:
        mentioned = db.execute(
            "SELECT u.id FROM users u JOIN memberships m ON u.id = m.user_id WHERE m.community_id = ? AND u.name LIKE ? AND u.id != ?",
            (community["id"], mention_name.strip(), session["user_id"])
        ).fetchone()
        if mentioned and mentioned["id"] not in notify_ids:
            db.execute("""
                INSERT INTO notifications (user_id, community_id, post_id, type, message, created)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (mentioned["id"], community["id"], pid, "mention",
                  f'{commenter["name"]} mentioned you in "{post["title"]}"', now))

    db.commit()
    return redirect(f"/c/{slug}/posts/{pid}")

@bp.route("/c/<slug>/comments/<int:cid>/delete", methods=["POST"])
@community_member_required
def community_delete_comment(slug, cid):
    db = get_db()
    comment = db.execute("SELECT * FROM comments WHERE id = ?", (cid,)).fetchone()
    is_admin = g.membership["role"] in ("owner", "admin")
    if not comment or (comment["user_id"] != session["user_id"] and not is_admin):
        flash("Not allowed.", "error")
        return redirect(f"/c/{slug}/")
    post_id = comment["post_id"]
    db.execute("DELETE FROM comments WHERE id = ?", (cid,))
    db.commit()
    return redirect(f"/c/{slug}/posts/{post_id}")

@bp.route("/c/<slug>/comments/<int:cid>/vote", methods=["POST"])
@community_member_required
def community_comment_vote(slug, cid):
    value = int(request.form.get("value", 0))
    if value not in (1, -1):
        return redirect(f"/c/{slug}/")
    db = get_db()
    existing = db.execute(
        "SELECT id, value FROM comment_votes WHERE comment_id = ? AND user_id = ?",
        (cid, session["user_id"])
    ).fetchone()
    now = datetime.utcnow().isoformat()
    if existing:
        if existing["value"] == value:
            db.execute("DELETE FROM comment_votes WHERE id = ?", (existing["id"],))
        else:
            db.execute("UPDATE comment_votes SET value=?, created=? WHERE id=?",
                       (value, now, existing["id"]))
    else:
        db.execute("INSERT INTO comment_votes (comment_id, user_id, value, created) VALUES (?,?,?,?)",
                   (cid, session["user_id"], value, now))
    db.commit()
    referrer = request.referrer or f"/c/{slug}/"
    return redirect(referrer)

AWARD_EMOJIS = {"fire": "🔥", "love": "❤️", "brain": "🧠", "clap": "👏", "star": "⭐", "hundred": "💯"}

@bp.route("/c/<slug>/comments/<int:cid>/award", methods=["POST"])
@community_member_required
def community_comment_award(slug, cid):
    emoji = request.form.get("emoji", "")
    if emoji not in AWARD_EMOJIS:
        return redirect(f"/c/{slug}/")
    db = get_db()
    existing = db.execute(
        "SELECT id FROM comment_awards WHERE comment_id=? AND user_id=? AND emoji=?",
        (cid, session["user_id"], emoji)
    ).fetchone()
    if existing:
        db.execute("DELETE FROM comment_awards WHERE id=?", (existing["id"],))
    else:
        db.execute("INSERT INTO comment_awards (comment_id, user_id, emoji, created) VALUES (?,?,?,?)",
                   (cid, session["user_id"], emoji, datetime.utcnow().isoformat()))
    db.commit()
    referrer = request.referrer or f"/c/{slug}/"
    return redirect(referrer)

# ── Bookmarks & Notifications ────────────────────────────────────

@bp.route("/c/<slug>/drafts")
@community_member_required
def community_drafts(slug):
    db = get_db()
    community = g.community
    drafts = db.execute("""
        SELECT p.*, (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count
        FROM posts p WHERE p.community_id = ? AND p.user_id = ? AND p.is_draft = 1
        ORDER BY p.updated DESC
    """, (community["id"], session["user_id"])).fetchall()
    return render_template("community/drafts.html", community=community,
                           membership=g.membership, drafts=drafts)

@bp.route("/c/<slug>/posts/<int:pid>/publish", methods=["POST"])
@community_member_required
def community_publish_draft(slug, pid):
    db = get_db()
    community = g.community
    post = db.execute("SELECT * FROM posts WHERE id = ? AND community_id = ? AND user_id = ?",
                      (pid, community["id"], session["user_id"])).fetchone()
    if not post or not post["is_draft"]:
        flash("Not found.", "error")
        return redirect(f"/c/{slug}/drafts")
    now = datetime.utcnow().isoformat()
    db.execute("UPDATE posts SET is_draft = 0, created = ?, updated = ? WHERE id = ?", (now, now, pid))
    db.commit()
    flash("Post published!", "success")
    return redirect(f"/c/{slug}/posts/{pid}")

@bp.route("/c/<slug>/bookmarks")
@community_member_required
def community_bookmarks(slug):
    db = get_db()
    community = g.community
    posts = db.execute("""
        SELECT p.*, u.name AS author_name,
               (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count,
               (SELECT COALESCE(SUM(v.value), 0) FROM votes v WHERE v.post_id = p.id) AS vote_score,
               b.created AS bookmarked_at
        FROM bookmarks b
        JOIN posts p ON b.post_id = p.id
        JOIN users u ON p.user_id = u.id
        WHERE b.user_id = ? AND p.community_id = ?
        ORDER BY b.created DESC
    """, (session["user_id"], community["id"])).fetchall()
    return render_template("community/bookmarks.html", community=community,
                           membership=g.membership, posts=posts)

@bp.route("/c/<slug>/notifications")
@community_member_required
def community_notifications(slug):
    db = get_db()
    community = g.community
    notifications = db.execute("""
        SELECT n.*, p.title AS post_title
        FROM notifications n
        LEFT JOIN posts p ON n.post_id = p.id
        WHERE n.user_id = ? AND n.community_id = ?
        ORDER BY n.created DESC LIMIT 50
    """, (session["user_id"], community["id"])).fetchall()
    # Mark all as read
    db.execute(
        "UPDATE notifications SET is_read = 1 WHERE user_id = ? AND community_id = ?",
        (session["user_id"], community["id"])
    )
    db.commit()
    return render_template("community/notifications.html", community=community,
                           membership=g.membership, notifications=notifications)
