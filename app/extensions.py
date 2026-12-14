"""Flask extensions, instantiated once and bound in the app factory."""
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect

db = SQLAlchemy()


def _enable_sqlite_fk(app):
    """SQLite: claves foráneas, WAL, espera ante bloqueos y BEGIN IMMEDIATE (ver app/sqlite_tuning.py)."""
    with app.app_context():
        engine = db.engine
        if engine.dialect.name == "sqlite":
            from .sqlite_tuning import configure

            configure(app, engine)
migrate = Migrate()
csrf = CSRFProtect()
login_manager = LoginManager()
limiter = Limiter(key_func=get_remote_address, default_limits=[])

login_manager.login_view = "auth.login"
login_manager.login_message = "Inicia sesión para continuar."
login_manager.login_message_category = "info"
login_manager.session_protection = "strong"
