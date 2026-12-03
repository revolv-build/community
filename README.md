# Community

A community platform built with Flask. Discussion posts, member profiles, comments, and admin tools — all backed by SQLite.

---

## What's included

| Feature | Detail |
|---|---|
| Login / logout | Session-based, password hashed with bcrypt |
| Account settings | Name, email, password, bio, location, website |
| Role-based access | `admin` and `user` roles, decorator-protected routes |
| Admin panel | Add / delete users, assign roles |
| Discussion posts | Create, edit, delete posts with full text |
| Comments | Threaded comments on posts, delete by author or admin |
| Member directory | Searchable list of all community members |
| User profiles | Public profile pages with bio, location, website, post history |
| SQLite database | WAL mode, foreign keys, cascading deletes |
| Auto-setup | Creates a default admin account on first boot |
| Deploy | GitHub Actions → SSH → systemd |

---

## Local development

```bash
cd community
python3 -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt
python app.py              # migrations run automatically at boot
python -m pytest           # run the test suite (uses throwaway databases)
```

Visit `http://localhost:5001`

Default credentials on a brand-new database (change immediately):
- Email: `admin@example.com`
- Password: `changeme`

---

## Configuration

Copy `.env.example` to `.env` and update values:

```bash
cp .env.example .env
```

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | `change-me-in-production` | Flask session signing key |
| `PORT` | `5001` | Port to run on |
| `FLASK_DEBUG` | `0` | Set to `1` for debug mode |
| `RESEND_API_KEY` | (empty) | Enables transactional email |
| `COMMUNITY_DB_PATH` | `data/community.db` | SQLite database location |
| `COMMUNITY_UPLOAD_DIR` | `uploads/` | Where uploaded files are stored |

---

## Project structure

```
community/
├── app.py                  # Builds the Flask app: config, blueprints, security headers, error pages
├── core.py                 # Database, helpers, markdown, email, tokens, auth decorators
├── extensions.py           # CSRF protection + rate limiter
├── migrate.py              # Migration runner (python3 migrate.py to run by hand)
├── migrations/             # Numbered SQL migrations: 001_baseline.sql, 002_..., applied once each
├── blueprints/             # One module per feature, each with its own `bp`
│   ├── auth.py             # Register, login, password reset, email verification
│   ├── platform.py         # Dashboard, create/join community, legal pages
│   ├── account.py          # Profile, password, avatar, GDPR export/delete
│   ├── posts.py            # Feed, posts, comments, votes, drafts, bookmarks, notifications
│   ├── events.py           # Events, RSVPs, waitlist, calendar export
│   ├── resources.py        # Resource hub and uploaded files
│   ├── members.py          # Member directory and profiles
│   ├── settings.py         # Community settings, roles, invites, channels
│   ├── jobs.py             # Job board
│   ├── channels.py         # Blog, podcasts, news, newsletter
│   ├── insights.py         # Polls, points, rewards
│   ├── site.py             # Public site and Lander builder
│   └── admin.py            # Platform admin and impersonation
├── tests/                  # pytest suite (routes.txt is the URL snapshot)
├── templates/              # Jinja templates (community/ = in-community pages)
├── static/                 # style.css, site.css, vanilla JS
├── data/community.db       # SQLite database (not in git)
└── .github/workflows/
    └── deploy.yml          # Tests on every push/PR; deploys main only when tests pass
```

### Adding a feature
1. Create `blueprints/<feature>.py` with `bp = Blueprint("<feature>", __name__)` and add it to `blueprints/__init__.py`.
2. Need new tables or columns? Add `migrations/NNN_<description>.sql` with the next number. Never edit a migration that is already on main.
3. Add tests in `tests/`, then regenerate the route snapshot: `UPDATE_ROUTES=1 python -m pytest tests/test_routes.py -k table`.

---

## Deploying on the Revolv droplet

The droplet is at **165.22.123.55**, running Ubuntu, managed as root.

### Step 1 — SSH into the droplet

```bash
ssh root@165.22.123.55
```

### Step 2 — Clone and install

```bash
cd /root
git clone https://github.com/revolv-build/community
cd community
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### Step 3 — Configure environment

```bash
cp .env.example .env
nano .env   # Set a real SECRET_KEY
```

### Step 4 — Create a systemd service

```bash
nano /etc/systemd/system/community.service
```

```ini
[Unit]
Description=Community Flask service
After=network.target

[Service]
User=root
WorkingDirectory=/root/community
ExecStart=/root/community/venv/bin/gunicorn -w 2 -b 0.0.0.0:5001 app:app
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

```bash
systemctl daemon-reload
systemctl enable community
systemctl start community
systemctl status community
```

### Step 5 — DNS and Nginx

Add an A record: `community.revolv.uk → 165.22.123.55`

```bash
nano /etc/nginx/sites-available/community
```

```nginx
server {
    listen 80;
    server_name community.revolv.uk;

    location / {
        proxy_pass http://127.0.0.1:5001;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 120s;
    }
}
```

```bash
ln -s /etc/nginx/sites-available/community /etc/nginx/sites-enabled/
nginx -t
systemctl reload nginx
```

### Step 6 — HTTPS

```bash
certbot --nginx -d community.revolv.uk
```

### Step 7 — GitHub Actions

Add repo secrets: `SSH_HOST` = `165.22.123.55`, `SSH_PRIVATE_KEY` = your private key.

Update `.github/workflows/deploy.yml` service name to `community`.

---

## Useful commands

```bash
journalctl -u community -f          # Live logs
systemctl restart community          # Restart app
sqlite3 data/community.db ".tables"  # Check database
```
