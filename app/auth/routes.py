"""Authentication: password + mandatory TOTP 2FA.

Flow
----
1. ``/login``: e-mail + password. On success the user is *not* logged in yet:
   we store a short-lived "pre-2FA" marker in the session.
2. If the user has no confirmed TOTP → ``/2fa/configurar`` (QR + confirmation).
   Otherwise → ``/2fa/verificar``.
3. Only after a valid TOTP (or one-time recovery code) we call ``login_user``.

There is no way to reach any other page without completing step 3.
"""
from __future__ import annotations

import time
from datetime import timedelta

from flask import (Blueprint, current_app, flash, redirect, render_template, request, session,
                   url_for)
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db, limiter
from ..models import TaxProfile, User, UserSettings, utcnow
from ..security import (audit, burn_password_time, encrypt_secret, decrypt_secret, generate_recovery_codes,
                        hash_password, new_totp_secret, password_problems, purge_audit_log, qr_svg, totp_uri,
                        use_recovery_code, verify_password, verify_totp)

bp = Blueprint("auth", __name__)

PRE2FA_KEY = "_pre2fa"
PRE2FA_TTL = 300  # seconds


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _pending_user() -> User | None:
    data = session.get(PRE2FA_KEY)
    if not data or time.time() - data.get("ts", 0) > PRE2FA_TTL:
        session.pop(PRE2FA_KEY, None)
        return None
    user = db.session.get(User, data["uid"])
    return user if user and user.is_active and not user.is_locked() else None


def _register_failure(user: User | None) -> None:
    if not user:
        return
    user.failed_logins = (user.failed_logins or 0) + 1
    if user.failed_logins >= current_app.config["LOGIN_MAX_FAILED"]:
        user.locked_until = utcnow() + timedelta(minutes=current_app.config["LOGIN_LOCKOUT_MINUTES"])
        user.failed_logins = 0
        audit("account_locked", "Bloqueo temporal tras intentos fallidos", user.id)
    db.session.commit()


def _complete_login(user: User):
    session.clear()  # prevent session fixation
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = utcnow()
    login_user(user, remember=False, fresh=True)
    session.permanent = True
    audit("login", "Inicio de sesión con 2FA", user.id)
    purge_audit_log()  # plazo de conservación del registro de actividad (como mucho una vez al día)
    db.session.commit()
    nxt = request.args.get("next")
    if nxt and nxt.startswith("/") and not nxt.startswith("//"):
        return redirect(nxt)
    return redirect(url_for("main.index"))


def ensure_user_rows(user: User) -> None:
    """Every user gets a fiscal profile, settings and a default invoice series."""
    from ..models import InvoiceSeries

    if not TaxProfile.query.filter_by(user_id=user.id).first():
        db.session.add(TaxProfile(user_id=user.id))
    if not UserSettings.query.filter_by(user_id=user.id).first():
        db.session.add(UserSettings(user_id=user.id))
    if not InvoiceSeries.query.filter_by(user_id=user.id).first():
        db.session.add(InvoiceSeries(user_id=user.id, code="A", description="Facturas ordinarias", is_default=True))
        db.session.add(InvoiceSeries(user_id=user.id, code="R", description="Facturas rectificativas",
                                     is_rectificative=True))


# ---------------------------------------------------------------------------
# First-run setup (only while there are no users)
# ---------------------------------------------------------------------------
@bp.route("/setup", methods=["GET", "POST"])
@limiter.limit("10/hour", methods=["POST"])
def setup():
    if User.query.count() > 0:
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        pwd = request.form.get("password", "")
        errors = password_problems(pwd)
        if not name or "@" not in email:
            errors.append("Indica un nombre y un e-mail válidos.")
        if pwd != request.form.get("password2", ""):
            errors.append("Las contraseñas no coinciden.")
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("auth/setup.html", name=name, email=email)
        user = User(name=name, email=email, password_hash=hash_password(pwd), role="admin")
        db.session.add(user)
        db.session.flush()
        ensure_user_rows(user)
        audit("setup_admin", "Creado el primer administrador", user.id)
        db.session.commit()
        flash("Administrador creado. Ahora inicia sesión y configura tu doble factor.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/setup.html")


# ---------------------------------------------------------------------------
# Login / logout
# ---------------------------------------------------------------------------
@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10/minute;60/hour", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))
    if User.query.count() == 0:
        return redirect(url_for("auth.setup"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        pwd = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()

        if user and user.is_locked():
            flash("Cuenta bloqueada temporalmente por demasiados intentos. Prueba en unos minutos.", "danger")
            return render_template("auth/login.html", email=email), 429

        if not user:
            burn_password_time(pwd)
        if not user or not user.is_active or not verify_password(user, pwd):
            _register_failure(user)
            audit("login_failed", f"email={email}", user.id if user else None)
            db.session.commit()
            flash("E-mail o contraseña incorrectos.", "danger")
            return render_template("auth/login.html", email=email), 401

        db.session.commit()  # persists a possible password re-hash
        session.clear()
        session[PRE2FA_KEY] = {"uid": user.id, "ts": time.time()}
        if not user.totp_confirmed:
            return redirect(url_for("auth.setup_2fa", next=request.args.get("next")))
        return redirect(url_for("auth.verify_2fa", next=request.args.get("next")))

    return render_template("auth/login.html")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    audit("logout", "Cierre de sesión")
    db.session.commit()
    logout_user()
    session.clear()
    flash("Has cerrado sesión.", "info")
    return redirect(url_for("auth.login"))


# ---------------------------------------------------------------------------
# 2FA
# ---------------------------------------------------------------------------
@bp.route("/2fa/configurar", methods=["GET", "POST"])
@limiter.limit("10/minute", methods=["POST"])
def setup_2fa():
    user = _pending_user()
    if not user:
        flash("Tu sesión de acceso ha caducado. Vuelve a introducir tus credenciales.", "warning")
        return redirect(url_for("auth.login"))
    if user.totp_confirmed:
        return redirect(url_for("auth.verify_2fa"))

    secret = decrypt_secret(user.totp_secret_enc)
    if not secret:
        secret = new_totp_secret()
        user.totp_secret_enc = encrypt_secret(secret)
        db.session.commit()

    if request.method == "POST":
        if verify_totp(user, request.form.get("code", ""), secret=secret):
            user.totp_confirmed = True
            codes = generate_recovery_codes(user)
            audit("2fa_enabled", "2FA configurado", user.id)
            db.session.commit()
            session["_show_codes"] = codes
            return redirect(url_for("auth.recovery_codes", next=request.args.get("next")))
        _register_failure(user)
        flash("El código no es correcto. Comprueba que la hora de tu móvil es automática.", "danger")

    uri = totp_uri(user, secret)
    return render_template("auth/setup_2fa.html", qr=qr_svg(uri), secret=secret, user=user)


@bp.route("/2fa/codigos")
def recovery_codes():
    user = _pending_user()
    codes = session.pop("_show_codes", None)
    if not user or not codes:
        return redirect(url_for("auth.login"))
    # Codes are shown once; the user finishes logging in from this page.
    session["_codes_ack"] = True
    return render_template("auth/recovery_codes.html", codes=codes, next=request.args.get("next"))


@bp.route("/2fa/codigos/continuar", methods=["POST"])
def recovery_codes_ack():
    user = _pending_user()
    if not user or not session.pop("_codes_ack", None):
        return redirect(url_for("auth.login"))
    return _complete_login(user)


@bp.route("/2fa/verificar", methods=["GET", "POST"])
@limiter.limit("10/minute", methods=["POST"])
def verify_2fa():
    user = _pending_user()
    if not user:
        flash("Tu sesión de acceso ha caducado. Vuelve a introducir tus credenciales.", "warning")
        return redirect(url_for("auth.login"))
    if not user.totp_confirmed:
        return redirect(url_for("auth.setup_2fa"))

    if request.method == "POST":
        code = request.form.get("code", "")
        recovery = request.form.get("recovery", "")
        if code and verify_totp(user, code):
            return _complete_login(user)
        if recovery and use_recovery_code(user, recovery):
            flash("Has usado un código de recuperación. Te recomendamos generar códigos nuevos en Ajustes → Seguridad.",
                  "warning")
            audit("recovery_code_used", "", user.id)
            return _complete_login(user)
        _register_failure(user)
        audit("2fa_failed", "", user.id)
        db.session.commit()
        flash("Código incorrecto.", "danger")
    return render_template("auth/verify_2fa.html")


# ---------------------------------------------------------------------------
# Password change (forced for new users created by an admin)
# ---------------------------------------------------------------------------
@bp.route("/cambiar-password", methods=["GET", "POST"])
@login_required
@limiter.limit("10/minute", methods=["POST"])
def change_password():
    if request.method == "POST":
        current = request.form.get("current", "")
        new = request.form.get("password", "")
        errors = password_problems(new)
        if not verify_password(current_user, current):
            errors.insert(0, "La contraseña actual no es correcta.")
        if new != request.form.get("password2", ""):
            errors.append("Las contraseñas nuevas no coinciden.")
        if new == current:
            errors.append("La nueva contraseña debe ser distinta de la actual.")
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            current_user.password_hash = hash_password(new)
            current_user.must_change_password = False
            audit("password_changed", "")
            db.session.commit()
            flash("Contraseña actualizada.", "success")
            return redirect(url_for("main.index"))
    return render_template("auth/change_password.html")
