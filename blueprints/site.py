"""Public community site and the Lander page builder."""
import json

from flask import Blueprint, abort, g, render_template, request

from core import community_admin_required, get_db
from extensions import csrf

bp = Blueprint("site", __name__)

# ── Community: Lander (Page Builder) ─────────────────────────────

@bp.route("/c/<slug>/lander")
@community_admin_required
def community_lander(slug):
    community = g.community
    config = community["lander_config"] or "[]"
    return render_template("community/lander.html", community=community,
                           membership=g.membership, config=config)

@bp.route("/c/<slug>/lander/save", methods=["POST"])
@csrf.exempt
@community_admin_required
def community_lander_save(slug):
    community = g.community
    config = request.get_json()
    if config is None:
        return {"error": "Invalid JSON"}, 400
    db = get_db()
    db.execute("UPDATE communities SET lander_config = ? WHERE id = ?",
               (json.dumps(config), community["id"]))
    db.commit()
    return {"ok": True}

@bp.route("/c/<slug>/site")
def community_site(slug):
    """Public landing page — no auth required."""
    db = get_db()
    community = db.execute("SELECT * FROM communities WHERE slug = ?", (slug,)).fetchone()
    if not community:
        abort(404)
    config = json.loads(community["lander_config"] or "[]")
    member_count = db.execute(
        "SELECT COUNT(*) FROM memberships WHERE community_id = ?", (community["id"],)
    ).fetchone()[0]
    return render_template("community/site.html", community=community,
                           rows=config, member_count=member_count)
