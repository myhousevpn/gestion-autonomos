"""Verifactu screens: chain status, record detail, XML download, sending."""
from __future__ import annotations

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from flask_login import login_required

from ..extensions import db
from ..models import UserSettings, VerifactuRecord
from ..security import audit, qr_svg
from ..tenancy import current_holder
from . import sender
from .service import VerifactuError, activate, go_live, production_blockers, verify_chain

bp = Blueprint("verifactu", __name__, url_prefix="/verifactu")


@bp.route("/")
@login_required
def index():
    settings = UserSettings.query.filter_by(user_id=current_holder.id).first()
    records = (VerifactuRecord.query.filter_by(user_id=current_holder.id)
               .order_by(VerifactuRecord.chain_seq.desc()).limit(200).all())
    report = verify_chain(current_holder.id)
    return render_template("verifactu/index.html", settings=settings, records=records, report=report,
                           cert_ok=sender.certificate_configured())


@bp.route("/activar", methods=["POST"])
@login_required
def enable():
    if request.form.get("confirm") != "ACTIVAR":
        flash("Escribe ACTIVAR para confirmar la activación de Verifactu.", "warning")
        return redirect(url_for("settings.index", tab="verifactu"))
    try:
        activate(current_holder.id, request.form.get("environment", "pruebas"))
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
        go_live(current_holder.id)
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

    profile = TaxProfile.query.filter_by(user_id=current_holder.id).first()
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
    rec = VerifactuRecord.query.filter_by(id=record_id, user_id=current_holder.id).first_or_404()
    return render_template("verifactu/record.html", rec=rec, qr=qr_svg(rec.qr_url) if rec.qr_url else None)


@bp.route("/registro/<int:record_id>.xml")
@login_required
def record_xml(record_id):
    rec = VerifactuRecord.query.filter_by(id=record_id, user_id=current_holder.id).first_or_404()
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + (rec.xml_payload or "")
    return Response(xml, mimetype="application/xml",
                    headers={"Content-Disposition": f"attachment; filename=verifactu-{rec.chain_seq}.xml"})


@bp.route("/enviar", methods=["POST"])
@login_required
def send():
    result = sender.send_pending(current_holder.id)
    if result.get("error"):
        flash(result["error"], "warning")
    else:
        flash(f"Enviados {result['sent']} registros a la AEAT.", "success")
    return redirect(url_for("verifactu.index"))
