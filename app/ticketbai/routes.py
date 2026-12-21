"""Hacienda Foral: territorio, TicketBAI (País Vasco), registro encadenado (Navarra), modelos y plazos forales."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from flask_login import login_required

from ..extensions import db
from ..fiscal import foral
from ..models import TaxProfile, TicketBaiRecord, UserSettings
from ..tenancy import current_holder
from . import sender, service

bp = Blueprint("ticketbai", __name__, url_prefix="/foral")
TERRITORIOS = {"comun": "Territorio común (AEAT)", **foral.NAMES}


@bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    profile = TaxProfile.query.filter_by(user_id=current_holder.id).first()
    settings = UserSettings.query.filter_by(user_id=current_holder.id).first()
    if request.method == "POST":
        f = request.form
        t = f.get("territorio", "comun")
        blocker = service.territory_change_blocker(current_holder.id, t) if t in TERRITORIOS else None
        if t not in TERRITORIOS:
            flash("Territorio no válido.", "danger")
        elif blocker:
            flash(blocker, "danger")
        else:
            profile.territorio = t
            if t in ("araba", "bizkaia", "gipuzkoa"):
                profile.comunidad_autonoma = "PV"
            elif t == "navarra":
                profile.comunidad_autonoma = "NC"
            if f.get("rendimiento_penultimo"):
                profile.rendimiento_penultimo = f["rendimiento_penultimo"].replace(",", ".")
            settings.ticketbai_license = (f.get("licencia") or "").strip() or None
            settings.ticketbai_developer_nif = (f.get("nif_desarrollador") or "").strip().upper() or None
            warn = None
            if f.get("entorno") == "produccion" and settings.ticketbai_environment != "produccion":
                warn = service.production_blocker(current_holder.id, settings.ticketbai_license)
            if f.get("entorno") in ("pruebas", "produccion") and not warn:
                settings.ticketbai_environment = f["entorno"]
            db.session.commit()
            flash("Datos forales guardados.", "success")
            if warn:
                flash(warn + " El entorno sigue en pruebas.", "warning")
        return redirect(url_for("ticketbai.index"))
    st = service.status(current_holder.id)
    t = st["territorio"]
    ov = foral.overview(t, profile) if t != "comun" else None
    pf = foral.pago_fraccionado_pv(profile.rendimiento_penultimo) if t in ("araba", "bizkaia", "gipuzkoa") \
        and profile.rendimiento_penultimo else None
    recs = (TicketBaiRecord.query.filter_by(user_id=current_holder.id)
            .order_by(TicketBaiRecord.chain_seq.desc()).limit(100).all())
    return render_template("ticketbai/index.html", st=st, ov=ov, pf=pf, recs=recs, profile=profile,
                           settings=settings, territorios=TERRITORIOS)


@bp.route("/registro/<int:rid>.xml")
@login_required
def record_xml(rid):
    r = TicketBaiRecord.query.filter_by(id=rid, user_id=current_holder.id).first_or_404()
    name = f"ticketbai-{r.record_type}-{(r.serie or '')}{r.numero}.xml".replace("/", "-")
    return Response(r.xml, mimetype="application/xml", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@bp.route("/enviar", methods=["POST"])
@login_required
def send():
    res = sender.send_pending(current_holder.id)
    db.session.commit()
    if res.get("error"):
        flash(res["error"], "danger")
    else:
        flash(f"Enviados: {res['enviados']} · rechazados: {res.get('rechazados', 0)}.", "info")
    return redirect(url_for("ticketbai.index"))


@bp.route("/plazos")
@login_required
def plazos():
    profile = TaxProfile.query.filter_by(user_id=current_holder.id).first()
    t = service.territory_of(profile)
    if t == "comun":
        return redirect(url_for("fiscal.calendar_view"))
    year = request.args.get("anio", type=int) or date.today().year
    return render_template("ticketbai/plazos.html", t=t, name=foral.NAMES[t], year=year,
                           rows=foral.deadlines(t, year, profile))
