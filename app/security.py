"""Security helpers: password hashing, TOTP, encryption at rest, decorators.

* Passwords: Argon2id (argon2-cffi defaults, OWASP-compliant parameters).
* TOTP secrets: encrypted with Fernet using a key derived from SECRET_KEY.
* TOTP codes: replay-protected (a time-step can only be used once).
* Recovery codes: one-time, Argon2-hashed.
"""
from __future__ import annotations

import base64
import hashlib
import io
import secrets
from datetime import datetime
from functools import wraps

import pyotp
import qrcode
import qrcode.image.svg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from flask import abort, current_app, request
from flask_login import current_user

from .extensions import db, remote_ip
from .models import AuditLog, RecoveryCode, User

_ph = PasswordHasher()

# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------
PASSWORD_MIN_LENGTH = 12


def hash_password(raw: str) -> str:
    return _ph.hash(raw)


def verify_password(user: User, raw: str) -> bool:
    try:
        ok = _ph.verify(user.password_hash, raw)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    if ok and _ph.check_needs_rehash(user.password_hash):
        user.password_hash = _ph.hash(raw)
    return ok


# A dummy hash used to keep timing constant when the e-mail does not exist.
_DUMMY_HASH = _ph.hash("dummy-password-for-timing")


def burn_password_time(raw: str) -> None:
    try:
        _ph.verify(_DUMMY_HASH, raw)
    except Exception:  # noqa: BLE001 - intentional
        pass


def password_problems(raw: str) -> list[str]:
    """Devuelve una lista de problemas de la contraseña (vacía si es válida)."""
    problems = []
    if len(raw) < PASSWORD_MIN_LENGTH:
        problems.append(f"Debe tener al menos {PASSWORD_MIN_LENGTH} caracteres.")
    if raw.lower() == raw or raw.upper() == raw:
        problems.append("Combina mayúsculas y minúsculas.")
    if not any(c.isdigit() for c in raw):
        problems.append("Incluye al menos un número.")
    return problems


# ---------------------------------------------------------------------------
# Encryption at rest (TOTP secret)
# ---------------------------------------------------------------------------
def _fernet() -> Fernet:
    key = hashlib.sha256(("totp-enc:" + current_app.config["SECRET_KEY"]).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(raw: str) -> str:
    return _fernet().encrypt(raw.encode()).decode()


def decrypt_secret(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        current_app.logger.error("No se pudo descifrar el secreto TOTP (¿ha cambiado SECRET_KEY?)")
        return None


def stash_secret(key: str, value) -> None:
    """Guarda en la sesión, cifrado, algo que solo se muestra una vez (códigos de recuperación, token, contraseña
    temporal). La cookie de sesión va firmada pero no cifrada: en claro se leería con un simple base64."""
    import json

    from flask import session

    session[key] = encrypt_secret(json.dumps(value))


def pop_secret(key: str):
    import json

    from flask import session

    raw = session.pop(key, None)
    plain = decrypt_secret(raw) if raw else None
    return json.loads(plain) if plain else None


# ---------------------------------------------------------------------------
# Intentos fallidos
# ---------------------------------------------------------------------------
def register_failure(user: User | None) -> bool:
    """Cuenta un intento fallido (contraseña, código 2FA o de recuperación). Devuelve True si bloquea la cuenta."""
    from datetime import timedelta

    from .models import utcnow

    if not user:
        return False
    user.failed_logins = (user.failed_logins or 0) + 1
    locked = user.failed_logins >= current_app.config["LOGIN_MAX_FAILED"]
    if locked:
        user.locked_until = utcnow() + timedelta(minutes=current_app.config["LOGIN_LOCKOUT_MINUTES"])
        user.failed_logins = 0
        audit("account_locked", "Bloqueo temporal tras intentos fallidos", user.id)
    db.session.commit()
    return locked


def step_up_failed():
    """Con la sesión iniciada, un código 2FA o una contraseña incorrectos cuentan como intento fallido; al llegar
    al límite se cierra la sesión (si no, quien robe una sesión podría probar códigos sin fin)."""
    from flask import flash, redirect, session, url_for
    from flask_login import logout_user

    user = current_user._get_current_object()
    if not register_failure(user):
        return None
    user.revoke_sessions()
    db.session.commit()
    logout_user()
    session.clear()
    flash("Demasiados intentos fallidos: por seguridad se ha cerrado la sesión. Vuelve a entrar en unos minutos.",
          "danger")
    return redirect(url_for("auth.login"))


# ---------------------------------------------------------------------------
# TOTP
# ---------------------------------------------------------------------------
def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(user: User, secret: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=current_app.config["TOTP_ISSUER"])


def qr_svg(data: str) -> str:
    """Render any string as an inline SVG QR code (no files written)."""
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=8)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode()


def verify_totp(user: User, code: str, secret: str | None = None) -> bool:
    """Verify a 6-digit TOTP code, rejecting reuse of the same time-step."""
    code = (code or "").replace(" ", "").strip()
    if not code.isdigit() or len(code) != 6:
        return False
    secret = secret or decrypt_secret(user.totp_secret_enc)
    if not secret:
        return False
    totp = pyotp.TOTP(secret)
    window = current_app.config.get("TOTP_VALID_WINDOW", 1)
    now_counter = totp.timecode(datetime.now())
    for offset in range(-window, window + 1):
        counter = now_counter + offset
        if secrets.compare_digest(totp.generate_otp(counter), code):
            if user.totp_last_counter is not None and counter <= user.totp_last_counter:
                return False  # replay
            user.totp_last_counter = counter
            return True
    return False


# ---------------------------------------------------------------------------
# Recovery codes
# ---------------------------------------------------------------------------
def generate_recovery_codes(user: User, count: int = 10) -> list[str]:
    RecoveryCode.query.filter_by(user_id=user.id).delete()
    codes = []
    for _ in range(count):
        raw = "-".join(secrets.token_hex(3) for _ in range(2))  # e.g. a1b2c3-d4e5f6
        db.session.add(RecoveryCode(user_id=user.id, code_hash=_ph.hash(raw)))
        codes.append(raw)
    return codes


def use_recovery_code(user: User, raw: str) -> bool:
    from .models import utcnow

    raw = (raw or "").strip().lower()
    for rc in RecoveryCode.query.filter_by(user_id=user.id, used_at=None).all():
        try:
            if _ph.verify(rc.code_hash, raw):
                rc.used_at = utcnow()
                return True
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            continue
    return False


# ---------------------------------------------------------------------------
# Decorators & audit
# ---------------------------------------------------------------------------
def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def client_ip() -> str:
    """IP del visitante (la misma que usa el límite de intentos): ver extensions.remote_ip."""
    return remote_ip()


# Eventos de seguridad y de administración: el administrador ve su detalle. De los eventos de negocio de otros
# usuarios (facturas, asientos, inquilinos, documentos…) solo ve el tipo y la fecha: su detalle es del usuario.
SECURITY_ACTIONS = {
    "login", "login_failed", "logout", "account_locked", "2fa_enabled", "2fa_failed", "2fa_reset_self",
    "recovery_code_used", "recovery_codes_regenerated", "password_changed", "setup_admin", "terms_accepted",
    "user_created", "user_role", "user_active", "user_reset_2fa", "user_reset_password", "user_deleted",
    "mcp_token_created", "mcp_token_revoked", "data_export", "verifactu_enabled", "admin_confirmed",
    "user_certificate", "account_deletion_requested", "account_deletion_cancelled",
}
# Eventos de la cuenta y no de un titular concreto: no llevan delante el nombre de la entidad
ACCOUNT_ACTIONS = (SECURITY_ACTIONS - {"verifactu_enabled"}) | {"holder_created", "holder_deleted"}


def audit(action: str, detail: str = "", user_id: int | None = None) -> None:
    """Registro de actividad. Se guarda siempre en la cuenta de la persona; si el dato es de una de sus entidades,
    el detalle empieza por su nombre."""
    from .models import User
    from .tenancy import current_holder, holder_name

    if user_id is not None:
        holder = db.session.get(User, user_id)
        uid = holder.account_id if holder is not None else user_id
    elif current_user.is_authenticated:
        holder = current_holder._get_current_object() if action not in ACCOUNT_ACTIONS else current_user
        uid = current_user.id
    else:
        holder, uid = None, None
    if holder is not None and holder.is_entity:
        detail = f"[{holder_name(holder)}] {detail}"
    db.session.add(AuditLog(user_id=uid, action=action, detail=detail[:2000], ip=client_ip()))


_last_purge: dict[str, object] = {"day": None}


def purge_audit_log(force: bool = False) -> tuple[int, int]:
    """Aplica el plazo de conservación del registro de actividad (art. 5.1.e RGPD).

    Borra la IP de los eventos con más de AUDIT_IP_RETENTION_DAYS y elimina los de más de AUDIT_RETENTION_DAYS.
    Se llama en cada inicio de sesión (como mucho una vez al día por proceso) y con ``flask purge-audit``.
    Devuelve (eventos sin IP, eventos borrados). No hace commit.
    """
    from datetime import timedelta

    from .models import utcnow

    today = utcnow().date()
    if not force and _last_purge["day"] == today:
        return 0, 0
    _last_purge["day"] = today
    cfg = current_app.config
    now = utcnow()
    anon = (AuditLog.query.filter(AuditLog.created_at < now - timedelta(days=cfg["AUDIT_IP_RETENTION_DAYS"]),
                                  AuditLog.ip.isnot(None)).update({"ip": None}, synchronize_session=False))
    gone = (AuditLog.query.filter(AuditLog.created_at < now - timedelta(days=cfg["AUDIT_RETENTION_DAYS"]))
            .delete(synchronize_session=False))
    return anon, gone


PUBLIC_CACHEABLE = {"static", "main.favicon"}


def register_security_headers(app) -> None:
    csp = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "font-src 'self' data:; "
        "img-src 'self' data: blob:; "
        "frame-src 'self' blob:; object-src 'self'; manifest-src 'self'; "
        "frame-ancestors 'self'; base-uri 'self'; form-action 'self'"
    )

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("Content-Security-Policy", csp)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if app.config.get("SESSION_COOKIE_SECURE"):
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.endpoint and request.endpoint not in PUBLIC_CACHEABLE:
            # Todo lo que no es estático es privado (documentos, PDF, exportaciones): nunca a cachés compartidas
            # ni al disco del navegador. send_file pone su propia cabecera, por eso se asigna y no setdefault.
            resp.headers["Cache-Control"] = "private, max-age=300" if request.endpoint == "settings.logo" \
                else "no-store"
        return resp
