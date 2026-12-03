"""Route-level safety net.

1. test_route_table_unchanged: the set of URL rules + methods must match tests/routes.txt exactly.
   Catches a route lost or renamed while moving code between blueprints. When you add a route on
   purpose, regenerate the file:  UPDATE_ROUTES=1 python3 -m pytest tests/test_routes.py -k table
2. Every GET page renders (no 500) for each kind of visitor.
3. Every POST handles a realistic form without a 500.
"""
import io
import os
from pathlib import Path

import pytest

from conftest import SEED

SNAPSHOT = Path(__file__).parent / "routes.txt"
S = SEED["slug"]

# Placeholders per URL rule. Argument names are reused with different meanings (cid is a comment
# under /c/<slug>/comments but a community under /admin/community), so fill by rule prefix.
def fill(rule):
    r = rule
    subs = [
        ("/c/<slug>/comments/<int:cid>", f"/c/{S}/comments/{SEED['comment']}"),
        ("/admin/community/<int:cid>", f"/admin/community/{SEED['community']}"),
        ("/c/<slug>/channel/<channel>/<int:eid>", f"/c/{S}/channel/blog/{SEED['entry']}"),
        ("/c/<slug>/channel/<channel>", f"/c/{S}/channel/blog"),
        ("/c/<slug>/events/<int:eid>", f"/c/{S}/events/{SEED['event']}"),
        ("/c/<slug>/insights/poll/<int:pid>", f"/c/{S}/insights/poll/{SEED['poll']}"),
        ("/c/<slug>/insights/reward/<int:rid>", f"/c/{S}/insights/reward/{SEED['reward']}"),
        ("/c/<slug>/resources/<int:rid>", f"/c/{S}/resources/{SEED['resource_link']}"),
        ("/c/<slug>/jobs/<int:jid>", f"/c/{S}/jobs/{SEED['job']}"),
        ("/c/<slug>/posts/<int:pid>", f"/c/{S}/posts/{SEED['post']}"),
        ("/c/<slug>/members/<int:uid>", f"/c/{S}/members/{SEED['member']}"),
        ("/c/<slug>/settings/remove/<int:uid>", f"/c/{S}/settings/remove/{SEED['member']}"),
        ("/c/<slug>/settings/role/<int:uid>", f"/c/{S}/settings/role/{SEED['member']}"),
        ("/c/<slug>", f"/c/{S}"),
        ("/join/<slug>", f"/join/{S}"),
        ("/remove/<int:uid>", f"/remove/{SEED['member']}"),
        ("/role/<int:uid>", f"/role/{SEED['member']}"),
        ("/admin/users/<int:uid>", f"/admin/users/{SEED['member']}"),
        ("<token>", "not-a-real-token"),
        ("/uploads/<path:filepath>", "/uploads/1/guide.pdf"),
        ("/static/<path:filename>", "/static/style.css"),
    ]
    for a, b in subs:
        r = r.replace(a, b)
    assert "<" not in r, f"No placeholder for {rule} -> {r}"
    return r


def route_table(app):
    rows = set()
    for rule in app.url_map.iter_rules():
        for m in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            rows.add(f"{m} {rule.rule}")
    return sorted(rows)


def test_route_table_unchanged(app):
    current = route_table(app)
    if os.environ.get("UPDATE_ROUTES"):
        SNAPSHOT.write_text("\n".join(current) + "\n")
    expected = SNAPSHOT.read_text().split("\n")
    expected = [x for x in expected if x]
    missing = sorted(set(expected) - set(current))
    added = sorted(set(current) - set(expected))
    assert not missing and not added, f"missing={missing} added={added}"


def get_rules(app):
    skip = {"/static/<path:filename>"}
    return sorted(r.rule for r in app.url_map.iter_rules() if "GET" in r.methods and r.rule not in skip)


def _all_get_rules():
    import app as m
    return get_rules(getattr(m, "app"))


GET_RULES = _all_get_rules()


@pytest.mark.parametrize("who", ["owner", "member", "padmin"])
@pytest.mark.parametrize("rule", GET_RULES)
def test_get_pages_render(login, rule, who):
    if rule == "/logout":
        pytest.skip("logs the user out; covered in test_auth")
    client = login(who)
    resp = client.get(fill(rule))
    assert resp.status_code < 500, f"{who} GET {rule} -> {resp.status_code}"


@pytest.mark.parametrize("rule", GET_RULES)
def test_get_pages_anonymous(client, rule):
    resp = client.get(fill(rule))
    assert resp.status_code < 500, f"anon GET {rule} -> {resp.status_code}"


@pytest.mark.parametrize("rule", GET_RULES)
def test_get_pages_outsider(login, rule):
    client = login("outsider")
    resp = client.get(fill(rule))
    assert resp.status_code < 500, f"outsider GET {rule} -> {resp.status_code}"


def test_member_pages_actually_render_content(login):
    """Guard against everything silently redirecting: key pages must return 200 with content."""
    c = login("member")
    for path, needle in [
        (f"/c/{S}/", "Owner&#39;s first post"),
        (f"/c/{S}/posts/1", "Great post"),
        (f"/c/{S}/events", "Monthly meetup"),
        (f"/c/{S}/events/1", "Monthly meetup"),
        (f"/c/{S}/resources", "Intro video"),
        (f"/c/{S}/members", "Mia Member"),
        (f"/c/{S}/jobs", "Editor"),
        (f"/c/{S}/jobs/1", "Acme"),
        (f"/c/{S}/insights", "What do you want?"),
        (f"/c/{S}/channel/blog", "Launch post"),
        (f"/c/{S}/channel/blog/1", "We launched"),
        (f"/c/{S}/bookmarks", "Owner&#39;s first post"),
        (f"/c/{S}/notifications", "Olive replied"),
        (f"/c/{S}/drafts", "Unfinished draft"),
        ("/dashboard", "Test Club"),
        ("/account", "Mia Member"),
    ]:
        r = c.get(path)
        assert r.status_code == 200, f"{path} -> {r.status_code}"
        assert needle in r.get_data(as_text=True), f"{path} missing {needle!r}"


def test_admin_pages_render_content(login):
    c = login("owner")
    for path in [f"/c/{S}/settings", f"/c/{S}/lander", f"/c/{S}/insights/create",
                 f"/c/{S}/insights/poll/1/results", f"/c/{S}/events/new", f"/c/{S}/events/1/edit",
                 f"/c/{S}/posts/new", f"/c/{S}/posts/1/edit", f"/c/{S}/resources/new", f"/c/{S}/jobs/post",
                 f"/c/{S}/channel/blog/new"]:
        r = c.get(path)
        assert r.status_code == 200, f"{path} -> {r.status_code}"
    c = login("padmin")
    for path in ["/admin", "/admin?tab=users", "/admin?tab=communities", "/admin/community/1"]:
        r = c.get(path)
        assert r.status_code == 200, f"{path} -> {r.status_code}"
    assert login("padmin").get(f"/c/{S}/site").status_code == 200


def test_json_and_files(login):
    c = login("member")
    r = c.get(f"/c/{S}/posts/1/json")
    assert r.status_code == 200 and r.is_json and r.json
    r = c.get(f"/c/{S}/events/1/ics")
    assert r.status_code == 200 and b"BEGIN:VCALENDAR" in r.data
    r = c.get("/uploads/1/guide.pdf")
    assert r.status_code == 200 and r.data.startswith(b"%PDF")
    r = c.get("/account/export")
    assert r.status_code == 200 and b"member@test.dev" in r.data


# ── POST routes: realistic payloads, no 500s ─────────────────────

def png_bytes():
    # 1x1 transparent PNG
    return (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
            b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


POSTS = {
    # rule: (who, form or callable returning form/json kwargs)
    "/account/avatar": ("member", lambda: {"data": {"avatar": (io.BytesIO(png_bytes()), "me.png")},
                                           "content_type": "multipart/form-data"}),
    "/account/delete": ("outsider", {}),
    "/account/password": ("member", {"current": "correct-horse-battery", "new": "another-long-password"}),
    "/account/profile": ("member", {"name": "Mia M", "email": "member@test.dev", "bio": "hi", "location": "Leeds",
                                    "website": "https://example.com"}),
    "/admin/community/<int:cid>/delete": ("padmin", {}),
    "/admin/community/<int:cid>/remove/<int:uid>": ("padmin", {}),
    "/admin/community/<int:cid>/role/<int:uid>": ("padmin", {"role": "admin"}),
    "/admin/stop-impersonating": ("padmin", {}),
    "/admin/users/<int:uid>/delete": ("padmin", {}),
    "/admin/users/<int:uid>/impersonate": ("padmin", {}),
    "/admin/users/<int:uid>/toggle-admin": ("padmin", {}),
    "/c/<slug>/channel/<channel>/<int:eid>/delete": ("owner", {}),
    "/c/<slug>/channel/<channel>/new": ("owner", {"title": "New blog", "body": "Body", "excerpt": "Ex",
                                                  "cover_url": "", "media_url": ""}),
    "/c/<slug>/comments/<int:cid>/award": ("owner", {"emoji": "brain"}),
    "/c/<slug>/comments/<int:cid>/delete": ("owner", {}),
    "/c/<slug>/comments/<int:cid>/vote": ("owner", {"value": "-1"}),
    "/c/<slug>/events/<int:eid>/delete": ("owner", {}),
    "/c/<slug>/events/<int:eid>/edit": ("owner", {"title": "Meetup v2", "description": "d", "event_date": "2027-02-01",
                                                   "event_time": "19:00", "end_time": "21:00", "location": "Zoom",
                                                   "location_type": "online", "link": "https://example.com", "capacity": "10",
                                                   "speakers": "Olive", "event_type": "workshop", "notes": "n",
                                                   "recording_url": "", "slides_url": ""}),
    "/c/<slug>/events/<int:eid>/rsvp": ("cadmin", {"status": "going"}),
    "/c/<slug>/events/new": ("owner", {"title": "New event", "description": "d", "event_date": "2027-03-01",
                                       "event_time": "10:00", "end_time": "11:00", "location": "Hall",
                                       "location_type": "in-person", "link": "", "capacity": "0", "speakers": "",
                                       "event_type": "event"}),
    "/c/<slug>/insights/create": ("owner", {"title": "New poll", "description": "d", "points_reward": "5",
                                            "question_0": "Why?", "type_0": "text", "options_0": "",
                                            "question_1": "Which?", "type_1": "choice", "options_1": "A,B"}),
    "/c/<slug>/insights/poll/<int:pid>/close": ("owner", {}),
    "/c/<slug>/insights/poll/<int:pid>/submit": ("cadmin", {"q_1": "Video", "q_2": "Video", "q_3": "5"}),
    "/c/<slug>/insights/reward/<int:rid>/claim": ("member", {}),
    "/c/<slug>/insights/rewards/create": ("owner", {"title": "Mug", "description": "A mug", "cost": "20", "quantity": "3"}),
    "/c/<slug>/insights/toggle": ("owner", {}),
    "/c/<slug>/jobs/<int:jid>/delete": ("owner", {}),
    "/c/<slug>/jobs/post": ("member", {"title": "Writer", "company": "Co", "company_logo": "", "company_url": "",
                                       "location": "Remote", "remote_type": "remote", "job_type": "contract",
                                       "category": "Content", "salary_min": "100", "salary_max": "200",
                                       "salary_currency": "GBP", "description": "Write", "apply_url": "https://example.com",
                                       "featured": ""}),
    "/c/<slug>/lander/save": ("owner", lambda: {"json": {"rows": [{"type": "hero", "title": "Hi"}]}}),
    "/c/<slug>/posts/<int:pid>/bookmark": ("member", {}),
    "/c/<slug>/posts/<int:pid>/comment": ("member", {"body": "Nice one @Olive", "parent_id": ""}),
    "/c/<slug>/posts/<int:pid>/delete": ("owner", {}),
    "/c/<slug>/posts/<int:pid>/edit": ("owner", {"title": "Edited", "body": "Edited body"}),
    "/c/<slug>/posts/<int:pid>/follow": ("cadmin", {}),
    "/c/<slug>/posts/<int:pid>/pin": ("owner", {}),
    "/c/<slug>/posts/<int:pid>/publish": ("member", {}),
    "/c/<slug>/posts/<int:pid>/vote": ("cadmin", {"value": "1"}),
    "/c/<slug>/posts/new": ("member", {"title": "A new question", "body": "Body", "category": "question"}),
    "/c/<slug>/resources/<int:rid>/delete": ("owner", {}),
    "/c/<slug>/resources/new": ("owner", lambda: {"data": {"title": "Doc", "description": "d", "tags": "a,b", "url": "",
                                                           "file": (io.BytesIO(b"%PDF-1.4 test"), "doc.pdf")},
                                                  "content_type": "multipart/form-data"}),
    "/c/<slug>/settings/announcement": ("owner", {"announcement": "New banner"}),
    "/c/<slug>/settings/channels": ("owner", {"channel": "podcasts"}),
    "/c/<slug>/settings/invite": ("owner", {"email": "outsider@test.dev", "role": "member"}),
    "/c/<slug>/settings/remove/<int:uid>": ("owner", {}),
    "/c/<slug>/settings/role/<int:uid>": ("owner", {"role": "admin"}),
    "/c/<slug>/settings/update": ("owner", lambda: {"data": {"name": "Test Club", "description": "d",
                                                             "welcome_message": "hi", "invite_only": "on",
                                                             "invite_code": "SECRET",
                                                             "banner": (io.BytesIO(png_bytes()), "b.png")},
                                                    "content_type": "multipart/form-data"}),
    "/communities/new": ("outsider", {"name": "Second Club", "slug": "second-club", "description": "d"}),
    "/forgot-password": (None, {"email": "member@test.dev"}),
    "/join/<slug>": ("outsider", {"invite_code": ""}),
    "/login": (None, None),        # covered in test_auth (time trap)
    "/register": (None, None),     # covered in test_auth (time trap)
    "/resend-verification": ("member", {}),
    "/reset-password/<token>": (None, {"password": "x" * 12, "password_confirm": "x" * 12}),
    "/screenshots/capture": (None, None),  # spawns a browser; never run in tests
}

POST_RULES = sorted(
    r.rule for r in __import__("app").app.url_map.iter_rules() if "POST" in r.methods
)


def test_every_post_route_has_a_payload():
    assert sorted(set(POST_RULES) - set(POSTS)) == []


@pytest.mark.parametrize("rule", POST_RULES)
def test_post_routes(login, client, rule):
    who, payload = POSTS[rule]
    if payload is None:
        pytest.skip("covered elsewhere")
    c = login(who) if who else client
    path = fill(rule)
    if rule == "/c/<slug>/posts/<int:pid>/publish":
        path = f"/c/{S}/posts/{SEED['draft']}/publish"
    kwargs = payload() if callable(payload) else {"data": payload}
    resp = c.post(path, **kwargs)
    assert resp.status_code < 500, f"{who} POST {rule} -> {resp.status_code}"
