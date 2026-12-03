"""Insight Loop: polls, the points ledger, rewards and leaderboard."""
from datetime import datetime
from flask import Blueprint, flash, g, redirect, render_template, request, session

from core import community_admin_required, community_member_required, get_db

bp = Blueprint("insights", __name__)

# ── Community: Insight Loop ──────────────────────────────────────

def get_user_points(user_id, community_id):
    return get_db().execute(
        "SELECT COALESCE(SUM(amount), 0) FROM points_ledger WHERE user_id = ? AND community_id = ?",
        (user_id, community_id)
    ).fetchone()[0]

@bp.route("/c/<slug>/insights")
@community_member_required
def community_insights(slug):
    db = get_db()
    community = g.community
    if not community["insights_enabled"]:
        flash("Insight Loop is not enabled for this community.", "error")
        return redirect(f"/c/{slug}/")

    polls = db.execute("""
        SELECT p.*, u.name AS creator_name,
               (SELECT COUNT(DISTINCT pr.user_id) FROM poll_responses pr WHERE pr.poll_id = p.id) AS response_count,
               (SELECT COUNT(*) FROM poll_questions pq WHERE pq.poll_id = p.id) AS question_count
        FROM polls p JOIN users u ON p.user_id = u.id
        WHERE p.community_id = ? AND p.status = 'active'
        ORDER BY p.created DESC
    """, (community["id"],)).fetchall()

    # Check which polls the user has already answered
    answered_polls = set()
    for p in polls:
        answered = db.execute(
            "SELECT 1 FROM poll_responses WHERE poll_id = ? AND user_id = ? LIMIT 1",
            (p["id"], session["user_id"])
        ).fetchone()
        if answered:
            answered_polls.add(p["id"])

    my_points = get_user_points(session["user_id"], community["id"])

    rewards = db.execute(
        "SELECT * FROM rewards WHERE community_id = ? AND active = 1 ORDER BY cost ASC",
        (community["id"],)
    ).fetchall()

    # Points leaderboard top 10
    leaderboard = db.execute("""
        SELECT u.id, u.name, SUM(pl.amount) AS total_points
        FROM points_ledger pl JOIN users u ON pl.user_id = u.id
        WHERE pl.community_id = ?
        GROUP BY pl.user_id ORDER BY total_points DESC LIMIT 10
    """, (community["id"],)).fetchall()

    return render_template("community/insights.html", community=community,
                           membership=g.membership, polls=polls,
                           answered_polls=answered_polls, my_points=my_points,
                           rewards=rewards, leaderboard=leaderboard)

@bp.route("/c/<slug>/insights/poll/<int:pid>")
@community_member_required
def community_poll_view(slug, pid):
    db = get_db()
    community = g.community
    poll = db.execute("SELECT p.*, u.name AS creator_name FROM polls p JOIN users u ON p.user_id = u.id WHERE p.id = ? AND p.community_id = ?",
                      (pid, community["id"])).fetchone()
    if not poll:
        flash("Poll not found.", "error")
        return redirect(f"/c/{slug}/insights")
    questions = db.execute("SELECT * FROM poll_questions WHERE poll_id = ? ORDER BY sort_order", (pid,)).fetchall()
    already_answered = db.execute("SELECT 1 FROM poll_responses WHERE poll_id = ? AND user_id = ? LIMIT 1",
                                  (pid, session["user_id"])).fetchone() is not None
    return render_template("community/poll.html", community=community,
                           membership=g.membership, poll=poll, questions=questions,
                           already_answered=already_answered)

@bp.route("/c/<slug>/insights/poll/<int:pid>/submit", methods=["POST"])
@community_member_required
def community_poll_submit(slug, pid):
    db = get_db()
    community = g.community
    poll = db.execute("SELECT * FROM polls WHERE id = ? AND community_id = ? AND status = 'active'",
                      (pid, community["id"])).fetchone()
    if not poll:
        flash("Poll not found.", "error")
        return redirect(f"/c/{slug}/insights")
    # Check not already answered
    already = db.execute("SELECT 1 FROM poll_responses WHERE poll_id = ? AND user_id = ? LIMIT 1",
                         (pid, session["user_id"])).fetchone()
    if already:
        flash("You've already answered this poll.", "error")
        return redirect(f"/c/{slug}/insights")

    questions = db.execute("SELECT * FROM poll_questions WHERE poll_id = ?", (pid,)).fetchall()
    now = datetime.utcnow().isoformat()
    for q in questions:
        answer = request.form.get(f"q_{q['id']}", "").strip()
        if answer:
            db.execute("INSERT INTO poll_responses (poll_id, question_id, user_id, answer, created) VALUES (?,?,?,?,?)",
                       (pid, q["id"], session["user_id"], answer, now))

    # Award points
    db.execute("INSERT INTO points_ledger (user_id, community_id, amount, reason, ref_type, ref_id, created) VALUES (?,?,?,?,?,?,?)",
               (session["user_id"], community["id"], poll["points_reward"],
                f'Completed poll: {poll["title"]}', 'poll', pid, now))
    db.commit()
    flash(f"Thanks! You earned {poll['points_reward']} points.", "success")
    return redirect(f"/c/{slug}/insights")

@bp.route("/c/<slug>/insights/poll/<int:pid>/results")
@community_member_required
def community_poll_results(slug, pid):
    db = get_db()
    community = g.community
    poll = db.execute("SELECT * FROM polls WHERE id = ? AND community_id = ?",
                      (pid, community["id"])).fetchone()
    if not poll:
        flash("Poll not found.", "error")
        return redirect(f"/c/{slug}/insights")
    questions = db.execute("SELECT * FROM poll_questions WHERE poll_id = ? ORDER BY sort_order", (pid,)).fetchall()
    results = {}
    for q in questions:
        responses = db.execute("SELECT answer, COUNT(*) AS cnt FROM poll_responses WHERE question_id = ? GROUP BY answer ORDER BY cnt DESC",
                               (q["id"],)).fetchall()
        total = sum(r["cnt"] for r in responses)
        results[q["id"]] = {"responses": responses, "total": total}
    response_count = db.execute("SELECT COUNT(DISTINCT user_id) FROM poll_responses WHERE poll_id = ?", (pid,)).fetchone()[0]
    is_admin = g.membership["role"] in ("owner", "admin")
    return render_template("community/poll_results.html", community=community,
                           membership=g.membership, poll=poll, questions=questions,
                           results=results, response_count=response_count, is_admin=is_admin)

@bp.route("/c/<slug>/insights/reward/<int:rid>/claim", methods=["POST"])
@community_member_required
def community_claim_reward(slug, rid):
    db = get_db()
    community = g.community
    reward = db.execute("SELECT * FROM rewards WHERE id = ? AND community_id = ? AND active = 1",
                        (rid, community["id"])).fetchone()
    if not reward:
        flash("Reward not found.", "error")
        return redirect(f"/c/{slug}/insights")
    my_points = get_user_points(session["user_id"], community["id"])
    if my_points < reward["cost"]:
        flash("Not enough points.", "error")
        return redirect(f"/c/{slug}/insights")
    if reward["quantity"] != -1:
        claimed = db.execute("SELECT COUNT(*) FROM reward_claims WHERE reward_id = ?", (rid,)).fetchone()[0]
        if claimed >= reward["quantity"]:
            flash("Reward is sold out.", "error")
            return redirect(f"/c/{slug}/insights")
    now = datetime.utcnow().isoformat()
    db.execute("INSERT INTO reward_claims (reward_id, user_id, community_id, created) VALUES (?,?,?,?)",
               (rid, session["user_id"], community["id"], now))
    db.execute("INSERT INTO points_ledger (user_id, community_id, amount, reason, ref_type, ref_id, created) VALUES (?,?,?,?,?,?,?)",
               (session["user_id"], community["id"], -reward["cost"],
                f'Claimed reward: {reward["title"]}', 'reward', rid, now))
    db.commit()
    flash(f"Reward claimed! '{reward['title']}'", "success")
    return redirect(f"/c/{slug}/insights")

# Admin: Create poll
@bp.route("/c/<slug>/insights/create", methods=["GET", "POST"])
@community_admin_required
def community_create_poll(slug):
    community = g.community
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        points = int(request.form.get("points_reward", 10))
        if not title:
            flash("Title is required.", "error")
            return redirect(f"/c/{slug}/insights/create")
        db = get_db()
        now = datetime.utcnow().isoformat()
        cursor = db.execute("INSERT INTO polls (community_id, user_id, title, description, points_reward, created) VALUES (?,?,?,?,?,?)",
                            (community["id"], session["user_id"], title, description, points, now))
        poll_id = cursor.lastrowid
        # Parse questions from form
        i = 0
        while True:
            q = request.form.get(f"question_{i}", "").strip()
            if not q:
                break
            qtype = request.form.get(f"type_{i}", "text")
            options = request.form.get(f"options_{i}", "").strip()
            db.execute("INSERT INTO poll_questions (poll_id, question, question_type, options, sort_order) VALUES (?,?,?,?,?)",
                       (poll_id, q, qtype, options, i))
            i += 1
        db.commit()
        flash("Poll created!", "success")
        return redirect(f"/c/{slug}/insights")
    return render_template("community/create_poll.html", community=community, membership=g.membership)

# Admin: Create reward
@bp.route("/c/<slug>/insights/rewards/create", methods=["POST"])
@community_admin_required
def community_create_reward(slug):
    community = g.community
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    cost = int(request.form.get("cost", 50))
    quantity = int(request.form.get("quantity", -1))
    if not title:
        flash("Reward title is required.", "error")
        return redirect(f"/c/{slug}/insights")
    db = get_db()
    db.execute("INSERT INTO rewards (community_id, title, description, cost, quantity, created) VALUES (?,?,?,?,?,?)",
               (community["id"], title, description, cost, quantity, datetime.utcnow().isoformat()))
    db.commit()
    flash("Reward added!", "success")
    return redirect(f"/c/{slug}/insights")

# Admin: Toggle insights
@bp.route("/c/<slug>/insights/toggle", methods=["POST"])
@community_admin_required
def community_toggle_insights(slug):
    db = get_db()
    community = g.community
    new_val = 0 if community["insights_enabled"] else 1
    db.execute("UPDATE communities SET insights_enabled = ? WHERE id = ?", (new_val, community["id"]))
    db.commit()
    flash(f"Insight Loop {'enabled' if new_val else 'disabled'}.", "success")
    return redirect(f"/c/{slug}/settings?tab=general")

# Admin: Close poll
@bp.route("/c/<slug>/insights/poll/<int:pid>/close", methods=["POST"])
@community_admin_required
def community_close_poll(slug, pid):
    db = get_db()
    db.execute("UPDATE polls SET status = 'closed' WHERE id = ? AND community_id = ?", (pid, g.community["id"]))
    db.commit()
    flash("Poll closed.", "success")
    return redirect(f"/c/{slug}/insights")
