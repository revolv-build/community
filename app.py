"""
Community Platform
──────────────────
A multi-tenant community platform where anyone can create and manage
their own community space. Each community has its own members, posts,
and discussions — all under one roof.

Layout:
  app.py          this file: builds the Flask app, config, security headers, error pages, boot
  core.py         database, helpers, markdown, email, tokens, auth decorators
  extensions.py   CSRF + rate limiter
  migrate.py      numbered SQL migrations in migrations/
  blueprints/     one module per feature, each with its own `bp`

Gunicorn loads `app:app`.
"""
import os

from dotenv import load_dotenv

load_dotenv()  # before importing core: it reads paths and keys from the environment

from flask import Flask, render_template, request  # noqa: E402

import core  # noqa: E402
from blueprints import ALL as BLUEPRINTS  # noqa: E402
from extensions import csrf, limiter  # noqa: E402

# ── Config ────────────────────────────────────────────────────────

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-me-in-production")
app.config["MAX_CONTENT_LENGTH"] = core.MAX_UPLOAD_MB * 1024 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("FLASK_ENV") == "production"
app.config["PERMANENT_SESSION_LIFETIME"] = 86400 * 7  # 7 days
app.config["WTF_CSRF_TIME_LIMIT"] = 3600  # 1 hour CSRF token validity
app.config["DATABASE"] = str(core.DB_PATH)
DEFAULT_PORT = int(os.environ.get("PORT", 5001))

# Refuse to boot with default secret key in production
if os.environ.get("FLASK_ENV") == "production" and app.secret_key == "change-me-in-production":
    raise RuntimeError("SECRET_KEY must be set in production. Generate one with: python3 -c \"import secrets; print(secrets.token_hex(32))\"")

csrf.init_app(app)
limiter.init_app(app)
core.init_app(app)
for bp in BLUEPRINTS:
    app.register_blueprint(bp)


# Security headers
@app.after_request
def set_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.is_secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


# ── Error Handlers ────────────────────────────────────────────────

@app.errorhandler(404)
def page_not_found(e):
    return render_template("errors/404.html"), 404


@app.errorhandler(500)
def internal_error(e):
    return render_template("errors/500.html"), 500


@app.errorhandler(429)
def rate_limited(e):
    return render_template("errors/429.html"), 429


# ── Boot ─────────────────────────────────────────────────────────

core.init_db()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG", "0") == "1", host="0.0.0.0", port=DEFAULT_PORT)
