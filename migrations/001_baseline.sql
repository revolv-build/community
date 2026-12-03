-- 001 baseline: the schema as it stood in production on 2026-12-03 (22 tables).
-- Written with IF NOT EXISTS so it is a no-op on the existing live database and
-- builds a complete schema on a fresh one. Never edit this file: add a new numbered migration.

CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    email           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash   TEXT NOT NULL,
    is_admin        INTEGER NOT NULL DEFAULT 0,
    bio             TEXT DEFAULT '',
    location        TEXT DEFAULT '',
    website         TEXT DEFAULT '',
    created         TEXT NOT NULL,
    email_verified  INTEGER NOT NULL DEFAULT 0,
    avatar_path     TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS communities (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    slug            TEXT NOT NULL UNIQUE,
    description     TEXT DEFAULT '',
    owner_id        INTEGER NOT NULL,
    created         TEXT NOT NULL,
    banner_path     TEXT DEFAULT '',
    lander_config   TEXT DEFAULT '',
    insights_enabled INTEGER NOT NULL DEFAULT 1,
    welcome_message TEXT DEFAULT '',
    channel_podcasts INTEGER NOT NULL DEFAULT 0,
    channel_news    INTEGER NOT NULL DEFAULT 0,
    channel_blog    INTEGER NOT NULL DEFAULT 0,
    channel_newsletter INTEGER NOT NULL DEFAULT 0,
    announcement    TEXT DEFAULT '',
    channel_jobs    INTEGER NOT NULL DEFAULT 0,
    invite_only     INTEGER NOT NULL DEFAULT 0,
    invite_code     TEXT DEFAULT '',
    FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS memberships (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL,
    community_id    INTEGER NOT NULL,
    role            TEXT NOT NULL DEFAULT 'member',
    joined          TEXT NOT NULL,
    UNIQUE(user_id, community_id),
    FOREIGN KEY (community_id) REFERENCES communities(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS posts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id    INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    title           TEXT NOT NULL,
    body            TEXT DEFAULT '',
    created         TEXT NOT NULL,
    updated         TEXT NOT NULL,
    category        TEXT DEFAULT '',
    is_pinned       INTEGER NOT NULL DEFAULT 0,
    is_draft        INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (community_id) REFERENCES communities(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS comments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id         INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    body            TEXT NOT NULL,
    created         TEXT NOT NULL,
    parent_id       INTEGER DEFAULT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id    INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    title           TEXT NOT NULL,
    description     TEXT DEFAULT '',
    event_date      TEXT NOT NULL,
    event_time      TEXT DEFAULT '',
    end_time        TEXT DEFAULT '',
    location        TEXT DEFAULT '',
    location_type   TEXT NOT NULL DEFAULT 'in-person',
    link            TEXT DEFAULT '',
    created         TEXT NOT NULL,
    capacity        INTEGER DEFAULT 0,
    recording_url   TEXT DEFAULT '',
    slides_url      TEXT DEFAULT '',
    notes           TEXT DEFAULT '',
    speakers        TEXT DEFAULT '',
    post_id         INTEGER DEFAULT NULL,
    event_type      TEXT DEFAULT 'event',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (community_id) REFERENCES communities(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS rsvps (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id        INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    status          TEXT NOT NULL DEFAULT 'going',
    created         TEXT NOT NULL,
    waitlist        INTEGER DEFAULT 0,
    UNIQUE(event_id, user_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS resources (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id    INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    title           TEXT NOT NULL,
    description     TEXT DEFAULT '',
    resource_type   TEXT NOT NULL DEFAULT 'file',
    file_path       TEXT DEFAULT '',
    file_name       TEXT DEFAULT '',
    file_size       INTEGER DEFAULT 0,
    url             TEXT DEFAULT '',
    tags            TEXT DEFAULT '',
    created         TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (community_id) REFERENCES communities(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS votes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id         INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    value           INTEGER NOT NULL DEFAULT 0,
    created         TEXT NOT NULL,
    UNIQUE(post_id, user_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS bookmarks (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id         INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    created         TEXT NOT NULL,
    UNIQUE(post_id, user_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS follows (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id         INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    created         TEXT NOT NULL,
    UNIQUE(post_id, user_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS notifications (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL,
    community_id    INTEGER NOT NULL,
    post_id         INTEGER,
    type            TEXT NOT NULL,
    message         TEXT NOT NULL,
    is_read         INTEGER NOT NULL DEFAULT 0,
    created         TEXT NOT NULL,
    FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE SET NULL,
    FOREIGN KEY (community_id) REFERENCES communities(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS comment_votes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    comment_id      INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    value           INTEGER NOT NULL DEFAULT 0,
    created         TEXT NOT NULL,
    UNIQUE(comment_id, user_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (comment_id) REFERENCES comments(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS comment_awards (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    comment_id      INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    emoji           TEXT NOT NULL,
    created         TEXT NOT NULL,
    UNIQUE(comment_id, user_id, emoji),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (comment_id) REFERENCES comments(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS polls (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id    INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    title           TEXT NOT NULL,
    description     TEXT DEFAULT '',
    points_reward   INTEGER NOT NULL DEFAULT 10,
    status          TEXT NOT NULL DEFAULT 'active',
    created         TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (community_id) REFERENCES communities(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS poll_questions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    poll_id         INTEGER NOT NULL,
    question        TEXT NOT NULL,
    question_type   TEXT NOT NULL DEFAULT 'text',
    options         TEXT DEFAULT '',
    sort_order      INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (poll_id) REFERENCES polls(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS poll_responses (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    poll_id         INTEGER NOT NULL,
    question_id     INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    answer          TEXT NOT NULL,
    created         TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (question_id) REFERENCES poll_questions(id) ON DELETE CASCADE,
    FOREIGN KEY (poll_id) REFERENCES polls(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS points_ledger (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL,
    community_id    INTEGER NOT NULL,
    amount          INTEGER NOT NULL,
    reason          TEXT NOT NULL,
    ref_type        TEXT DEFAULT '',
    ref_id          INTEGER DEFAULT NULL,
    created         TEXT NOT NULL,
    FOREIGN KEY (community_id) REFERENCES communities(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS rewards (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id    INTEGER NOT NULL,
    title           TEXT NOT NULL,
    description     TEXT DEFAULT '',
    cost            INTEGER NOT NULL DEFAULT 50,
    quantity        INTEGER NOT NULL DEFAULT -1,
    active          INTEGER NOT NULL DEFAULT 1,
    created         TEXT NOT NULL,
    FOREIGN KEY (community_id) REFERENCES communities(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reward_claims (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    reward_id       INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    community_id    INTEGER NOT NULL,
    created         TEXT NOT NULL,
    FOREIGN KEY (community_id) REFERENCES communities(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (reward_id) REFERENCES rewards(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS content_entries (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id    INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    channel         TEXT NOT NULL,
    title           TEXT NOT NULL,
    body            TEXT DEFAULT '',
    excerpt         TEXT DEFAULT '',
    cover_url       TEXT DEFAULT '',
    media_url       TEXT DEFAULT '',
    published       INTEGER NOT NULL DEFAULT 1,
    created         TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (community_id) REFERENCES communities(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS jobs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    community_id    INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    title           TEXT NOT NULL,
    company         TEXT NOT NULL,
    company_logo    TEXT DEFAULT '',
    company_url     TEXT DEFAULT '',
    location        TEXT DEFAULT '',
    remote_type     TEXT DEFAULT 'on-site',
    job_type        TEXT DEFAULT 'full-time',
    category        TEXT DEFAULT '',
    salary_min      INTEGER DEFAULT 0,
    salary_max      INTEGER DEFAULT 0,
    salary_currency TEXT DEFAULT 'USD',
    description     TEXT DEFAULT '',
    apply_url       TEXT DEFAULT '',
    featured        INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'active',
    expires         TEXT DEFAULT '',
    created         TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (community_id) REFERENCES communities(id) ON DELETE CASCADE
);
