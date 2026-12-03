"""The protections the other tests switch off: CSRF and rate limiting must still be wired up."""
import pytest

from conftest import SEED, _limiter

S = SEED["slug"]


@pytest.fixture
def csrf_on(app):
    app.config["WTF_CSRF_ENABLED"] = True
    yield app
    app.config["WTF_CSRF_ENABLED"] = False


def test_csrf_blocks_post_without_token(csrf_on, login, db):
    c = login("member")
    r = c.post(f"/c/{S}/posts/new", data={"title": "No token", "body": "b", "category": ""})
    assert r.status_code == 400
    assert db.execute("SELECT COUNT(*) FROM posts WHERE title = 'No token'").fetchone()[0] == 0


def test_csrf_lander_save_is_exempt(csrf_on, login):
    # Existing behaviour: the Lander builder posts JSON without a token.
    r = login("owner").post(f"/c/{S}/lander/save", json={"rows": []})
    assert r.status_code < 400


def test_security_headers(client):
    r = client.get("/")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_login_rate_limited(app, client):
    lim = _limiter()
    lim.enabled = True
    lim.reset()
    try:
        codes = [client.post("/login", data={"email": "x@test.dev", "password": "nope", "_ts": "0"}).status_code
                 for _ in range(11)]
    finally:
        lim.enabled = False
        lim.reset()
    assert codes[:10].count(429) == 0 and codes[10] == 429


def test_reset_token_roundtrip(app, client, db):
    import core
    with app.test_request_context():
        token = core.generate_token(SEED["member"], salt="password-reset")
        assert core.verify_token(token, salt="password-reset") == SEED["member"]
        assert core.verify_token(token, salt="email-verify") is None
    r = client.post(f"/reset-password/{token}", data={"password": "brand-new-pass", "password_confirm": "brand-new-pass"})
    assert r.status_code == 302
    from werkzeug.security import check_password_hash
    h = db.execute("SELECT password_hash FROM users WHERE id = ?", (SEED["member"],)).fetchone()[0]
    assert check_password_hash(h, "brand-new-pass")
