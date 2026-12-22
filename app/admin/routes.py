"""User administration (role ``admin`` only).

Admins can create any number of users. New users receive a temporary password,
must change it on first login and must configure 2FA before accessing anything.
"""
from __future__ import annotations

import secrets
import time
from functools import wraps

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from ..auth.routes import ensure_user_rows
from ..extensions import db, limiter
from ..models import AuditLog, RecoveryCode, User
from ..security import (SECURITY_ACTIONS, admin_required, audit, hash_password, pop_secret, stash_secret,
                        step_up_failed, verify_totp)
from ..tenancy import holder_name

bp = Blueprint("admin", __name__, url_prefix="/admin")

# Gestionar cuentas (crear, restablecer accesos, eliminar) permite tomar el control de las de los demás: además de
# la sesión, se pide el código 2FA del administrador, válido unos minutos. Así, una sesión de administrador robada
# o un equipo desatendido no bastan.
ADMIN_CONFIRM_KEY = "_admin_ok"
ADMIN_CONFIRM_SECONDS = 10 * 60


def admin_confirmed() -> bool:
    return time.time() - float(session.get(ADMIN_CONFIRM_KEY) or 0) < ADMIN_CONFIRM_SECONDS


def confirmation_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not admin_confirmed():
            flash("Por seguridad, confirma tu código 2FA antes de gestionar cuentas.", "warning")
            return redirect(url_for("admin.users"))
        return view(*args, **kwargs)

    return wrapped


@bp.route("/confirmar", methods=["POST"])
@login_required
@admin_required
@limiter.limit("5/minute;20/hour", methods=["POST"])
def confirm():
    if not verify_totp(current_user, request.form.get("code", "")):
        flash("Código 2FA incorrecto.", "danger")
        return step_up_failed() or redirect(url_for("admin.users"))
    session[ADMIN_CONFIRM_KEY] = time.time()
    audit("admin_confirmed", "Código 2FA confirmado para gestionar cuentas")
    db.session.commit()
    flash("Confirmado: puedes gestionar cuentas durante 10 minutos.", "success")
    return redirect(url_for("admin.users"))


def _temp_password() -> str:
    # Satisfies the password policy: letters both cases + digits, 16 chars.
    while True:
        pwd = secrets.token_urlsafe(12)
        if any(c.islower() for c in pwd) and any(c.isupper() for c in pwd) and any(c.isdigit() for c in pwd):
            return pwd


@bp.route("/usuarios")
@login_required
@admin_required
def users():
    users = User.query.filter(User.owner_id.is_(None)).order_by(User.created_at).all()
    # Cada sociedad o comunidad es otro obligado tributario: el certificado se autoriza una a una
    entities = {}
    for e in User.query.filter(User.owner_id.isnot(None)).order_by(User.name, User.id):
        if e.is_active or e.can_use_certificate:
            entities.setdefault(e.owner_id, []).append(e)
    return render_template("admin/users.html", users=users, entities=entities, holder_name=holder_name,
                           temp_password=pop_secret("_temp_password"), confirmed=admin_confirmed())


@bp.route("/usuarios/nuevo", methods=["POST"])
@login_required
@admin_required
@confirmation_required
def create_user():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    role = request.form.get("role", "user")
    if role not in {"admin", "user"} or not name or "@" not in email:
        flash("Datos no válidos.", "danger")
        return redirect(url_for("admin.users"))
    if User.query.filter_by(email=email).first():
        flash("Ya existe un usuario con ese e-mail.", "danger")
        return redirect(url_for("admin.users"))
    temp = _temp_password()
    user = User(name=name, email=email, role=role, password_hash=hash_password(temp), must_change_password=True)
    db.session.add(user)
    db.session.flush()
    ensure_user_rows(user)
    audit("user_created", f"{email} ({role})")
    db.session.commit()
    stash_secret("_temp_password", {"email": email, "password": temp, "new": True})
    return redirect(url_for("admin.users"))


def _get_other_user(user_id: int) -> User:
    user = db.session.get(User, user_id) or abort(404)
    if user.is_entity:  # las sociedades se llevan desde la cuenta de su dueño, no desde la administración
        abort(404)
    if user.id == current_user.id:
        abort(403)
    return user


@bp.route("/usuarios/<int:user_id>/rol", methods=["POST"])
@login_required
@admin_required
@confirmation_required
def change_role(user_id):
    user = _get_other_user(user_id)
    role = request.form.get("role")
    if role in {"admin", "user"}:
        user.role = role
        audit("user_role", f"{user.email} -> {role}")
        db.session.commit()
        flash("Rol actualizado.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/usuarios/<int:user_id>/activo", methods=["POST"])
@login_required
@admin_required
@confirmation_required
def toggle_active(user_id):
    user = _get_other_user(user_id)
    user.is_active_flag = not user.is_active_flag
    user.revoke_sessions()
    audit("user_active", f"{user.email} -> {user.is_active_flag}")
    db.session.commit()
    flash("Usuario " + ("activado." if user.is_active_flag else "desactivado."), "success")
    return redirect(url_for("admin.users"))


@bp.route("/usuarios/<int:user_id>/reset-2fa", methods=["POST"])
@login_required
@admin_required
@confirmation_required
def reset_2fa(user_id):
    user = _get_other_user(user_id)
    user.totp_secret_enc = None
    user.totp_confirmed = False
    user.totp_last_counter = None
    RecoveryCode.query.filter_by(user_id=user.id).delete()
    user.revoke_sessions()
    audit("user_reset_2fa", user.email)
    db.session.commit()
    flash("2FA restablecido: el usuario deberá configurarlo de nuevo en su próximo acceso.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/usuarios/<int:user_id>/reset-password", methods=["POST"])
@login_required
@admin_required
@confirmation_required
def reset_password(user_id):
    user = _get_other_user(user_id)
    temp = _temp_password()
    user.password_hash = hash_password(temp)
    user.must_change_password = True
    user.failed_logins = 0
    user.locked_until = None
    # Se restablece porque la cuenta puede estar comprometida: fuera sesiones abiertas y tokens del asistente de IA
    user.revoke_sessions()
    from ..models import ApiToken, utcnow

    ApiToken.query.filter_by(user_id=user.id, revoked_at=None).update({"revoked_at": utcnow()})
    audit("user_reset_password", user.email)
    db.session.commit()
    stash_secret("_temp_password", {"email": user.email, "password": temp, "new": False})
    return redirect(url_for("admin.users"))


@bp.route("/usuarios/<int:user_id>/certificado", methods=["POST"])
@login_required
@admin_required
@confirmation_required
def toggle_certificate(user_id):
    """Autoriza (o deja de autorizar) a un titular (la persona o una de sus sociedades) a remitir a la administración
    tributaria con el certificado de la instalación. El administrador debe tener el apoderamiento de ese titular o actuar
    como colaborador social."""
    user = db.session.get(User, user_id) or abort(404)  # también vale para uno mismo
    user.can_use_certificate = not user.can_use_certificate
    who = user.email
    if user.is_entity:
        nif = f", NIF {user.profile.nif}" if user.profile and user.profile.nif else ""
        who = f"{holder_name(user)}{nif} (cuenta {db.session.get(User, user.owner_id).email})"
    audit("user_certificate", f"{who} -> {'autorizado' if user.can_use_certificate else 'sin autorización'}")
    db.session.commit()
    flash(f"{who}: " + ("autorización concedida para remitir con el certificado de la instalación."
                    if user.can_use_certificate else "ya no puede remitir con el certificado."), "success")
    return redirect(url_for("admin.users"))


@bp.route("/usuarios/<int:user_id>/eliminar", methods=["POST"])
@login_required
@admin_required
@confirmation_required
def delete_user(user_id):
    """Supresión (art. 17 RGPD) limitada por la obligación legal de conservar la documentación fiscal."""
    from ..account_data import delete_all, retention_blockers
    from ..tenancy import account_user_ids, remove_upload_folder, upload_folder

    user = _get_other_user(user_id)
    ids = account_user_ids(user.id)  # la persona y todas sus sociedades y comunidades, archivadas incluidas
    blockers = list(dict.fromkeys(b for uid in ids for b in retention_blockers(uid)))
    if blockers:
        flash("No se puede eliminar todavía: tiene " + "; ".join(blockers) + ". La ley obliga a conservarlos. "
              "Desactiva la cuenta (sus datos quedan bloqueados, sin más uso que su conservación) y elimínala cuando "
              "venzan esos plazos; antes, ofrécele «Exportar mis datos».", "warning")
        return redirect(url_for("admin.users"))
    email = user.email
    folders = [upload_folder(uid) for uid in ids]
    for uid in reversed(ids):
        delete_all(uid)
        db.session.expire_all()
        db.session.delete(db.session.get(User, uid))
        db.session.flush()
    audit("user_deleted", email)
    db.session.commit()
    for folder in folders:
        remove_upload_folder(folder)
    flash(f"Usuario {email} eliminado junto con sus datos.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/auditoria")
@login_required
@admin_required
def audit_log():
    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(300).all()
    users = {u.id: u for u in User.query.all()}
    return render_template("admin/audit.html", logs=logs, users=users, security_actions=SECURITY_ACTIONS)
