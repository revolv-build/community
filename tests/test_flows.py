"""Behaviour tests for the flows that matter most: they check the database, not just status codes."""
import time

from conftest import PASSWORD, SEED

S = SEED["slug"]


def old_ts():
    return str(int(time.time()) - 10)


# ── Auth ─────────────────────────────────────────────────────────

def test_register_creates_user_and_logs_in(client, db):
    r = client.post("/register", data={"name": "New Person", "email": "New@Test.dev", "password": "longenough1",
                                       "password_confirm": "longenough1", "_ts": old_ts(), "website_url": ""})
    assert r.status_code == 302 and r.headers["Location"].endswith("/dashboard")
    assert db.execute("SELECT name FROM users WHERE email = 'new@test.dev'").fetchone()["name"] == "New Person"
    assert client.get("/dashboard").status_code == 200


def test_register_rejects_bots_and_bad_input(client, db):
    before = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    base = {"name": "Bot", "email": "bot@test.dev", "password": "longenough1", "password_confirm": "longenough1"}
    client.post("/register", data={**base, "_ts": old_ts(), "website_url": "http://spam"})       # honeypot
    client.post("/register", data={**base, "_ts": str(int(time.time())), "website_url": ""})     # too fast
    client.post("/register", data={**base, "_ts": old_ts(), "password_confirm": "different1"})   # mismatch
    client.post("/register", data={**base, "_ts": old_ts(), "password": "short", "password_confirm": "short"})
    client.post("/register", data={**base, "email": "member@test.dev", "_ts": old_ts()})         # duplicate
    assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == before


def test_login_logout(client):
    r = client.post("/login", data={"email": "member@test.dev", "password": "wrong", "_ts": old_ts()})
    assert r.status_code == 200 and b"Invalid email or password" in r.data
    r = client.post("/login", data={"email": "MEMBER@test.dev", "password": PASSWORD, "_ts": old_ts()})
    assert r.status_code == 302 and r.headers["Location"].endswith("/dashboard")
    with client.session_transaction() as s:
        assert s["user_id"] == SEED["member"]
    client.get("/logout")
    with client.session_transaction() as s:
        assert "user_id" not in s


def test_protected_pages_redirect_anonymous(client):
    for path in ["/dashboard", "/account", f"/c/{S}/", f"/c/{S}/settings", "/admin"]:
        r = client.get(path)
        assert r.status_code == 302, path


# ── Permissions ──────────────────────────────────────────────────

def test_outsider_cannot_see_community(login):
    r = login("outsider").get(f"/c/{S}/")
    assert r.status_code == 302 and "/dashboard" in r.headers["Location"]


def test_member_cannot_reach_admin_pages(login, db):
    c = login("member")
    assert c.get(f"/c/{S}/settings").status_code == 302
    c.post(f"/c/{S}/settings/role/{SEED['cadmin']}", data={"role": "member"})
    assert db.execute("SELECT role FROM memberships WHERE user_id = ?", (SEED["cadmin"],)).fetchone()["role"] == "admin"
    assert c.get("/admin").status_code == 302


def test_member_cannot_delete_someone_elses_post(login, db):
    login("member").post(f"/c/{S}/posts/{SEED['post']}/delete")
    assert db.execute("SELECT COUNT(*) FROM posts WHERE id = ?", (SEED["post"],)).fetchone()[0] == 1


# ── Joining ──────────────────────────────────────────────────────

def test_join_open_community_sends_welcome(login, db):
    login("outsider").post(f"/join/{S}", data={})
    assert db.execute("SELECT role FROM memberships WHERE user_id = ?", (SEED["outsider"],)).fetchone()["role"] == "member"
    n = db.execute("SELECT message FROM notifications WHERE user_id = ? AND type = 'welcome'", (SEED["outsider"],)).fetchone()
    assert n["message"] == "Welcome!"


def test_join_invite_only_needs_code(login, db):
    db.execute("UPDATE communities SET invite_only = 1, invite_code = 'OPEN-SESAME'")
    db.commit()
    c = login("outsider")
    c.post(f"/join/{S}", data={"invite_code": "wrong"})
    assert db.execute("SELECT COUNT(*) FROM memberships WHERE user_id = ?", (SEED["outsider"],)).fetchone()[0] == 0
    c.post(f"/join/{S}", data={"invite_code": "OPEN-SESAME"})
    assert db.execute("SELECT COUNT(*) FROM memberships WHERE user_id = ?", (SEED["outsider"],)).fetchone()[0] == 1


# ── Posts & comments ─────────────────────────────────────────────

def test_post_lifecycle(login, db):
    c = login("member")
    r = c.post(f"/c/{S}/posts/new", data={"title": "Fresh", "body": "Body", "category": "general"})
    assert r.status_code == 302
    pid = db.execute("SELECT id FROM posts WHERE title = 'Fresh'").fetchone()["id"]
    c.post(f"/c/{S}/posts/{pid}/edit", data={"title": "Fresh v2", "body": "Body 2"})
    assert db.execute("SELECT title FROM posts WHERE id = ?", (pid,)).fetchone()["title"] == "Fresh v2"
    c.post(f"/c/{S}/posts/{pid}/delete")
    assert db.execute("SELECT COUNT(*) FROM posts WHERE id = ?", (pid,)).fetchone()[0] == 0


def test_draft_then_publish(login, db):
    c = login("member")
    c.post(f"/c/{S}/posts/new", data={"title": "Later", "body": "b", "category": "", "save_draft": "1"})
    row = db.execute("SELECT id, is_draft FROM posts WHERE title = 'Later'").fetchone()
    assert row["is_draft"] == 1
    c.post(f"/c/{S}/posts/{row['id']}/publish")
    assert db.execute("SELECT is_draft FROM posts WHERE id = ?", (row["id"],)).fetchone()["is_draft"] == 0


def test_vote_toggle_and_bookmark(login, db):
    c = login("cadmin")
    c.post(f"/c/{S}/posts/1/vote", data={"value": "1"})
    assert db.execute("SELECT value FROM votes WHERE post_id = 1 AND user_id = ?", (SEED["cadmin"],)).fetchone()["value"] == 1
    c.post(f"/c/{S}/posts/1/bookmark")
    assert db.execute("SELECT COUNT(*) FROM bookmarks WHERE post_id = 1 AND user_id = ?", (SEED["cadmin"],)).fetchone()[0] == 1
    c.post(f"/c/{S}/posts/1/bookmark")
    assert db.execute("SELECT COUNT(*) FROM bookmarks WHERE post_id = 1 AND user_id = ?", (SEED["cadmin"],)).fetchone()[0] == 0


def test_comment_notifies_followers_and_mentions(login, db):
    before = db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]
    login("cadmin").post(f"/c/{S}/posts/1/comment", data={"body": "Hey @Mia what do you think?", "parent_id": ""})
    assert db.execute("SELECT COUNT(*) FROM comments WHERE body LIKE 'Hey @Mia%'").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] > before


def test_pin_by_admin(login, db):
    login("owner").post(f"/c/{S}/posts/2/pin")
    assert db.execute("SELECT is_pinned FROM posts WHERE id = 2").fetchone()["is_pinned"] == 1


def test_markdown_is_sanitised(login, db):
    c = login("member")
    c.post(f"/c/{S}/posts/new", data={"title": "XSS", "body": "<script>alert(1)</script>**bold**", "category": ""})
    pid = db.execute("SELECT id FROM posts WHERE title = 'XSS'").fetchone()["id"]
    html = c.get(f"/c/{S}/posts/{pid}").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html and "<strong>bold</strong>" in html


# ── Events ───────────────────────────────────────────────────────

def test_rsvp_capacity_waitlist_and_promotion(login, db):
    # Seed event capacity 2, member already going.
    login("cadmin").post(f"/c/{S}/events/1/rsvp", data={"status": "going"})
    login("owner").post(f"/c/{S}/events/1/rsvp", data={"status": "going"})  # third person: waitlisted
    rows = {r["user_id"]: r["waitlist"] for r in db.execute("SELECT user_id, waitlist FROM rsvps WHERE event_id = 1")}
    assert rows == {SEED["member"]: 0, SEED["cadmin"]: 0, SEED["owner"]: 1}
    login("member").post(f"/c/{S}/events/1/rsvp", data={"status": "not-going"})
    assert db.execute("SELECT waitlist FROM rsvps WHERE user_id = ?", (SEED["owner"],)).fetchone()["waitlist"] == 0


# ── Insight Loop: points economy ─────────────────────────────────

def points(db, uid):
    return db.execute("SELECT COALESCE(SUM(amount), 0) FROM points_ledger WHERE user_id = ?", (uid,)).fetchone()[0]


def test_poll_submit_awards_points_once(login, db):
    c = login("cadmin")
    c.post(f"/c/{S}/insights/poll/1/submit", data={"q_1": "Video", "q_2": "Video", "q_3": "4"})
    assert points(db, SEED["cadmin"]) == 10
    c.post(f"/c/{S}/insights/poll/1/submit", data={"q_1": "Again", "q_2": "Audio", "q_3": "5"})
    assert points(db, SEED["cadmin"]) == 10


def test_claim_reward_spends_points(login, db):
    c = login("member")  # seeded with 100 points; reward costs 50
    c.post(f"/c/{S}/insights/reward/1/claim")
    assert points(db, SEED["member"]) == 50
    c.post(f"/c/{S}/insights/reward/1/claim")
    c.post(f"/c/{S}/insights/reward/1/claim")  # not enough points now
    assert points(db, SEED["member"]) == 0
    assert db.execute("SELECT COUNT(*) FROM reward_claims WHERE user_id = ?", (SEED["member"],)).fetchone()[0] == 2


# ── Settings & roles ─────────────────────────────────────────────

def test_owner_changes_role_and_removes_member(login, db):
    c = login("owner")
    c.post(f"/c/{S}/settings/role/{SEED['member']}", data={"role": "admin"})
    assert db.execute("SELECT role FROM memberships WHERE user_id = ?", (SEED["member"],)).fetchone()["role"] == "admin"
    c.post(f"/c/{S}/settings/remove/{SEED['member']}")
    assert db.execute("SELECT COUNT(*) FROM memberships WHERE user_id = ?", (SEED["member"],)).fetchone()[0] == 0


def test_toggle_channel(login, db):
    login("owner").post(f"/c/{S}/settings/channels", data={"channel": "podcasts"})
    assert db.execute("SELECT channel_podcasts FROM communities WHERE id = 1").fetchone()[0] == 0


# ── Platform admin ───────────────────────────────────────────────

def test_impersonate_and_switch_back(login, client):
    c = login("padmin")
    c.post(f"/admin/users/{SEED['member']}/impersonate")
    with c.session_transaction() as s:
        assert s["user_id"] == SEED["member"] and s["impersonator_id"] == SEED["padmin"]
    c.post("/admin/stop-impersonating")
    with c.session_transaction() as s:
        assert s["user_id"] == SEED["padmin"] and "impersonator_id" not in s


def test_non_admin_cannot_impersonate(login):
    c = login("member")
    c.post(f"/admin/users/{SEED['owner']}/impersonate")
    with c.session_transaction() as s:
        assert s["user_id"] == SEED["member"]


# ── Account / GDPR ───────────────────────────────────────────────

def test_account_delete_cascades(login, db):
    login("member").post("/account/delete")
    uid = SEED["member"]
    assert db.execute("SELECT COUNT(*) FROM users WHERE id = ?", (uid,)).fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM memberships WHERE user_id = ?", (uid,)).fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM posts WHERE user_id = ?", (uid,)).fetchone()[0] == 0
