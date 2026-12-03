# Project: Community Platform

A multi-tenant community platform where anyone can create, manage, and grow their own community space. Built for community owners who want Q&A discussions, events, resources, and member engagement tools — all under one roof.

**Live:** https://community.revolv.uk
**Repo:** https://github.com/revolv-build/community

---

## Core Architecture

| Layer | Technology |
|---|---|
| **Framework** | Flask 3.x (Python 3.12) |
| **Database** | SQLite with WAL mode, foreign keys, cascading deletes |
| **Server** | Gunicorn (4 workers) behind Nginx reverse proxy |
| **Hosting** | DigitalOcean droplet at 165.22.123.55 (1 vCPU, 2GB RAM, Ubuntu) |
| **SSL** | Let's Encrypt via Certbot (auto-renewing) |
| **Email** | Resend API (transactional emails, not yet activated — needs API key) |
| **Process manager** | systemd (`community.service`) |
| **Static files** | Served directly by Nginx with gzip + 7-day cache |
| **Uploads** | Stored on disk at `/root/community/uploads/`, served by Nginx |

### Code layout (blueprints, since 2026-12-03)
- `app.py` builds the Flask app (config, extensions, blueprints, security headers, error pages) and exposes `app` for Gunicorn (`app:app`).
- `core.py` holds shared code: paths, `get_db()`, markdown, email, tokens, user/community helpers, auth decorators. It never needs the app object at import time; `core.init_app(app)` registers filters, the context processor and teardown.
- `extensions.py` holds `csrf` and `limiter` (created unbound, `init_app` in app.py).
- `blueprints/` has one module per feature (auth, platform, account, posts, events, resources, members, settings, jobs, channels, insights, site, admin), each with its own `bp`, registered via `blueprints.ALL`.
- Endpoint names are namespaced (`auth.login_page`), but templates use hard-coded paths, so URLs never changed. `tests/routes.txt` pins every URL and method.

### Multi-tenant model
- **Platform level:** User accounts, authentication, platform admin dashboard
- **Community level:** Each community at `/c/<slug>/` with isolated posts, events, resources, members
- **Membership roles:** owner > admin > member (per community)
- **Platform admin:** `is_admin` flag on users table — separate from community roles

---

## Database Schema (22 tables + schema_migrations)

Schema lives in `migrations/` (see Migrations below). `001_baseline.sql` is the production schema as of 2026-12-03.

```
users           — Platform accounts (name, email, password_hash, is_admin, email_verified, bio, location, website)
communities     — Tenant spaces (name, slug, description, owner_id, banner_path, lander_config, insights_enabled)
memberships     — User ↔ Community join table (role: owner/admin/member)
posts           — Discussion posts scoped to community (title, body, category)
comments        — Threaded comments on posts (parent_id for nesting)
votes           — Post upvotes/downvotes (+1/-1)
comment_votes   — Comment upvotes/downvotes
comment_awards  — Emoji reactions on comments (fire/love/brain/clap/star/hundred)
bookmarks       — User's saved posts
follows         — Post follow for notifications
notifications   — In-app notification queue
events          — Community events (date, time, location, type, link)
rsvps           — Event RSVP (going/maybe)
resources       — File uploads and video embeds (PDF, video, link)
polls           — Multi-question insight polls
poll_questions  — Questions within a poll (text/choice/rating)
poll_responses  — Member answers
points_ledger   — Points economy transaction log
rewards         — Claimable rewards set by admin
reward_claims   — Reward redemption records
content_entries — Blog/podcast/news/newsletter channel entries
jobs            — Job board listings
```

### Migrations
- `migrations/NNN_description.sql`, applied once each in number order and recorded in `schema_migrations`.
- They run automatically at app boot (`core.init_db()` → `migrate.run_migrations`) under a file lock, so the 4 Gunicorn workers don't race. Run by hand: `python3 migrate.py`.
- Each file runs in a transaction; a failure rolls back and leaves it unrecorded.
- **Never edit or renumber a migration that is on main.** Add a new one. Plain `ALTER TABLE ... ADD COLUMN` is fine (no try/except needed: it only runs once).

---

## Deployment

- **Repo:** `revolv-build/community` on GitHub, `main` branch only
- **Server:** SSH as root to 165.22.123.55
- **CI/CD:** GitHub Actions (`.github/workflows/deploy.yml`): the `test` job runs pytest on every push and PR; `deploy` runs only for pushes to main **after tests pass**: SSH, `git pull`, `pip install -r requirements.txt`, `systemctl restart community`. Migrations apply on restart.
- **This server is production.** Claude Code sessions run in `/root/community`, the live folder. Nginx serves `static/` from disk and Gunicorn loads code from it on restart. Never edit or switch branches there for feature work: use a git worktree (e.g. `git worktree add /root/community-<topic> <branch>`) and test with `COMMUNITY_DB_PATH` pointing at a copy of the database.
- **systemd:** `/etc/systemd/system/community.service` — auto-restarts on crash
- **Nginx:** `/etc/nginx/sites-available/community` — SSL, gzip, static file serving, upload serving
- **DNS:** `community.revolv.uk` → A record → 165.22.123.55 (Cloudflare or DNS provider)
- **Logs:** `journalctl -u community -f` or `/var/log/community.log` (Gunicorn access log)

### Manual deploy
```bash
ssh root@165.22.123.55
cd /root/community
git pull origin main
pip install -r requirements.txt
systemctl restart community
```

---

## Key Decisions Log

**2026-04-03** — Chose SQLite over PostgreSQL for initial build. Simple, zero-config, good enough for early users. Will need migration to PostgreSQL when concurrent writes become an issue (~50+ active users).

**2026-04-03** — Single `app.py` monolith. Faster to build and iterate. Will refactor into blueprints when the file exceeds ~3,000 lines or when multiple developers are contributing.

**2026-04-03** — Path-based multi-tenancy (`/c/<slug>/`) over subdomain-based. Single deployment, single SSL cert, simpler DNS. Subdomain routing can be added later as a premium feature.

**2026-04-03** — Chose Resend over SendGrid/Mailgun for transactional email. Better DX, generous free tier (3,000/month), simple REST API with no SDK dependency.

**2026-04-03** — No JavaScript framework. Vanilla JS only (lightbox.js, csrf.js, inline scripts). Keeps the stack simple and the page weight low. Will reassess if we need real-time features (WebSocket).

**2026-04-03** — Native HTML5 drag-and-drop for the Lander page builder instead of a library like SortableJS. Works well enough, zero dependencies.

**2026-04-03** — Points economy in Insight Loop uses a ledger pattern (append-only `points_ledger` table) rather than a balance field on users. Provides full audit trail and prevents race conditions.

**2026-04-03** — Bot protection uses honeypot + time trap instead of CAPTCHA. No external dependencies, no UX friction, blocks ~90% of automated signups. Cloudflare Turnstile can be added later if needed.

**2026-12-03** — Split `app.py` into blueprints + `core.py`, following the layout of the more advanced Phoenix codebase. A script moved code verbatim, so behaviour is identical: all pages rendered byte-identical before and after against a copy of live data.

**2026-12-03** — Numbered SQL migrations replace `CREATE TABLE IF NOT EXISTS` + ad-hoc `ALTER TABLE`. Prompted by finding 8 tables (jobs, polls, rewards, points, content) that existed only in the live DB, so fresh installs were broken.

**2026-12-03** — Deploys are gated on the pytest suite passing in GitHub Actions.

**2026-12-03** — Phoenix features (courses, quizzes, challenges, programmes, paid membership) will be ported one at a time onto our schema (`communities`/`memberships`), not dropped in: Phoenix's tables, routes and platform dependencies conflict with ours.

---

## Current State

### Built and working
- Multi-tenant community platform (create, join, manage communities)
- Q&A discussion board with upvotes/downvotes, categories, search, sort (new/top/discussed)
- Lightbox post viewer with AJAX comment submission
- Nested comment threads with votes and emoji awards
- User flair system (Top 1%/5%/10%/25% Contributor)
- Events system with RSVP and calendar view
- Resource hub with file uploads and video embeds (YouTube/Vimeo/Loom)
- Member directory and public profiles
- Bookmarks, follows, notification system
- Customisable community banner
- Drag-and-drop landing page builder (Lander) with 9 row types
- Public community site at `/c/<slug>/site` (no auth required)
- Insight Loop: polls, points economy, rewards store, leaderboard
- Platform admin dashboard with community management and user impersonation
- Yellow admin bar for platform admins
- Left sidebar navigation with role-based sections
- Starter question CTA for new members
- Registration and login with bot protection (CSRF, honeypot, time trap, rate limiting)
- Security headers, session fixation prevention, file upload MIME validation
- Mobile responsive with hamburger sidebar drawer
- Custom error pages (404, 500, 429)
- Password reset flow (via Resend — needs API key to activate)
- Email verification on registration (via Resend — needs API key to activate)
- Playwright screenshot tool for multi-device previews
- Gunicorn + Nginx production setup with gzip and caching

### Not yet activated (needs config)
- **Resend email:** Set `RESEND_API_KEY` in `.env` to activate password reset and verification emails
- **Production secret key:** Set `SECRET_KEY` in `.env` (app refuses to boot with default in production mode)

### Known issues / tech debt
- Bot time trap is bypassable: a POST without the hidden `_ts` field skips the check (`int("0")` → elapsed is huge). Should reject a missing or invalid `_ts`.
- `/c/<slug>/lander/save` is `@csrf.exempt`. Low risk (JSON body needs a CORS preflight) but should send the CSRF header instead.
- Fresh installs seed `admin@example.com` / `changeme`. Should require setting the password on first boot.
- Deploy script runs `source venv/bin/activate`, but the server has no venv: gunicorn is `/usr/local/bin/gunicorn` on system Python. The step fails harmlessly; tidy one way or the other.
- Some templates from the original single-tenant build are still in `templates/` (home.html, members.html, post.html, profile.html, new_post.html) — orphaned, can be deleted
- Screenshots are from the old single-tenant version — need recapturing
- SQLite will bottleneck under concurrent write load — plan PostgreSQL migration
- Tests cover routes and core flows (330 tests) but not templates' JS behaviour or email content
- No rich text editor — posts and comments are plain text only
- No avatar/profile photo uploads — using initial letter badges
- No OAuth (Google/GitHub login)
- No real-time updates (WebSocket/SSE)
- No background job queue — emails sent synchronously in request cycle
- `datetime.utcnow()` deprecation warnings — should migrate to `datetime.now(UTC)`

---

## Patterns & Conventions

### Route structure
- **Platform routes:** `/login`, `/register`, `/dashboard`, `/account`, `/admin`
- **Community routes:** `/c/<slug>/` prefix for all community-scoped pages
- **API/JSON routes:** `/c/<slug>/posts/<id>/json` for lightbox data
- **Admin routes:** `/admin`, `/admin/community/<id>`, `/admin/users/<id>/...`

### Auth decorators
- `@login_required` — any authenticated user
- `@platform_admin_required` — `is_admin` flag on users table
- `@community_member_required` — sets `g.community` and `g.membership`
- `@community_admin_required` — community owner or admin role

### Database access
- `get_db()` (in `core.py`) — returns SQLite connection from Flask `g` object, auto-closed on teardown. Path comes from `app.config["DATABASE"]` (env `COMMUNITY_DB_PATH`, default `data/community.db`)
- `sqlite3.Row` row factory — access columns by name
- All queries use parameterised `?` placeholders (no SQL injection)

### Template hierarchy
- `templates/base.html` — platform-level layout (top nav)
- `templates/community/base.html` — community-level layout (sidebar + main content)
- Standalone templates for auth pages (login, register, forgot password)

### CSS
- `static/style.css` — all platform and community styles (~900 rules)
- `static/site.css` — public landing page styles
- Dark theme throughout (#0f0f0f background, #ccc text)
- No CSS framework — all custom

### JavaScript
- `static/csrf.js` — auto-injects CSRF tokens into forms and fetch calls
- `static/lightbox.js` — post lightbox with AJAX loading and form interception
- Inline JS in lander.html for drag-and-drop builder
- No build step, no bundling, no framework

### Tests
- `python3 -m pytest` (config in `pytest.ini`). Each test gets a fresh copy of a seeded database (`tests/conftest.py`: community `test-club` with owner/admin/member, an outsider and a platform admin). Use the `login("member")` and `db` fixtures.
- `tests/test_routes.py` checks the route table against `tests/routes.txt`, renders every GET page for 5 user types and runs every POST with a realistic payload. A new POST route must be added to its `POSTS` table. After adding routes: `UPDATE_ROUTES=1 python3 -m pytest tests/test_routes.py -k table`.
- Write behaviour tests that check the database, not just status codes.

### Security layers
CSRF (Flask-WTF) → Rate limiting (Flask-Limiter) → Honeypot → Time trap → Security headers → Session regeneration → Upload MIME validation

---

## Do Not Touch

- **`/etc/nginx/sites-available/community`** — SSL cert paths are managed by Certbot. Don't modify the `listen 443 ssl` block or cert paths.
- **`/etc/systemd/system/community.service`** — changing the port here requires matching change in Nginx config.
- **`data/community.db`** — live database with user data. Never delete in production. Change the schema only by adding a numbered file in `migrations/`.
- **Brandkit on port 5000** — another app runs on this server at port 5000. Don't use that port.
- **The `_serializer` secret** — token signing uses `app.secret_key`. Changing the secret key invalidates all active password reset and email verification tokens.

---

## Session Protocol

At the end of every session, before finishing:
1. Update **Current State** to reflect what changed
2. Add a dated entry to **Session Log**
3. Add any new architectural decisions to **Key Decisions Log**
4. Commit the updated CLAUDE.md to GitHub with the message: `docs: session log YYYY-MM-DD`

---

## Session Log

### 2026-04-03 / 2026-04-04
**First build session — everything from zero to production.**

Built:
- Complete multi-tenant community platform from a single-file Flask starter
- Q&A board with voting, categories, search, nested comments, emoji awards
- Events, resources, member directory, profiles
- Lightbox post viewer with AJAX
- Bookmarks, follows, notifications
- Community banner and landing page builder (Lander)
- Insight Loop (polls, points, rewards, leaderboard)
- Platform admin dashboard with impersonation
- Security hardening (CSRF, rate limiting, honeypot, time trap, headers, session fixation, upload validation)
- Mobile responsive with sidebar drawer
- Error pages (404, 500, 429)
- Email system via Resend (password reset + email verification)
- Production deployment on DigitalOcean with Gunicorn + Nginx + systemd

Decisions made:
- SQLite for now, PostgreSQL later
- Single app.py monolith for speed
- Path-based multi-tenancy
- Resend for email
- No JS framework
- Ledger pattern for points economy

Seeded "The Content Cooking Club" community with 5 members, 13 posts, realistic comments, an event, polls, and rewards.

Where we left off:
- Email system built but not activated (needs Resend API key + domain verification)
- Next priorities from the audit: avatar uploads, moderation tools, Stripe billing
- Orphaned templates from single-tenant era can be cleaned up

### 2026-04-04
**QOL improvements for community owners.**

Built:
- Rich text editor (EasyMDE + Python-Markdown + bleach) with dark theme
- Pinned/sticky posts with 📌 toggle for admins, always sort to top
- Welcome message automation — configurable message sent as notification on join

Also built:
- Toggleable content channels: Blog, Podcasts, News, Newsletter with listing + detail + sidebar
- Notification bell with unread count badge in sidebar
- Relative timestamps everywhere (|timeago filter + JS timeago)
- Announcement banner system (configurable, dismissible, purple gradient)
- @mentions in comments with notifications
- Favicon (SVG) and OG meta tags on all pages
- Seeded 8 content entries across all channels

Also built:
- Major event upgrade: .ics calendar export, Google/Outlook calendar links, capacity/waitlist with auto-promote, auto discussion threads, event types, speakers, post-event content (recording/slides/notes)
- Admin dashboard redesigned as "Command Centre" with pulsing Live indicator, colour-coded stats, icon tabs
- Admin bar redesigned with gradient, icons, mobile-responsive (icons only on small screens)
- Clean feed previews (strip_markdown removes syntax from preview text)
- Profile photo uploads on Account page
- Toast notifications replacing flash messages (auto-dismiss, stacked, animated)
- Cleaned up 5 orphaned templates and test data
- Footer with Terms/Privacy/Support links and placeholder legal pages

Also built:
- Job board with filters, featured listings, salary display, company logos, posting flow
- 7 new Lander row types (16 total): Logo Wall, Pricing Table, Who Is This For, Founder Bio, Content Preview, Events Teaser, Video Hero
- Responsive fixed-width styles for public site
- Onboarding checklist on feed (complete profile, post, comment, RSVP) with progress bar
- Draft posts with Save as Draft button, drafts page, publish action
- Loading skeleton shimmer animation for lightbox
- Seeded 8 realistic job listings

Also built:
- Keyboard shortcuts (J/K navigate, Enter opens lightbox)
- Read state on posts (dimmed after clicking, persists in localStorage)
- Back to top floating button
- Invite codes for private communities (toggle + code in settings, enforced on join)
- Dashboard empty state for new users with guided action cards
- GDPR data export (/account/export downloads all data as JSON)
- GDPR account deletion (/account/delete with cascading deletes)
- Cookie consent banner (bottom bar, localStorage dismiss)

Where we left off:
- Resend API key still needs configuring for live emails
- Admin login: haydn@revolv.uk
- Next priorities: email digest, moderation tools, custom categories admin, member roles/badges
- Longer term: Stripe billing, PostgreSQL migration, Slack/Discord webhooks, OAuth login
- app.py is now ~3,500 lines — should split into blueprints in next session

### 2026-12-03
**Phase 1 of adopting the Phoenix architecture: blueprints, migrations, tests. No user-facing changes.**

Context: Haydn shared `community-features-2026-12-03.tgz`, community features from the Phoenix / This Therapy Thing codebase (courses, quizzes, challenges, programmes, Zoom live sessions, Stripe membership, funnel), all as Flask blueprints with numbered migrations and pytest tests. It can't be dropped in (conflicting `communities` table, same `/c/<slug>` routes, needs payments/crypto/shop/mailer modules), so we adopt its structure first, then port features.

Done (branch `refactor/blueprints-migrations`):
- Committed the pending sidebar v2 redesign on main (it was already live on disk via Nginx)
- `migrate.py` + `migrations/001_baseline.sql` (exact live schema, verified column-for-column, no-op on live)
- `app.py` split into `core.py`, `extensions.py`, 13 blueprints; `app.py` is now ~85 lines
- pytest suite: 330 tests (route snapshot, all pages × 5 user types, all POSTs, auth/permissions/joining/posts/RSVP waitlist/points/roles/impersonation/GDPR, CSRF, rate limiting, tokens, migrations)
- Verified: tests green before and after the split; 216 page renders against a live-data copy byte-identical old vs new; gunicorn 4-worker boot applies the baseline once
- CI runs tests on push/PR, deploys main only on green

Where we left off:
- Branch needs review + merge to deploy. The first deploy just records `001_baseline` in `schema_migrations` on the live DB (no schema change)
- Next: port Phoenix features. Suggested order: courses → challenges → quizzes → paid membership (Stripe) → live sessions (Zoom)
- Fix the tech-debt security items above (time trap, lander CSRF, default admin)
