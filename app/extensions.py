"""Flask extensions, instantiated once and bound in the app factory."""
from flask import current_app, request
from flask_limiter import Limiter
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


def remote_ip() -> str:
    """IP real del visitante.

    Detrás de un proxy inverso (PythonAnywhere, nginx…) ``remote_addr`` es la IP del proxy, igual para todos:
    si el límite de intentos se contara con ella, bastaría un atacante para dejar sin acceso al resto.
    Se lee de la cabecera que el proxy sobrescribe (CLIENT_IP_HEADER, por defecto X-Real-IP). Si la app se
    expone directamente a internet, sin proxy, hay que dejar CLIENT_IP_HEADER vacío: un cliente podría falsearla.
    """
    header = current_app.config.get("CLIENT_IP_HEADER")
    if header:
        value = (request.headers.get(header) or "").split(",")[-1].strip()
        if value:
            return value[:64]
    return request.remote_addr or "?"


limiter = Limiter(key_func=remote_ip, default_limits=[])

login_manager.login_view = "auth.login"
login_manager.login_message = "Inicia sesión para continuar."
login_manager.login_message_category = "info"
login_manager.session_protection = "strong"
