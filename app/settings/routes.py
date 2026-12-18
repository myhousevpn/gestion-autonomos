"""Ajustes: perfil fiscal, apariencia (logo/colores), series, seguridad, Verifactu y tokens MCP."""
from __future__ import annotations

import re
from pathlib import Path

from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request, send_file, session,
                   url_for)
from flask_login import current_user, login_required

from ..documents.storage import detect_type, user_dir
from ..extensions import db, limiter
from ..fiscal.ccaa import CCAA
from ..models import ApiToken, Invoice, InvoiceSeries, TaxProfile, UserSettings, utcnow
from ..security import (audit, generate_recovery_codes, pop_secret, stash_secret, step_up_failed, verify_password,
                        verify_totp)
from ..utils import parse_date, parse_decimal
from ..verifactu import sender
from ..verifactu.service import production_blockers

bp = Blueprint("settings", __name__, url_prefix="/ajustes")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
NUMBER_FORMAT = re.compile(r"(?:[A-Za-z0-9/_.\- ]|\{(?:serie|year|yy)\}|\{num(?::0[1-9]d)?\})+")
# Claves de actividad del modelo 303 (4T) / 390
ACTIVITY_KEYS = {
    "A01": "A01 — Arrendadores de bienes inmuebles", "A02": "A02 — Ganadería independiente",
    "A03": "A03 — Resto de actividades empresariales", "A04": "A04 — Actividades profesionales artísticas o deportivas",
    "A05": "A05 — Resto de actividades profesionales", "B01": "B01 — Actividad agrícola",
    "B02": "B02 — Actividad ganadera dependiente", "B03": "B03 — Actividad forestal",
    "B04": "B04 — Producción de mejillón en batea", "B05": "B05 — Actividad pesquera",
    "C": "C — Actividades no iniciadas",
}
# Validez de los tokens del asistente de IA: días → texto. 0 = sin caducidad (no recomendado).
TOKEN_LIFETIMES = {30: "30 días", 90: "90 días", 365: "1 año", 0: "Sin caducidad"}
TOKEN_DEFAULT_DAYS = 90
STEP_UP_LIMIT = "5/minute;20/hour"  # operaciones que piden de nuevo el código 2FA o la contraseña
TABS = ["perfil", "apariencia", "series", "verifactu", "seguridad", "mcp"]


def _clean_logo(data: bytes) -> bytes | None:
    """Valida el logotipo y lo guarda recodificado en PNG de como mucho 1.200 px.

    Una imagen diminuta en bytes puede declarar dimensiones enormes y agotar la memoria cada vez que se genera
    una factura: se comprueba el tamaño antes de decodificarla y se descarta todo lo que no sea imagen."""
    import io

    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.width > 4000 or probe.height > 4000 or probe.width * probe.height > 12_000_000:
                return None
        with Image.open(io.BytesIO(data)) as img:
            img = img.convert("RGBA")
            img.thumbnail((1200, 1200))
            out = io.BytesIO()
            img.save(out, format="PNG", optimize=True)
            return out.getvalue()
    except Exception:  # noqa: BLE001 - cualquier fichero que Pillow no entienda no es un logotipo válido
        return None


def logo_file(user_id: int) -> Path | None:
    s = UserSettings.query.filter_by(user_id=user_id).first()
    if not s or not s.logo_filename:
        return None
    p = user_dir(user_id) / "branding" / s.logo_filename
    return p if p.exists() else None


@bp.route("/")
@login_required
def index():
    tab = request.args.get("tab", "perfil")
    if tab not in TABS:
        tab = "perfil"
    profile = TaxProfile.query.filter_by(user_id=current_user.id).first()
    settings = UserSettings.query.filter_by(user_id=current_user.id).first()
    series = InvoiceSeries.query.filter_by(user_id=current_user.id).order_by(InvoiceSeries.code).all()
    tokens = ApiToken.query.filter_by(user_id=current_user.id).order_by(ApiToken.created_at.desc()).all()
    new_token = pop_secret("_new_token")
    new_codes = pop_secret("_new_codes")
    base = current_app.config["PUBLIC_BASE_URL"] or request.host_url.rstrip("/")
    return render_template("settings/index.html", tab=tab, profile=profile, settings=settings, series=series,
                           tokens=tokens, new_token=new_token, new_codes=new_codes, ccaa=CCAA,
                           activity_keys=ACTIVITY_KEYS,
                           mcp_url=base + url_for("mcp.endpoint"), cert_ok=sender.certificate_configured(),
                           verifactu_blockers=production_blockers(current_user.id),
                           token_lifetimes=TOKEN_LIFETIMES, token_default_days=TOKEN_DEFAULT_DAYS)


def apply_tax_profile(p: TaxProfile, f, partial: bool = False) -> list[str]:
    """Aplica los datos fiscales (formulario de Ajustes o MCP). Devuelve avisos.

    Con ``partial`` solo se tocan los campos presentes en ``f`` (uso desde el MCP)."""
    from ..ticketbai.service import keep_territory, territory_snapshot

    warnings: list[str] = []
    territory_before = territory_snapshot(p)
    has = (lambda k: k in f) if partial else (lambda k: True)
    for field in ("nif", "nombre_fiscal", "nombre_comercial", "apellidos", "nombre_pila", "direccion", "codigo_postal",
                  "municipio", "provincia", "telefono", "email_facturacion", "iban", "epigrafe_iae", "actividad"):
        if has(field):
            setattr(p, field, (f.get(field) or "").strip() or None)
    if p.nif:
        p.nif = p.nif.upper().replace(" ", "").replace("-", "")
    if p.iban:
        p.iban = p.iban.upper().replace(" ", "")
    if has("comunidad_autonoma"):
        p.comunidad_autonoma = f.get("comunidad_autonoma") if f.get("comunidad_autonoma") in CCAA else "MD"
    if has("fecha_alta"):
        p.fecha_alta = parse_date(f.get("fecha_alta"))
    if f.get("clave_actividad") in ACTIVITY_KEYS:
        p.clave_actividad = f["clave_actividad"]
    if f.get("regimen_irpf") in {"directa_simplificada", "directa_normal", "modulos"}:
        p.regimen_irpf = f["regimen_irpf"]
    if f.get("regimen_iva") in {"general", "simplificado", "recargo_equivalencia", "exento"}:
        p.regimen_iva = f["regimen_iva"]
    if has("irpf_default_rate"):
        p.irpf_default_rate = parse_decimal(f.get("irpf_default_rate"), p.irpf_default_rate)
    if has("nuevo_autonomo"):
        p.nuevo_autonomo = f.get("nuevo_autonomo") == "on"
    if has("rendimiento_neto_anterior"):
        p.rendimiento_neto_anterior = parse_decimal(f.get("rendimiento_neto_anterior"), None)
    for flag in ("obligado_130", "obligado_111", "obligado_115", "obligado_349", "obligado_347"):
        if has(flag):
            setattr(p, flag, f.get(flag) == "on")
    if p.nif:
        from ..contacts.routes import validate_spanish_nif

        if not validate_spanish_nif(p.nif):
            warnings.append("Atención: el NIF no supera la validación de la letra de control. Revísalo.")
    blocked = keep_territory(p, territory_before)
    if blocked:
        warnings.append(blocked + " Se han mantenido la comunidad autónoma y el código postal anteriores.")
    return warnings


@bp.route("/perfil", methods=["POST"])
@login_required
def save_profile():
    p = TaxProfile.query.filter_by(user_id=current_user.id).first()
    for w in apply_tax_profile(p, request.form):
        flash(w, "warning")
    db.session.commit()
    flash("Perfil fiscal guardado.", "success")
    return redirect(url_for("settings.index", tab="perfil"))


def apply_appearance(user_id: int, s: UserSettings, form, logo: bytes | None = None, partial: bool = False) -> list[str]:
    """Colores, pie de factura, recordatorios y logo. Devuelve errores (lo válido se aplica igualmente)."""
    errors: list[str] = []
    has = (lambda k: k in form) if partial else (lambda k: True)
    for field in ("primary_color", "secondary_color", "accent_color"):
        value = form.get(field, "")
        if HEX.match(value or ""):
            setattr(s, field, value.lower())
        elif value and partial:
            errors.append(f"{field}: usa un color hexadecimal como #1e3a8a.")
    if has("invoice_footer"):
        s.invoice_footer = (form.get("invoice_footer") or "").strip() or None
    if has("email_reminders"):
        s.email_reminders = form.get("email_reminders") == "on"
    if has("reminder_days_before"):
        try:
            s.reminder_days_before = max(1, min(30, int(form.get("reminder_days_before") or 7)))
        except ValueError:
            pass
    if logo:
        detected = detect_type(logo[:16])
        if not detected or not detected[0].startswith("image/"):
            errors.append("El logo debe ser una imagen PNG, JPG o WEBP.")
        elif len(logo) > current_app.config["LOGO_MAX_BYTES"]:
            errors.append("El logo no puede superar 2 MB.")
        else:
            clean = _clean_logo(logo)
            if clean is None:
                errors.append("No se ha podido leer la imagen del logo o es demasiado grande (máximo 4.000 px de "
                              "lado). Súbela en PNG o JPG.")
            else:
                folder = user_dir(user_id) / "branding"
                folder.mkdir(exist_ok=True)
                for old in folder.glob("logo.*"):
                    old.unlink()
                (folder / "logo.png").write_bytes(clean)
                s.logo_filename = "logo.png"
    if form.get("remove_logo"):
        s.logo_filename = None
    return errors


@bp.route("/apariencia", methods=["POST"])
@login_required
def save_appearance():
    s = UserSettings.query.filter_by(user_id=current_user.id).first()
    logo = request.files.get("logo")
    data = logo.read() if logo and logo.filename else None
    for err in apply_appearance(current_user.id, s, request.form, data):
        flash(err, "danger")
    db.session.commit()
    flash("Apariencia actualizada.", "success")
    return redirect(url_for("settings.index", tab="apariencia"))


@bp.route("/logo")
@login_required
def logo():
    p = logo_file(current_user.id)
    if not p:
        abort(404)
    return send_file(p, max_age=300)


def apply_series(user_id: int, s: InvoiceSeries, form) -> tuple[list[str], list[str]]:
    """Valida y aplica una serie de facturación. Devuelve (errores, avisos)."""
    code = re.sub(r"[^A-Za-z0-9\-]", "", form.get("code", "") or "")[:10].upper()
    if not code:
        return ["El código de la serie es obligatorio."], []
    clash = InvoiceSeries.query.filter_by(user_id=user_id, code=code).first()
    if clash and clash.id != s.id:
        return ["Ya existe una serie con ese código."], []
    has_invoices = bool(s.id) and Invoice.query.filter(Invoice.series_id == s.id,
                                                       Invoice.status != "borrador").first() is not None
    fmt = (form.get("number_format") or s.number_format or "{serie}{year}-{num:04d}").strip()
    reset_yearly = form.get("reset_yearly") == "on"
    is_rectificative = form.get("is_rectificative") == "on"
    # Solo texto llano y los marcadores {serie}, {year}, {yy} y {num} (con ceros a la izquierda): nada de
    # atributos ni anchos arbitrarios, que permitirían números repetidos o cadenas gigantescas.
    if has_invoices:
        pass  # el formato de una serie con facturas ya no cambia (ver más abajo): no se vuelve a validar
    elif (len(fmt) > 40 or not NUMBER_FORMAT.fullmatch(fmt) or len(re.findall(r"\{num", fmt)) != 1):
        return ["Formato de numeración no válido. Usa letras, números, guiones o barras y los marcadores {serie}, "
                "{year}, {yy} y {num:04d}; {num} es obligatorio y solo puede aparecer una vez."], []
    if not has_invoices and reset_yearly and "{year}" not in fmt and "{yy}" not in fmt:
        return ["Si la numeración se reinicia cada año, el formato debe incluir {year} o {yy}: de lo contrario "
                "se repetirían los números de un año a otro."], []
    warnings = []
    if has_invoices and (code != s.code or fmt != s.number_format or reset_yearly != s.reset_yearly
                         or is_rectificative != s.is_rectificative):
        warnings.append("La serie ya tiene facturas emitidas: no se puede cambiar su código, su formato, el reinicio "
                        "anual ni su tipo. Crea una serie nueva.")
    else:
        s.code, s.number_format = code, fmt
        s.reset_yearly, s.is_rectificative = reset_yearly, is_rectificative
    s.description = (form.get("description") or "").strip()[:150]
    s.is_simplified = form.get("is_simplified") == "on"
    s.active = form.get("active") == "on"
    if form.get("is_default") == "on":
        InvoiceSeries.query.filter_by(user_id=user_id).update({"is_default": False})
        s.is_default = True
    return [], warnings


@bp.route("/series", methods=["POST"])
@login_required
def save_series():
    sid = request.form.get("id", type=int)
    s = InvoiceSeries.query.filter_by(id=sid, user_id=current_user.id).first_or_404() if sid else \
        InvoiceSeries(user_id=current_user.id)
    errors, warnings = apply_series(current_user.id, s, request.form)
    if errors:
        for e in errors:
            flash(e, "danger")
        db.session.rollback()
        return redirect(url_for("settings.index", tab="series"))
    for w in warnings:
        flash(w, "warning")
    db.session.add(s)
    db.session.commit()
    flash("Serie guardada.", "success")
    return redirect(url_for("settings.index", tab="series"))


# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------
@bp.route("/seguridad/codigos", methods=["POST"])
@login_required
@limiter.limit(STEP_UP_LIMIT, methods=["POST"])
def regenerate_codes():
    if not verify_totp(current_user, request.form.get("code", "")):
        flash("Código 2FA incorrecto.", "danger")
        return step_up_failed() or redirect(url_for("settings.index", tab="seguridad"))
    stash_secret("_new_codes", generate_recovery_codes(current_user))
    audit("recovery_codes_regenerated", "")
    db.session.commit()
    return redirect(url_for("settings.index", tab="seguridad"))


@bp.route("/seguridad/reconfigurar-2fa", methods=["POST"])
@login_required
@limiter.limit(STEP_UP_LIMIT, methods=["POST"])
def reset_own_2fa():
    if not verify_password(current_user, request.form.get("password", "")) or \
            not verify_totp(current_user, request.form.get("code", "")):
        flash("Contraseña o código 2FA incorrectos.", "danger")
        return step_up_failed() or redirect(url_for("settings.index", tab="seguridad"))
    current_user.totp_secret_enc = None
    current_user.totp_confirmed = False
    current_user.totp_last_counter = None
    audit("2fa_reset_self", "")
    current_user.revoke_sessions()
    db.session.commit()
    from flask_login import logout_user

    logout_user()
    session.clear()
    flash("Vuelve a iniciar sesión para configurar tu nuevo dispositivo de 2FA.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/seguridad/exportar-datos", methods=["POST"])
@login_required
@limiter.limit(STEP_UP_LIMIT, methods=["POST"])
def export_data():
    """Portabilidad (art. 20 RGPD): ZIP con todos tus datos y documentos. Requiere código 2FA."""
    import io
    import json
    import zipfile
    from datetime import datetime as _dt

    from flask import Response

    from ..documents.storage import document_path
    from ..fiscal.libros import build_workbook
    from ..models import Document, Invoice

    if not verify_totp(current_user, request.form.get("code", "")):
        flash("Código 2FA incorrecto.", "danger")
        return step_up_failed() or redirect(url_for("settings.index", tab="seguridad"))
    db.session.commit()  # persist TOTP counter (anti-replay)

    from ..account_data import export_rows

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        data = {
            "exportado": _dt.now().isoformat(timespec="seconds"),
            "usuario": {"email": current_user.email, "nombre": current_user.name, "rol": current_user.role,
                        "alta": current_user.created_at.isoformat(),
                        "ultimo_acceso": current_user.last_login_at.isoformat() if current_user.last_login_at else None,
                        "condiciones_aceptadas": {
                            "version": current_user.terms_version,
                            "fecha": current_user.terms_accepted_at.isoformat() if current_user.terms_accepted_at
                            else None}},
            "tablas": export_rows(current_user.id),
        }
        z.writestr("datos.json", json.dumps(data, ensure_ascii=False, indent=1, default=str))
        for doc in Document.query.filter_by(user_id=current_user.id).all():
            path = document_path(doc)
            if path.exists():
                z.write(path, f"documentos/{doc.id}_{doc.original_name}")
        logo = logo_file(current_user.id)
        if logo:
            z.write(logo, f"logotipo/{logo.name}")
        years = sorted({inv.year for inv in Invoice.query.filter_by(user_id=current_user.id) if inv.year})
        for y in years:
            libros = build_workbook(current_user.id, y)
            z.writestr(f"libros_registro/{libros.filename}", libros.content)
        z.writestr("LEEME.txt", "Exportación de tus datos (art. 20 RGPD).\n"
                   "datos.json: todos tus registros en JSON, tabla a tabla (facturas, gastos, contabilidad, "
                   "inmuebles, Seguridad Social, trabajadores, nóminas, jornada, TicketBAI, Verifactu…).\n"
                   "También incluye los datos de tu cuenta, la fecha en que aceptaste las condiciones, tus tokens "
                   "de acceso (sin el secreto) y el registro de actividad de tu cuenta.\n"
                   "documentos/: facturas y justificantes originales.\n"
                   "logotipo/: el logotipo que subiste para tus facturas, si lo hay.\n"
                   "libros_registro/: libros de facturas expedidas y recibidas por ejercicio (formato AEAT).\n")
    audit("data_export", "Exportación completa de datos")
    db.session.commit()
    return Response(buf.getvalue(), mimetype="application/zip",
                    headers={"Content-Disposition": f"attachment; filename=mis-datos-{_dt.now():%Y%m%d}.zip"})


@bp.route("/seguridad/solicitar-baja", methods=["POST"])
@login_required
@limiter.limit(STEP_UP_LIMIT, methods=["POST"])
def request_deletion():
    """Derecho de supresión (art. 17 RGPD): el usuario pide la baja; el titular la tramita en un mes.

    No borra nada: deja constancia de la fecha, avisa al administrador en «Usuarios» y, si hay documentación
    sujeta a conservación legal, explica que la cuenta se desactivará y se suprimirá al vencer los plazos.
    """
    from ..account_data import retention_blockers

    if request.form.get("cancel"):
        current_user.deletion_requested_at = None
        audit("account_deletion_cancelled", "")
        db.session.commit()
        flash("Has retirado la solicitud de baja.", "info")
        return redirect(url_for("settings.index", tab="seguridad"))
    if not verify_totp(current_user, request.form.get("code", "")):
        flash("Código 2FA incorrecto.", "danger")
        return step_up_failed() or redirect(url_for("settings.index", tab="seguridad"))
    current_user.deletion_requested_at = utcnow()
    audit("account_deletion_requested", "Solicitud de baja de la cuenta")
    db.session.commit()
    blockers = retention_blockers(current_user.id)
    flash("Solicitud de baja registrada: el titular del servicio la atenderá en el plazo de un mes. Exporta antes "
          "tus datos. " + ("Como tu cuenta tiene " + "; ".join(blockers) + ", se desactivará y esos datos quedarán "
                           "bloqueados hasta que venzan los plazos legales; después se suprimirán."
                           if blockers else "Tu cuenta no tiene documentación sujeta a conservación legal: se "
                                            "suprimirá por completo."), "success")
    return redirect(url_for("settings.index", tab="seguridad"))


# ---------------------------------------------------------------------------
# MCP tokens
# ---------------------------------------------------------------------------
@bp.route("/mcp/tokens", methods=["POST"])
@login_required
def create_token():
    name = (request.form.get("name") or "").strip()[:100] or "Token MCP"
    if ApiToken.query.filter_by(user_id=current_user.id, revoked_at=None).count() >= 10:
        flash("Máximo 10 tokens activos. Revoca alguno antes de crear otro.", "warning")
        return redirect(url_for("settings.index", tab="mcp"))
    days = request.form.get("days", TOKEN_DEFAULT_DAYS, type=int)
    days = days if days in TOKEN_LIFETIMES else TOKEN_DEFAULT_DAYS
    token, raw = ApiToken.generate(current_user.id, name, can_write=request.form.get("can_write") == "on",
                                   days=days or None)
    db.session.add(token)
    audit("mcp_token_created", f"{name} ({TOKEN_LIFETIMES[days].lower()}, "
                               f"{'lectura y escritura' if token.can_write else 'solo lectura'})")
    db.session.commit()
    stash_secret("_new_token", raw)
    return redirect(url_for("settings.index", tab="mcp"))


@bp.route("/mcp/tokens/<int:token_id>/revocar", methods=["POST"])
@login_required
def revoke_token(token_id):
    t = ApiToken.query.filter_by(id=token_id, user_id=current_user.id).first_or_404()
    t.revoked_at = utcnow()
    audit("mcp_token_revoked", t.name)
    db.session.commit()
    flash("Token revocado.", "success")
    return redirect(url_for("settings.index", tab="mcp"))
