"""Route blueprints. Each module defines `bp`; app.py registers them all (see ALL)."""
from blueprints.auth import bp as auth_bp
from blueprints.platform import bp as platform_bp
from blueprints.account import bp as account_bp
from blueprints.posts import bp as posts_bp
from blueprints.events import bp as events_bp
from blueprints.resources import bp as resources_bp
from blueprints.members import bp as members_bp
from blueprints.settings import bp as settings_bp
from blueprints.jobs import bp as jobs_bp
from blueprints.channels import bp as channels_bp
from blueprints.insights import bp as insights_bp
from blueprints.site import bp as site_bp
from blueprints.admin import bp as admin_bp

ALL = [auth_bp, platform_bp, account_bp, posts_bp, events_bp, resources_bp, members_bp, settings_bp, jobs_bp, channels_bp, insights_bp, site_bp, admin_bp]
