"""Inicio: resumen del trimestre, próximos plazos y accesos rápidos."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, redirect, render_template, url_for
from flask_login import current_user, login_required

from ..fiscal.calculators import calc_130, calc_303
from ..fiscal.calendar import upcoming
from ..fiscal.routes import deadline_status, filings_map
from ..models import Invoice, TaxProfile, UserSettings
from ..stats import totals_between
from ..utils import quarter_of, quarter_range

bp = Blueprint("main", __name__)


@bp.route("/")
def root():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))
    return redirect(url_for("auth.login"))


@bp.route("/privacidad")
def privacy():
    from flask import current_app

    return render_template("main/privacy.html", controller=current_app.config.get("PRIVACY_CONTROLLER"),
                           contact=current_app.config.get("PRIVACY_CONTACT"))


@bp.route("/inicio")
@login_required
def index():
    today = date.today()
    q = quarter_of(today)
    start, end = quarter_range(today.year, q)
    profile = TaxProfile.query.filter_by(user_id=current_user.id).first()
    settings = UserSettings.query.filter_by(user_id=current_user.id).first()
    quarter = totals_between(current_user.id, start, end)
    year = totals_between(current_user.id, date(today.year, 1, 1), date(today.year, 12, 31))

    iva = calc_303(current_user.id, today.year, f"{q}T", {"compensar_anteriores": "0"})
    irpf = None
    if profile and profile.regimen_irpf != "modulos" and profile.obligado_130:
        irpf = calc_130(current_user.id, today.year, f"{q}T", {})

    filings = filings_map(current_user.id)
    next_deadlines = [{"d": d, "status": deadline_status(d, filings, today)} for d in upcoming(profile, today, 75)][:6]
    pending_collect = (Invoice.query.filter_by(user_id=current_user.id, direction="emitida", status="emitida")
                       .order_by(Invoice.issue_date.asc())
                       .limit(5).all())
    recent = (Invoice.query.filter_by(user_id=current_user.id).order_by(Invoice.created_at.desc()).limit(6).all())
    return render_template("main/index.html", quarter=quarter, year=year, q=q, iva=iva, irpf=irpf,
                           deadlines=next_deadlines, pending_collect=pending_collect, recent=recent,
                           profile=profile, settings=settings, today=today)
