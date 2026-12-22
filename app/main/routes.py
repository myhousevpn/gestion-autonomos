"""Inicio: resumen del trimestre, próximos plazos y accesos rápidos."""
from __future__ import annotations

from datetime import date
from functools import lru_cache

from flask import Blueprint, redirect, render_template, url_for
from flask_login import current_user, login_required

from ..fiscal.calculators import calc_130
from ..fiscal.calendar import upcoming
from ..fiscal.routes import deadline_status, filings_map
from ..models import Invoice, TaxProfile, UserSettings
from ..stats import totals_between
from ..tenancy import current_holder
from ..utils import quarter_of, quarter_range

bp = Blueprint("main", __name__)


@bp.route("/")
def root():
    """Portada pública: presenta la app y lleva a «Iniciar sesión». Con sesión iniciada, va a Inicio."""
    from ..models import User

    if current_user.is_authenticated:
        return redirect(url_for("main.index"))
    if User.query.count() == 0:  # primera instalación: crear el administrador
        return redirect(url_for("auth.setup"))
    return render_template("main/landing.html")


@bp.route("/favicon.ico")
def favicon():
    """Los navegadores lo piden en la raíz (p. ej. al abrir un PDF): se sirve el del logotipo."""
    from flask import current_app, send_from_directory

    return send_from_directory(current_app.static_folder, "img/favicon.ico", mimetype="image/x-icon", max_age=86400)


def _legal_context() -> dict:
    from flask import current_app

    from ..legal.operator import operator

    cfg = current_app.config
    return {"op": operator(), "audit_days": cfg["AUDIT_RETENTION_DAYS"], "audit_ip_days": cfg["AUDIT_IP_RETENTION_DAYS"],
            "cookie_name": cfg.get("SESSION_COOKIE_NAME", "session"),
            "session_hours": int(cfg["PERMANENT_SESSION_LIFETIME"].total_seconds() // 3600)}


@bp.route("/aviso-legal")
def legal_notice():
    """Datos del prestador del servicio (art. 10 LSSI)."""
    return render_template("legal_pages/notice.html", **_legal_context())


@bp.route("/privacidad")
def privacy():
    """Información del art. 13 RGPD y política de cookies (art. 22.2 LSSI)."""
    return render_template("main/privacy.html", **_legal_context())


@bp.route("/condiciones")
def terms():
    """Condiciones de uso, con el encargo del tratamiento del art. 28 RGPD."""
    return render_template("legal_pages/terms.html", **_legal_context())


@bp.route("/condiciones/aceptar", methods=["GET", "POST"])
@login_required
def accept_terms():
    """Aceptación de las condiciones y la política de privacidad: se pide en el primer acceso y en cada versión nueva."""
    from flask import flash, request

    from ..extensions import db
    from ..legal.operator import LEGAL_VERSION
    from ..models import utcnow
    from ..security import audit

    if current_user.terms_version == LEGAL_VERSION:
        return redirect(url_for("main.index"))
    if request.method == "POST":
        if request.form.get("accept") != "1":
            flash("Para usar la aplicación tienes que aceptar las condiciones de uso y la política de privacidad.", "warning")
        else:
            current_user.terms_version = LEGAL_VERSION
            current_user.terms_accepted_at = utcnow()
            audit("terms_accepted", f"Condiciones de uso y privacidad, versión {LEGAL_VERSION}")
            db.session.commit()
            return redirect(url_for("main.index"))
    return render_template("legal_pages/accept.html", renewal=bool(current_user.terms_version), **_legal_context())


@lru_cache(maxsize=2)
def _manual_html(path: str, mtime: float) -> tuple[str, list]:
    """Manual en HTML; se vuelve a generar solo cuando cambia el fichero (``mtime`` forma parte de la clave)."""
    import re
    from pathlib import Path

    import markdown

    text = re.sub(r"<!--.*?-->", "", Path(path).read_text(encoding="utf-8"))
    md = markdown.Markdown(extensions=["tables", "toc", "sane_lists"], extension_configs={"toc": {"toc_depth": "2"}})
    html = md.convert(text)
    html = html.replace("<table>", '<div class="table-responsive"><table class="table table-sm table-bordered">') \
               .replace("</table>", "</table></div>")
    return html, md.toc_tokens


@bp.route("/manual")
@login_required
def manual():
    """Manual de usuario (docs/MANUAL_USUARIO.md) renderizado dentro de la app."""
    from pathlib import Path

    from flask import current_app

    path = Path(current_app.root_path).parent / "docs" / "MANUAL_USUARIO.md"
    html, toc = _manual_html(str(path), path.stat().st_mtime)
    return render_template("main/manual.html", html=html, toc=toc[0]["children"] if toc and toc[0].get("children") else toc)


@bp.route("/inicio")
@login_required
def index():
    today = date.today()
    q = quarter_of(today)
    start, end = quarter_range(today.year, q)
    profile = TaxProfile.query.filter_by(user_id=current_holder.id).first()
    settings = UserSettings.query.filter_by(user_id=current_holder.id).first()
    quarter = totals_between(current_holder.id, start, end)
    year = totals_between(current_holder.id, date(today.year, 1, 1), date(today.year, 12, 31))

    from ..fiscal import indirectos
    from ..fiscal.calculators import calculate

    # Impuesto indirecto del trimestre según el territorio: 303 (IVA), 420 (IGIC; nada en el REPEP) o IPSI.
    home_tax = indirectos.tax_for_profile(profile)
    ind_code = {"IVA": "303", "IGIC": None if indirectos.is_repep(profile) else "420", "IPSI": "IPSI"}[home_tax]
    iva = calculate(ind_code, current_holder.id, today.year, f"{q}T", {"compensar_anteriores": "0"}) if ind_code \
        else None
    oss = calculate("369", current_holder.id, today.year, f"{q}T") \
        if home_tax == "IVA" and profile and profile.oss_registrado else None
    irpf = None
    sociedades = atribucion = None
    if profile and profile.situacion == "empresa":
        from ..fiscal.calculators import _saved_inputs, calc_200

        sociedades = calc_200(current_holder.id, today.year, "0A",
                              {**_saved_inputs(current_holder.id, "200", today.year, "0A"), "_sin_pf": "1"})
    elif profile and profile.is_atribucion:
        atribucion = calculate("184", current_holder.id, today.year, "0A")
    elif profile and profile.situacion in {"autonomo", "comunero"} and profile.regimen_irpf != "modulos" and profile.obligado_130:
        irpf = calc_130(current_holder.id, today.year, f"{q}T", {})

    filings = filings_map(current_holder.id)
    next_deadlines = [{"d": d, "status": deadline_status(d, filings, today)} for d in upcoming(profile, today, 75)][:6]
    pending_collect = (Invoice.query.filter_by(user_id=current_holder.id, direction="emitida", status="emitida")
                       .order_by(Invoice.issue_date.asc())
                       .limit(5).all())
    recent = (Invoice.query.filter_by(user_id=current_holder.id).order_by(Invoice.created_at.desc()).limit(6).all())
    from ..models import PersonalExpense
    from ..social.services import upcoming as ss_upcoming

    ss_next = (ss_upcoming(current_holder.id, today, 1) or [None])[0]
    pending_expenses = PersonalExpense.query.filter_by(user_id=current_holder.id, fiscal_status="pendiente").count()
    from ..fiscal import foral
    from ..ticketbai.service import territory_of
    from ..todo import tasks

    territory = territory_of(profile)
    foral_deadlines = None
    if territory != "comun":
        foral_deadlines = [d for d in foral.deadlines(territory, today.year - 1, profile) +
                           foral.deadlines(territory, today.year, profile) if d["fin"] >= today][:6]
    return render_template("main/index.html", todo=tasks(current_holder.id, today), territory=territory,
                           foral_deadlines=foral_deadlines, foral_name=foral.NAMES.get(territory),
                           quarter=quarter, year=year, q=q, iva=iva, ind_code=ind_code, home_tax=home_tax, oss=oss,
                           irpf=irpf, sociedades=sociedades, atribucion=atribucion,
                           ss_next=ss_next, pending_expenses=pending_expenses,
                           deadlines=next_deadlines, pending_collect=pending_collect, recent=recent,
                           profile=profile, settings=settings, today=today)
