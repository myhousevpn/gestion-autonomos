"""Verifactu screens: chain status, record detail, XML download, sending."""
from __future__ import annotations

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from ..extensions import db, limiter
from ..models import TaxProfile, UserSettings, VerifactuRecord
from ..security import audit, qr_svg
from . import certificado, sender, service
from .service import (
    VerifactuError,
    activate,
    go_live,
    production_blockers,
    verify_chain,
)

bp = Blueprint("verifactu", __name__, url_prefix="/verifactu")


@bp.route("/")
@login_required
def index():
    settings = UserSettings.query.filter_by(user_id=current_user.id).first()
    records = (VerifactuRecord.query.filter_by(user_id=current_user.id)
               .order_by(VerifactuRecord.chain_seq.desc()).limit(200).all())
    report = verify_chain(current_user.id)
    return render_template("verifactu/index.html", settings=settings, records=records, report=report,
                           cert_ok=sender.certificate_configured())


@bp.route("/activar", methods=["POST"])
@login_required
def enable():
    if request.form.get("confirm") != "ACTIVAR":
        flash("Escribe ACTIVAR para confirmar la activación de Verifactu.", "warning")
        return redirect(url_for("settings.index", tab="verifactu"))
    try:
        activate(current_user.id, request.form.get("environment", "pruebas"))
    except VerifactuError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("settings.index", tab="verifactu"))
    audit("verifactu_enabled", request.form.get("environment", "pruebas"))
    db.session.commit()
    flash("Modo Verifactu activado. A partir de ahora cada factura emitida genera un registro encadenado con QR.",
          "success")
    return redirect(url_for("verifactu.index"))


@bp.route("/produccion", methods=["POST"])
@login_required
def production():
    """De pruebas a producción: desde aquí las facturas llevan la leyenda VERI*FACTU y se remiten a la AEAT."""
    if request.form.get("confirm") != "PRODUCCION":
        flash("Escribe PRODUCCION para confirmar el paso al entorno de producción.", "warning")
        return redirect(url_for("settings.index", tab="verifactu"))
    try:
        go_live(current_user.id)
    except VerifactuError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("settings.index", tab="verifactu"))
    audit("verifactu_enabled", "produccion (desde pruebas)")
    db.session.commit()
    flash("Verifactu en producción: las facturas que emitas a partir de ahora son verificables en la sede de la AEAT.",
          "success")
    return redirect(url_for("verifactu.index"))


@bp.route("/declaracion-responsable")
@login_required
def declaration():
    """Declaración responsable del sistema informático de facturación (art. 13 RD 1007/2023, art. 15 Orden HAC/1177/2024)."""
    from flask import current_app

    from ..models import TaxProfile
    from .service import producer

    profile = TaxProfile.query.filter_by(user_id=current_user.id).first()
    name, nif = producer(profile)
    cfg = current_app.config
    configured = bool(cfg.get("VERIFACTU_PRODUCER_NIF") or cfg.get("OPERATOR_NIF"))
    address = (cfg.get("VERIFACTU_PRODUCER_ADDRESS") or (cfg.get("OPERATOR_ADDRESS") if configured else "") or
               ", ".join(filter(None, [profile.direccion, profile.codigo_postal, profile.municipio])))
    return render_template("verifactu/declaration.html", producer_name=name, producer_nif=nif,
                           producer_address=address, own_development=not configured, cfg=cfg)


@bp.route("/registro/<int:record_id>")
@login_required
def record(record_id):
    rec = VerifactuRecord.query.filter_by(id=record_id, user_id=current_user.id).first_or_404()
    return render_template("verifactu/record.html", rec=rec, qr=qr_svg(rec.qr_url) if rec.qr_url else None,
                           puede_subsanar=service.subsanable(rec))


@bp.route("/registro/<int:record_id>.xml")
@login_required
def record_xml(record_id):
    rec = VerifactuRecord.query.filter_by(id=record_id, user_id=current_user.id).first_or_404()
    # El registro se guarda tal como va dentro del envío; suelto, declara también el espacio de nombres «sum».
    payload = (rec.xml_payload or "").replace("<sum:RegistroFactura>",
                                              f'<sum:RegistroFactura xmlns:sum="{service.NS_SUM}">', 1)
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + payload
    return Response(xml, mimetype="application/xml",
                    headers={"Content-Disposition": f"attachment; filename=verifactu-{rec.chain_seq}.xml"})


@bp.route("/enviar", methods=["POST"])
@login_required
def send():
    result = sender.send_pending(current_user.id, manual=True)
    if result.get("error"):
        flash(result["error"], "warning")
    elif result.get("esperando"):
        flash(result.get("mensaje") or f"Se enviarán dentro de {result['esperando']} s.", "info")
    elif not result.get("sent"):
        flash("No hay registros pendientes de enviar.", "info")
    else:
        flash(_resumen_envio(result), "success" if not result.get("rechazado") else "warning")
    return redirect(url_for("verifactu.index"))


def _resumen_envio(result: dict) -> str:
    partes = [f"{result.get('aceptado', 0)} aceptados"]
    if result.get("aceptado_errores"):
        partes.append(f"{result['aceptado_errores']} aceptados con errores")
    if result.get("rechazado"):
        partes.append(f"{result['rechazado']} rechazados (mira el motivo y subsánalos)")
    if result.get("pendiente"):
        partes.append(f"{result['pendiente']} sin respuesta de la AEAT (se volverán a enviar)")
    return f"Enviados {result['sent']} registros a la AEAT: " + ", ".join(partes) + "."


@bp.route("/registro/<int:record_id>/subsanar", methods=["POST"])
@login_required
def correct(record_id):
    """Genera el registro de subsanación de uno rechazado o aceptado con errores (se remite en el siguiente envío)."""
    rec = VerifactuRecord.query.filter_by(id=record_id, user_id=current_user.id).first_or_404()
    try:
        new = service.subsanar(rec)
    except service.VerifactuError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("verifactu.index"))
    audit("verifactu_subsanacion", f"registro {rec.chain_seq} → {new.chain_seq}")
    db.session.commit()
    flash(f"Generado el registro de subsanación n.º {new.chain_seq}: se remitirá a la AEAT en el siguiente envío.",
          "success")
    return redirect(url_for("verifactu.index"))


# ---------------------------------------------------------------------------------------------------------------
# Certificado electrónico (instalación local: lo sube el propio usuario; la contraseña solo se escribe aquí)
# ---------------------------------------------------------------------------------------------------------------
def _estado_certificado() -> dict:
    profile = TaxProfile.query.filter_by(user_id=current_user.id).first()
    return certificado.estado(profile.nif if profile else None)


@bp.route("/certificado")
@login_required
def certificate():
    if not certificado.subida_permitida() and not current_user.is_admin:
        abort(404)
    settings = UserSettings.query.filter_by(user_id=current_user.id).first()
    return render_template("verifactu/certificado.html", estado=_estado_certificado(), settings=settings,
                           blockers=production_blockers())


@bp.route("/certificado", methods=["POST"])
@login_required
@limiter.limit("5/minute;20/hour", methods=["POST"])
def certificate_upload():
    if not certificado.subida_permitida():
        abort(404)
    fichero = request.files.get("fichero")
    datos = fichero.read() if fichero else b""
    try:
        info = certificado.guardar(datos, request.form.get("contrasena", ""))
    except certificado.CertificadoError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("verifactu.certificate"))
    nif = info["nif_entidad"] or info["nif_titular"]
    audit("verifactu_certificate", f"Certificado configurado: {info['titular']} ({nif}), válido hasta "
                                   f"{info['valido_hasta']}")
    db.session.commit()
    estado = _estado_certificado()
    flash(f"Certificado guardado: {info['titular']}, válido hasta el {info['valido_hasta']}. La contraseña no se ha "
          "guardado.", "success")
    for aviso in estado.get("avisos", []):
        flash(aviso, "warning")
    return redirect(url_for("verifactu.certificate"))


@bp.route("/certificado/quitar", methods=["POST"])
@login_required
def certificate_remove():
    if not certificado.subida_permitida():
        abort(404)
    if request.form.get("confirm") != "QUITAR":
        flash("Escribe QUITAR para confirmar.", "warning")
        return redirect(url_for("verifactu.certificate"))
    if certificado.quitar():
        audit("verifactu_certificate", "Certificado quitado")
        db.session.commit()
        flash("Certificado quitado de este ordenador. Sin certificado los registros no se remiten a la AEAT.", "info")
    return redirect(url_for("verifactu.certificate"))
