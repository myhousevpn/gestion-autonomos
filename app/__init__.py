"""Gestión Autónomos — application factory.

Arquitectura (blueprints):
    auth        Login + 2FA obligatorio (TOTP) + códigos de recuperación
    admin       Gestión de usuarios y roles
    main        Inicio (resumen)
    contacts    Clientes y proveedores
    invoices    Facturas emitidas/recibidas, series, PDF
    documents   Ficheros físicos (PDF/imagen) y visor
    verifactu   Registros encadenados, QR, activación
    fiscal      Modelos AEAT, calendario de plazos y ayuda
    dashboard   Gráficos de ingresos/gastos
    settings    Perfil fiscal, apariencia, seguridad, tokens MCP
    mcp         Servidor MCP (Model Context Protocol) sobre HTTP
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, redirect, render_template, request, session, url_for
from flask_login import current_user

from .config import INSTANCE_DIR, get_config
from .extensions import csrf, db, limiter, login_manager, migrate


def create_app(config_name: str | None = None) -> Flask:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    app = Flask(__name__, instance_path=str(INSTANCE_DIR), instance_relative_config=False)
    app.config.from_object(get_config(config_name))
    if not app.debug and not app.testing:
        logging.basicConfig(level=logging.INFO)  # antes de inicializar nada: así se ve también el arranque

    key = app.config["SECRET_KEY"]
    if not key:
        raise RuntimeError(
            "SECRET_KEY no está configurada. Copia .env.example a .env y define una clave aleatoria."
        )
    # Con la clave firma la app las sesiones y cifra los secretos del 2FA: la del ejemplo es pública y una corta
    # se puede adivinar; con cualquiera de las dos, un tercero podría fabricarse una sesión de administrador.
    if not app.testing and (len(key) < 32 or "cambia-esto" in key):
        raise RuntimeError(
            "SECRET_KEY es la del ejemplo o tiene menos de 32 caracteres. Genera una propia con:\n"
            '  python -c "import secrets; print(secrets.token_urlsafe(64))"\ny ponla en el fichero .env.'
        )

    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    # --- Extensions ---------------------------------------------------------
    db.init_app(app)
    from .extensions import _enable_sqlite_fk

    _enable_sqlite_fk(app)
    # Ruta absoluta: «flask db upgrade» funciona desde cualquier carpeta (tareas programadas, consola web…)
    migrate.init_app(app, db, directory=str(Path(__file__).resolve().parent.parent / "migrations"), render_as_batch=True)
    csrf.init_app(app)
    login_manager.init_app(app)
    limiter.init_app(app)

    from .models import User

    @login_manager.user_loader
    def load_user(user_id: str):
        import hmac

        uid, _, nonce = str(user_id).partition(".")
        if not uid.isdigit():
            return None
        user = db.session.get(User, int(uid))
        if not user or not user.is_active or user.is_entity:  # una entidad nunca inicia sesión
            return None
        # sesión emitida antes de cerrar sesión, cambiar la contraseña o restablecer el 2FA: ya no vale
        return user if hmac.compare_digest(nonce, user.session_nonce or "") else None

    # --- Blueprints -----------------------------------------------------------
    from .admin.routes import bp as admin_bp
    from .auth.routes import bp as auth_bp
    from .contacts.routes import bp as contacts_bp
    from .dashboard.routes import bp as dashboard_bp
    from .documents.routes import bp as documents_bp
    from .fiscal.routes import bp as fiscal_bp
    from .invoices.routes import bp as invoices_bp
    from .main.routes import bp as main_bp
    from .mcp.routes import bp as mcp_bp
    from .bio.routes import bp as bio_bp
    from .finance.routes import bp as finance_bp
    from .quotes.routes import bp as quotes_bp
    from .rentals.routes import bp as rentals_bp
    from .social.routes import bp as social_bp
    from .settings.routes import bp as settings_bp
    from .verifactu.routes import bp as verifactu_bp
    from .accounting.routes import bp as accounting_bp
    from .fiscal.presentacion_routes import bp as presentacion_bp
    from .legal.routes import bp as legal_bp
    from .labor.routes import bp as labor_bp
    from .ticketbai.routes import bp as ticketbai_bp
    from .holders.routes import bp as holders_bp

    for bp in (auth_bp, admin_bp, main_bp, contacts_bp, invoices_bp, documents_bp, verifactu_bp,
               fiscal_bp, rentals_bp, finance_bp, bio_bp, quotes_bp, social_bp, dashboard_bp, settings_bp, mcp_bp,
               accounting_bp, presentacion_bp, legal_bp, labor_bp, ticketbai_bp, holders_bp):
        app.register_blueprint(bp)

    # The MCP endpoint is authenticated with bearer tokens, not cookies: no CSRF.
    csrf.exempt(mcp_bp)

    # --- Templates, security, CLI -------------------------------------------
    from .cli import register_cli
    from .security import register_security_headers
    from .utils import register_template_filters

    register_template_filters(app)
    from .legal.sources import for_area as _fuentes_area

    app.jinja_env.globals["fuentes_area"] = _fuentes_area
    register_security_headers(app)
    register_cli(app)
    _register_context(app)
    _register_guards(app)
    _register_errors(app)

    return app


def _register_context(app: Flask) -> None:
    from .models import TaxProfile, UserSettings

    from .models import operation_label

    app.jinja_env.globals["operation_label"] = operation_label
    from .fiscal import indirectos as _ind

    def _rate_options(tax: str) -> list[tuple[str, str]]:
        if tax == "IVA":
            return [(r, f"{r} %") for r in ("21", "10", "5", "4", "2", "0")]
        return _ind.rate_options(tax)

    app.jinja_env.globals["tax_rate_options"] = _rate_options
    app.jinja_env.globals["default_tax_rate"] = lambda tax: f"{_ind.default_rate(tax, None).normalize():f}"

    from .tenancy import current_holder, holder_name, holders_of

    app.jinja_env.globals["holder_name"] = holder_name

    @app.context_processor
    def inject_branding():
        settings = None
        profile = None
        holder = None
        holders = []
        if current_user.is_authenticated:
            holder = current_holder._get_current_object()
            holders = holders_of(current_user._get_current_object())
            settings = UserSettings.query.filter_by(user_id=holder.id).first()
            profile = TaxProfile.query.filter_by(user_id=holder.id).first()
        from .ticketbai.service import territory_of
        from .fiscal.indirectos import tax_for_profile

        has_foreign = False
        if current_user.is_authenticated:
            from .models import ForeignAsset

            has_foreign = ForeignAsset.query.filter_by(user_id=holder.id).first() is not None
        legal_missing = []
        if current_user.is_authenticated and current_user.is_admin and not app.config.get("LOCAL_MODE"):
            from .legal.operator import missing as _legal_missing

            legal_missing = _legal_missing()
        return {
            "legal_missing": legal_missing,
            "impuesto_indirecto": tax_for_profile(profile),
            "tiene_bienes_extranjero": has_foreign,
            "brand": settings,
            "titular": holder,
            "titulares": holders,
            "profile": profile,
            "territorio_fiscal": territory_of(profile) if profile else "comun",
            "app_name": (profile.nombre_comercial if profile and profile.nombre_comercial else "Gestión Autónomos"),
        }


def _register_guards(app: Flask) -> None:
    """Tras iniciar sesión: cambio de contraseña obligatorio y aceptación de las condiciones vigentes."""

    open_endpoints = {"static", "main.favicon", "auth.logout", "auth.change_password", "mcp.endpoint", "mcp.info"}

    from .legal.operator import LEGAL_VERSION

    # Los textos legales se pueden leer siempre; el resto exige haber aceptado la versión vigente.
    legal_endpoints = {"main.accept_terms", "main.terms", "main.privacy", "main.legal_notice"}

    @app.before_request
    def _local_only_host():
        """Instalación local: la web solo atiende a «127.0.0.1» o «localhost». Así una página de Internet no puede
        usarla con un nombre propio que apunte a 127.0.0.1 (DNS rebinding), p. ej. para crear la cuenta antes que
        el usuario."""
        if not app.config.get("LOCAL_MODE"):
            return None
        host = (request.host or "").rsplit(":", 1)[0] if not (request.host or "").startswith("[") \
            else (request.host or "").split("]")[0] + "]"
        if host.lower() not in {"127.0.0.1", "localhost", "[::1]"}:
            from flask import abort

            abort(400)
        return None

    @app.before_request
    def _sane_date_params():
        """Un ejercicio «99999» o un mes «abc» en la URL no son un error del servidor: petición no válida."""
        from flask import abort

        if request.endpoint in (None, "static", "mcp.endpoint"):
            return None
        values = request.values
        for key, low, high in (("ejercicio", 2000, 2100), ("anio", 2000, 2100), ("mes", 1, 12)):
            raw = (values.get(key) or "").strip()
            # Solo los números fuera de rango (un texto cualquiera ya lo ignora cada pantalla y usa la fecha de hoy)
            if raw.lstrip("+-").isdigit() and raw.isascii() and len(raw) < 12 and not low <= int(raw) <= high:
                abort(400)
            if len(raw) >= 12 and raw.lstrip("+-").isdigit():
                abort(400)
        return None

    @app.before_request
    def _force_flows():
        if not current_user.is_authenticated or request.endpoint in open_endpoints:
            return None
        if request.endpoint and request.endpoint.startswith("auth."):
            return None
        if current_user.must_change_password:
            return redirect(url_for("auth.change_password"))
        session.permanent = True
        if request.endpoint not in legal_endpoints and current_user.terms_version != LEGAL_VERSION and \
                not app.config.get("LOCAL_MODE"):
            return redirect(url_for("main.accept_terms"))
        return None

    from .tenancy import register_holder_guard

    register_holder_guard(app)


def _register_errors(app: Flask) -> None:
    @app.errorhandler(400)
    def bad_request(e):
        return render_template("errors/error.html", code=400, title="Petición no válida",
                               message="La petición no es válida o el formulario ha caducado. Vuelve a intentarlo."), 400

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/error.html", code=403, title="Acceso denegado",
                               message="No tienes permiso para ver esta página."), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/error.html", code=404, title="Página no encontrada",
                               message="Lo que buscas no existe o se ha movido."), 404

    @app.errorhandler(413)
    def too_large(e):
        mb = app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024)
        if request.path.startswith("/mcp"):
            return {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32600, "message": f"Petición demasiado grande (máximo {mb} MB)."}}, 413
        return render_template("errors/error.html", code=413, title="Fichero demasiado grande",
                               message=f"El tamaño máximo permitido es {mb} MB."), 413

    @app.errorhandler(429)
    def too_many(e):
        if request.path.startswith("/mcp"):
            return {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32000, "message": "Demasiadas peticiones: espera un minuto y reintenta."}}, 429
        return render_template("errors/error.html", code=429, title="Demasiados intentos",
                               message="Por seguridad, espera un minuto antes de volver a intentarlo."), 429

    from sqlalchemy.exc import OperationalError

    @app.errorhandler(OperationalError)
    def db_busy(e):
        """SQLite ocupado más allá del busy_timeout: nunca se pierde nada (la transacción se deshace)."""
        db.session.rollback()
        msg = str(getattr(e, "orig", e)).lower()
        if "locked" not in msg and "busy" not in msg:
            app.logger.exception("Error de base de datos")
            return server_error(e)
        app.logger.warning("SQLite ocupado en %s %s", request.method, request.path)
        if request.method == "GET" and not request.args.get("_reintento"):
            args = request.args.to_dict(flat=False) | {"_reintento": ["1"]}
            return redirect(url_for(request.endpoint, **(request.view_args or {}), **args))
        if request.path.startswith("/mcp"):
            return {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32000, "message": "Base de datos ocupada: reintenta en unos segundos."}}, 503
        resp = render_template("errors/error.html", code=503, title="Mucha actividad ahora mismo",
                               message="Otra operación estaba guardando datos y no se ha podido completar la tuya. "
                                       "No se ha guardado nada a medias: vuelve atrás y repítela."), 503
        return resp[0], 503, {"Retry-After": "5"}

    from sqlalchemy.exc import IntegrityError

    @app.errorhandler(IntegrityError)
    def conflict(e):
        """Dos operaciones a la vez sobre lo mismo (p. ej. dos facturas emitidas en el mismo instante): la base de
        datos impide el duplicado y la segunda se repite sin más; no se guarda nada a medias."""
        db.session.rollback()
        app.logger.warning("Conflicto de integridad en %s %s: %s", request.method, request.path,
                           str(getattr(e, "orig", e))[:200])
        if request.path.startswith("/mcp"):
            return {"jsonrpc": "2.0", "id": None,
                    "error": {"code": -32000, "message": "Otra operación ha coincidido con esta: repítela."}}, 409
        return render_template("errors/error.html", code=409, title="Operación simultánea",
                               message="Otra operación ha coincidido con la tuya y no se ha guardado nada. "
                                       "Vuelve atrás y repítela."), 409

    @app.errorhandler(500)
    def server_error(e):
        db.session.rollback()
        if request.path.startswith("/mcp"):
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": "Error interno."}}, 500
        return render_template("errors/error.html", code=500, title="Error interno",
                               message="Ha ocurrido un error inesperado. Inténtalo de nuevo."), 500
