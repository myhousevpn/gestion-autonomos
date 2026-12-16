"""Personal: trabajadores, contratos, nóminas, seguros sociales, registro de jornada y trámites laborales."""
from __future__ import annotations

import csv
import io
import json
from datetime import date

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..accounting import engine
from ..extensions import db
from ..models import Employee, EmploymentContract, Payslip, TaxProfile, TimeEntry, UserSettings
from . import pdfs, service
from .finiquito import CAUSES
from .params import GROUPS, params_for
from .service import CONTRACT_TYPES, TRIAL_LIMITS, LaborError

bp = Blueprint("labor", __name__, url_prefix="/personal")


def _ctx():
    return (TaxProfile.query.filter_by(user_id=current_user.id).first(),
            UserSettings.query.filter_by(user_id=current_user.id).first())


def _emp(eid) -> Employee:
    return Employee.query.filter_by(id=eid, user_id=current_user.id).first_or_404()


def _contract(cid) -> EmploymentContract:
    return EmploymentContract.query.filter_by(id=cid, user_id=current_user.id).first_or_404()


def _slip(sid) -> Payslip:
    return Payslip.query.filter_by(id=sid, user_id=current_user.id).first_or_404()


def _sync(year):
    try:
        engine.sync(current_user.id, year)
    except Exception:  # noqa: BLE001 - un año cerrado no debe impedir guardar la nómina
        db.session.rollback()


def _pdf(data: bytes, name: str) -> Response:
    return Response(data, mimetype="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{name}"'})


def _ym():
    today = date.today()
    try:
        y = int(request.args.get("anio") or today.year)
        m = int(request.args.get("mes") or today.month)
    except ValueError:
        abort(400)
    if not 1 <= m <= 12:
        abort(400)
    return y, m


@bp.route("/")
@login_required
def index():
    emps = Employee.query.filter_by(user_id=current_user.id).order_by(Employee.last_names).all()
    y, m = _ym()
    return render_template("labor/index.html", employees=emps, summary=service.summary(current_user.id),
                           ss=service.ss_month(current_user.id, y, m), year=y, month=m)


@bp.route("/tramites")
@login_required
def tramites():
    return render_template("labor/tramites.html", steps=service.tramites(), types=CONTRACT_TYPES,
                           trial=TRIAL_LIMITS)


# ---------------------------------------------------------------- trabajadores
@bp.route("/trabajador/nuevo", methods=["GET", "POST"])
@bp.route("/trabajador/<int:eid>/editar", methods=["GET", "POST"])
@login_required
def employee_form(eid=None):
    e = _emp(eid) if eid else None
    if request.method == "POST":
        data = request.form.to_dict()
        for b in ("movilidad_geografica", "prestamo_vivienda"):
            data.setdefault(b, "")
        desc = []
        for i in range(6):
            anio = request.form.get(f"desc_anio_{i}", "").strip()
            if anio:
                desc.append({"anio": int(anio), "entero": request.form.get(f"desc_entero_{i}") == "on",
                             "discapacidad": request.form.get(f"desc_disc_{i}", "")})
        asc = []
        for i in range(4):
            anio = request.form.get(f"asc_anio_{i}", "").strip()
            if anio:
                asc.append({"anio": int(anio), "convivencia": int(request.form.get(f"asc_conv_{i}") or 1),
                            "discapacidad": request.form.get(f"asc_disc_{i}", "")})
        data["descendientes"], data["ascendientes"] = desc, asc
        try:
            e = service.save_employee(current_user.id, data, e)
            db.session.commit()
            flash("Trabajador guardado.", "success")
            return redirect(url_for("labor.employee", eid=e.id))
        except (LaborError, ValueError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            e = _emp(eid) if eid else None
    data = service.employee_dict(e) if e else None
    return render_template("labor/employee_form.html", e=e, d=data)


@bp.route("/trabajador/<int:eid>")
@login_required
def employee(eid):
    e = _emp(eid)
    slips = Payslip.query.filter_by(employee_id=e.id).order_by(Payslip.year.desc(), Payslip.month.desc()).all()
    years = sorted({s.year for s in slips if s.status != "borrador"}, reverse=True)
    return render_template("labor/employee.html", e=e, slips=slips, years=years, types=CONTRACT_TYPES)


@bp.route("/trabajador/<int:eid>/eliminar", methods=["POST"])
@login_required
def employee_delete(eid):
    e = _emp(eid)
    if Payslip.query.filter(Payslip.employee_id == e.id, Payslip.status != "borrador").first():
        flash("Tiene nóminas confirmadas: no se puede borrar (hay que conservarlas 4 años). Márcalo como inactivo.",
              "warning")
        return redirect(url_for("labor.employee", eid=e.id))
    db.session.delete(e)
    db.session.commit()
    flash("Trabajador eliminado.", "success")
    return redirect(url_for("labor.index"))


# ---------------------------------------------------------------- contratos
@bp.route("/trabajador/<int:eid>/contrato/nuevo", methods=["GET", "POST"])
@bp.route("/contrato/<int:cid>/editar", methods=["GET", "POST"])
@login_required
def contract_form(eid=None, cid=None):
    c = _contract(cid) if cid else None
    e = c.employee if c else _emp(eid)
    if request.method == "POST":
        data = request.form.to_dict()
        data.setdefault("pagas_prorrateadas", "")
        try:
            c, avisos = service.save_contract(current_user.id, e, data, c)
            db.session.commit()
            flash("Contrato guardado.", "success")
            for a in avisos:
                flash(a, "warning")
            return redirect(url_for("labor.employee", eid=e.id))
        except (LaborError, ValueError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            c = _contract(cid) if cid else None
    p = params_for(date.today().year)
    return render_template("labor/contract_form.html", c=c, e=e, types=CONTRACT_TYPES, groups=GROUPS, p=p,
                           trial=TRIAL_LIMITS, form=request.form if request.method == "POST" else {})


@bp.route("/contrato/<int:cid>/pdf")
@login_required
def contract_pdf(cid):
    c = _contract(cid)
    profile, settings = _ctx()
    return _pdf(pdfs.contract_pdf(c, profile, settings), f"contrato-{c.employee.nif}-{c.start_date}.pdf")


@bp.route("/contrato/<int:cid>/extinguir", methods=["GET", "POST"])
@login_required
def contract_end(cid):
    c = _contract(cid)
    preview = None
    if request.method == "POST":
        f = request.form
        try:
            if f.get("accion") == "confirmar":
                res = service.extinguish(current_user.id, c, f.get("fecha"), f.get("causa"),
                                         f.get("vacaciones_disfrutadas") or 0, f.get("preaviso_no_dado_dias") or None)
                db.session.commit()
                flash("Contrato extinguido. Revisa y confirma la nómina del mes y la de liquidación.", "success")
                for a in res["finiquito"]["avisos"]:
                    flash(a, "warning")
                return redirect(url_for("labor.employee", eid=c.employee_id))
            from . import finiquito as fin
            preview = fin.compute(c, service._date(f.get("fecha")), f.get("causa"),
                                  f.get("vacaciones_disfrutadas") or 0, f.get("preaviso_no_dado_dias") or None)
        except (LaborError, ValueError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
    return render_template("labor/contract_end.html", c=c, causes=CAUSES, preview=preview, form=request.form)


@bp.route("/contrato/<int:cid>/finiquito.pdf")
@login_required
def finiquito_pdf(cid):
    c = _contract(cid)
    if not c.finiquito:
        abort(404)
    profile, settings = _ctx()
    return _pdf(pdfs.finiquito_pdf(c, profile, settings), f"finiquito-{c.employee.nif}.pdf")


# ---------------------------------------------------------------- nóminas
@bp.route("/nominas")
@login_required
def payslips():
    y, m = _ym()
    rows = Payslip.query.filter_by(user_id=current_user.id, year=y, month=m).all()
    rows.sort(key=lambda s: (s.employee.last_names, s.kind))
    return render_template("labor/payslips.html", rows=rows, year=y, month=m,
                           has_contracts=EmploymentContract.query.filter_by(user_id=current_user.id).first() is not None,
                           foral=service.is_foral(current_user.id), provisional=params_for(y).provisional)


@bp.route("/nominas/generar", methods=["POST"])
@login_required
def payslips_generate():
    y, m = int(request.form["anio"]), int(request.form["mes"])
    try:
        rows = service.generate_month(current_user.id, y, m)
        db.session.commit()
        flash((f"{len(rows)} nóminas calculadas" if len(rows) != 1 else "1 nómina calculada") +
              ". Revísalas y confírmalas." if rows else "No hay contratos vigentes ese mes: no se ha calculado ninguna "
              "nómina.", "success" if rows else "warning")
    except LaborError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("labor.payslips", anio=y, mes=m))


@bp.route("/nomina/<int:sid>", methods=["GET", "POST"])
@login_required
def payslip(sid):
    s = _slip(sid)
    if request.method == "POST":
        f = request.form
        action = f.get("accion")
        try:
            if action == "recalcular":
                if s.status != "borrador":
                    raise LaborError("Solo se recalculan las nóminas en borrador.")
                v = {k: f.get(k) for k in ("horas_extra", "horas_extra_fm", "incentivos", "anticipo", "dias", "it_inicio",
                                           "it_fin", "it_tipo", "it_complemento_pct") if f.get(k)}
                if not v.get("it_inicio"):
                    v.pop("it_tipo", None)
                otros = []
                if f.get("otro_concepto") and f.get("otro_importe"):
                    otros.append({"concepto": f["otro_concepto"], "importe": f["otro_importe"],
                                  "cotiza": True, "tributa": True})
                if otros:
                    v["otros_devengos"] = otros
                if f.get("ded_concepto") and f.get("ded_importe"):
                    v["otras_deducciones"] = [{"concepto": f["ded_concepto"], "importe": f["ded_importe"]}]
                fin = json.loads(s.contract.finiquito) if s.kind == "finiquito" and s.contract.finiquito else None
                service.generate_one(current_user.id, s.contract, s.year, s.month, v, kind=s.kind, finiquito=fin)
                flash("Nómina recalculada.", "success")
            elif action in ("confirmada", "pagada", "borrador"):
                service.set_status(s, action, f.get("fecha_pago"))
                flash({"confirmada": "Nómina confirmada: ya cuenta para el 111, el 190 y la contabilidad.",
                       "pagada": "Nómina marcada como pagada.", "borrador": "Nómina devuelta a borrador."}[action],
                      "success")
            elif action == "eliminar":
                y, m = s.year, s.month
                service.delete_payslip(s)
                db.session.commit()
                flash("Nómina eliminada.", "success")
                return redirect(url_for("labor.payslips", anio=y, mes=m))
            db.session.commit()
            _sync(s.year)
            db.session.commit()
        except (LaborError, ValueError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        return redirect(url_for("labor.payslip", sid=sid))
    return render_template("labor/payslip.html", s=s, det=json.loads(s.result), v=json.loads(s.variables or "{}"))


@bp.route("/nomina/<int:sid>/pdf")
@login_required
def payslip_pdf(sid):
    s = _slip(sid)
    profile, settings = _ctx()
    return _pdf(pdfs.payslip_pdf(s, profile, settings), f"nomina-{s.year}-{s.month:02d}-{s.employee.nif}.pdf")


# ---------------------------------------------------------------- seguros sociales
@bp.route("/seguros-sociales", methods=["GET", "POST"])
@login_required
def social_security():
    y, m = _ym()
    if request.method == "POST":
        try:
            service.mark_ss_paid(current_user.id, y, m, request.form.get("fecha"), request.form.get("importe"),
                                 request.form.get("referencia"))
            db.session.commit()
            _sync(y)
            db.session.commit()
            flash("Pago de los seguros sociales registrado.", "success")
        except LaborError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        return redirect(url_for("labor.social_security", anio=y, mes=m))
    return render_template("labor/ss.html", ss=service.ss_month(current_user.id, y, m), year=y, month=m)


# ---------------------------------------------------------------- jornada
@bp.route("/jornada", methods=["GET", "POST"])
@login_required
def timesheet():
    y, m = _ym()
    eid = request.args.get("trabajador", type=int)
    if request.method == "POST":
        f = request.form
        try:
            if f.get("accion") == "anular":
                t = TimeEntry.query.filter_by(id=int(f["id"]), user_id=current_user.id).first_or_404()
                service.void_time_entry(t, f.get("motivo"))
            else:
                service.add_time_entry(current_user.id, _emp(int(f["trabajador"])), f.get("dia"), f.get("entrada"),
                                       f.get("salida"), f.get("pausa") or 0, f.get("notas"))
            db.session.commit()
            flash("Registro de jornada guardado.", "success")
        except (LaborError, ValueError, KeyError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
        return redirect(url_for("labor.timesheet", anio=y, mes=m, trabajador=eid))
    data = service.time_summary(current_user.id, y, m, eid)
    if request.args.get("formato") == "csv":
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["Trabajador", "Día", "Entrada", "Salida", "Pausa (min)", "Horas", "Notas", "Registrado",
                    "Anulado", "Motivo de la anulación"])
        for r in data["registros"]:
            w.writerow([r["trabajador"], r["dia"], r["entrada"], r["salida"] or "", r["pausa_min"],
                        str(r["horas"]).replace(".", ","), r["notas"] or "", r["registrado"] or "",
                        r["anulado"] or "", r["motivo_anulacion"] or ""])
        return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="registro-jornada-{y}-{m:02d}.csv"'})
    emps = Employee.query.filter_by(user_id=current_user.id, active=True).order_by(Employee.last_names).all()
    return render_template("labor/timesheet.html", data=data, year=y, month=m, employees=emps, eid=eid,
                           today=date.today())


@bp.route("/trabajador/<int:eid>/certificado/<int:year>.pdf")
@login_required
def certificate_pdf(eid, year):
    e = _emp(eid)
    try:
        cert = service.certificate(current_user.id, e, year)
    except LaborError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("labor.employee", eid=eid))
    profile, settings = _ctx()
    return _pdf(pdfs.certificate_pdf(cert, profile, settings), f"certificado-retenciones-{year}-{e.nif}.pdf")
