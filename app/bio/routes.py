"""Mi perfil: bio fiscal del usuario y obligaciones que se derivan de ella."""
from __future__ import annotations

from datetime import date, datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from ..extensions import db
from ..fiscal import obligations as ob
from ..fiscal.calendar import applicable_models
from ..fiscal.ccaa import CCAA
from ..models import SocialSecurityProfile, TaxProfile, User
from ..security import audit
from ..fiscal import sociedades as soc
from ..fiscal import tramites
from ..tenancy import current_holder
from ..utils import parse_amount, parse_date

bp = Blueprint("bio", __name__, url_prefix="/mi-perfil")

BOOL_FIELDS = ("retenciones_70", "tiene_empleados", "paga_profesionales", "alquila_local", "operaciones_ue",
               "operaciones_fuera_ue", "operaciones_347", "actividad_exenta", "trabaja_por_cuenta_ajena",
               "nuevo_autonomo", "renta_anterior_a_devolver", "oss_registrado",
               # empresa
               "paga_administrador", "reparte_dividendos", "operaciones_vinculadas", "cuota_200_positiva",
               "entidad_patrimonial", "ejercicio_no_natural")
MONEY_FIELDS = ("cifra_negocios_anterior", "activo_total", "plantilla_media", "ventas_ue_particulares_anterior")


_parse_amount = parse_amount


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
        from ..ticketbai.service import keep_territory, territory_snapshot

        before = territory_snapshot(p)
        p.comunidad_autonoma = data["comunidad_autonoma"]
        blocked = keep_territory(p, before)
        if blocked:
            errors.append(blocked)
    for f in MONEY_FIELDS:
        if f in data:
            raw = data.get(f)
            value = _parse_amount(raw) if raw not in (None, "") else None
            if raw not in (None, "") and value is None:
                errors.append(f"No entiendo el importe «{raw}»: escríbelo como 180000 o 180.000.")
            elif value is not None and value < 0:
                errors.append("Las cifras de negocios, activo y plantilla no pueden ser negativas.")
            else:
                setattr(p, f, value)
    if "igic_regimen" in data:
        if data["igic_regimen"] not in {"general", "repep"}:
            errors.append("Régimen del IGIC no válido.")
        elif data["igic_regimen"] == "repep" and (data.get("situacion") or p.situacion) in {"empresa", "atribucion"}:
            errors.append("El régimen del pequeño empresario del IGIC es solo para personas físicas.")
        else:
            p.igic_regimen = data["igic_regimen"]
    if "oss_desde" in data:
        p.oss_desde = parse_date(data.get("oss_desde")) if data.get("oss_desde") else None
    if "forma_juridica" in data:
        forma = data["forma_juridica"] or None
        if forma and forma not in soc.FORMAS:
            errors.append("Forma jurídica no válida.")
        else:
            p.forma_juridica = forma
    # La forma jurídica tiene que ser de la situación elegida (una CB no tributa como sociedad, ni al revés)
    if p.situacion == "empresa" and p.forma_juridica in soc.FORMAS_ATRIBUCION or \
            p.situacion == "atribucion" and p.forma_juridica in soc.FORMAS_JURIDICAS:
        if data.get("forma_juridica"):
            errors.append("Esa forma jurídica no corresponde a la situación elegida: las comunidades de bienes, "
                          "sociedades civiles sin objeto mercantil y herencias yacentes van en «Comunidad de bienes u "
                          "otra entidad en atribución de rentas»; las sociedades, en «Empresa».")
        else:
            p.forma_juridica = None
    holder = db.session.get(User, p.user_id)
    if holder is not None and holder.is_entity and p.situacion not in {"empresa", "atribucion"}:
        errors.append("Este titular es una entidad: su situación solo puede ser empresa o atribución de rentas. Lo tuyo "
                      "como persona se lleva en tu propio perfil.")
    if data.get("modalidad_202") in soc.MODALIDADES_202:
        p.modalidad_202 = data["modalidad_202"]
    if "fecha_constitucion" in data:
        p.fecha_constitucion = parse_date(data.get("fecha_constitucion")) if data.get("fecha_constitucion") else None
    if "primer_ejercicio_positivo" in data:
        raw = str(data.get("primer_ejercicio_positivo") or "").strip()
        if raw and (not raw.isdigit() or not 1990 <= int(raw) <= 2100):
            errors.append("Primer ejercicio con beneficio: indica un año (p. ej. 2025).")
        else:
            p.primer_ejercicio_positivo = int(raw) if raw else None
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
    p = get_profile(current_holder.id)
    if request.method == "POST":
        before = set(applicable_models(p))
        data = {k: v for k, v in request.form.items() if k != "csrf_token"}
        for f in ("situacion_laboral", "bio", "actividad", "epigrafe_iae", "fecha_alta", "fecha_constitucion",
                  "primer_ejercicio_positivo", "forma_juridica", *MONEY_FIELDS):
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
                           ccaa=CCAA, formas=soc.FORMAS_JURIDICAS, formas_atribucion=soc.FORMAS_ATRIBUCION,
                           es_entidad=current_holder.is_entity, modalidades=soc.MODALIDADES_202,
                           rates=soc.is_rates(p, date.today().year)[1] if p.situacion == "empresa" else None,
                           links=tramites.links())
