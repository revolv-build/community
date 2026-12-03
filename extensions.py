"""Flask extensions, created unbound so blueprints can import them; app.py calls init_app()."""
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect

csrf = CSRFProtect()
limiter = Limiter(get_remote_address, default_limits=["200 per minute"], storage_uri="memory://")
