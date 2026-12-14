"""Mi perfil: bio fiscal del usuario y obligaciones que se derivan de ella."""
from __future__ import annotations

from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..fiscal import obligations as ob
from ..fiscal.calendar import applicable_models
from ..fiscal.ccaa import CCAA
from ..models import SocialSecurityProfile, TaxProfile
from ..security import audit
from ..utils import parse_date

bp = Blueprint("bio", __name__, url_prefix="/mi-perfil")

BOOL_FIELDS = ("retenciones_70", "tiene_empleados", "paga_profesionales", "alquila_local", "operaciones_ue",
               "operaciones_fuera_ue", "operaciones_347", "actividad_exenta", "trabaja_por_cuenta_ajena",
               "nuevo_autonomo")


def get_profile(user_id: int) -> TaxProfile:
    p = TaxProfile.query.filter_by(user_id=user_id).first()
    if not p:
        p = TaxProfile(user_id=user_id)
        db.session.add(p)
        db.session.flush()
    return p


def apply_bio(p: TaxProfile, data: dict, *, bools_present: bool = True) -> list[str]:
    """Aplica los datos de la bio (formulario o MCP) y deriva las obligaciones. Devuelve errores."""
    errors: list[str] = []
    if "situacion" in data:
        if data["situacion"] not in ob.SITUACIONES:
            errors.append("Situación no válida.")
        else:
            p.situacion = data["situacion"]
    if "situacion_laboral" in data:
        p.situacion_laboral = data["situacion_laboral"] if data["situacion_laboral"] in ob.SITUACIONES_LABORALES \
            else None
    if "bio" in data:
        p.bio = (data.get("bio") or "").strip()[:4000] or None
    if "actividad" in data:
        p.actividad = (data.get("actividad") or "").strip()[:255] or None
    if "epigrafe_iae" in data:
        p.epigrafe_iae = (data.get("epigrafe_iae") or "").strip()[:20] or None
    if "fecha_alta" in data:
        p.fecha_alta = parse_date(data.get("fecha_alta")) if data.get("fecha_alta") else None
    if data.get("tipo_actividad") in ob.TIPOS_ACTIVIDAD:
        p.tipo_actividad = data["tipo_actividad"]
    if data.get("clientes") in ob.CLIENTES:
        p.clientes = data["clientes"]
    if data.get("regimen_irpf") in {"directa_simplificada", "directa_normal", "modulos"}:
        p.regimen_irpf = data["regimen_irpf"]
    if data.get("comunidad_autonoma") in CCAA:
        p.comunidad_autonoma = data["comunidad_autonoma"]
    for f in BOOL_FIELDS:
        if f in data:
            v = data[f]
            setattr(p, f, v is True or v in ("on", "1", "true", "si", "sí"))
        elif bools_present:
            setattr(p, f, False)
    if p.situacion == "autonomo" and p.tipo_actividad == "comercio_minorista" and p.actividad_exenta:
        errors.append("Un comercio minorista no puede ser actividad exenta de IVA: revisa las respuestas.")
    if errors:
        return errors
    ob.derive(p)
    p.perfil_revisado_at = datetime.now()
    ss = SocialSecurityProfile.query.filter_by(user_id=p.user_id).first()
    if ss:
        if p.situacion == "societario":
            ss.kind = "societario"
        elif ss.kind == "societario":
            ss.kind = "persona_fisica"
        ss.multiple_activity = bool(p.trabaja_por_cuenta_ajena)
    return errors


@bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    p = get_profile(current_user.id)
    if request.method == "POST":
        before = set(applicable_models(p))
        data = {k: v for k, v in request.form.items() if k != "csrf_token"}
        for f in ("situacion_laboral", "bio", "actividad", "epigrafe_iae", "fecha_alta"):
            data.setdefault(f, "")
        errors = apply_bio(p, data)
        if errors:
            for e in errors:
                flash(e, "danger")
            db.session.rollback()
            return redirect(url_for("bio.index"))
        db.session.commit()
        after = set(applicable_models(p))
        added, removed = sorted(after - before), sorted(before - after)
        msg = "Perfil guardado."
        if added:
            msg += " Ahora debes presentar: " + ", ".join(added) + "."
        if removed:
            msg += " Ya no aparecen: " + ", ".join(removed) + "."
        audit("bio_save", msg)
        flash(msg, "success")
        return redirect(url_for("bio.index") + "#obligaciones")
    db.session.commit()
    return render_template("bio/index.html", p=p, s=ob.obligations(p), situaciones=ob.SITUACIONES,
                           laborales=ob.SITUACIONES_LABORALES, tipos=ob.TIPOS_ACTIVIDAD, clientes=ob.CLIENTES,
                           ccaa=CCAA)
