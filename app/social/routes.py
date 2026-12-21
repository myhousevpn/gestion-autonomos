"""Seguridad Social: perfil RETA, cuotas, pagos, regularización y trámites."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from ..documents.storage import UploadError, save_upload
from ..extensions import db
from ..models import SocialSecurityPayment
from ..security import audit
from ..tenancy import current_holder
from ..utils import parse_date, parse_decimal
from . import rules
from .rules import money
from .services import (estimate_regularization, generate_year, get_profile, mark_overdue_paid, mark_paid,
                       planned_base, upcoming)

bp = Blueprint("social", __name__, url_prefix="/seguridad-social")

KINDS = {"persona_fisica": "Autónomo persona física", "societario": "Autónomo societario (administrador o socio)",
         "familiar": "Familiar colaborador"}
PAY_KINDS = {"cuota": "Cuota mensual", "regularizacion": "Regularización (a pagar)",
             "devolucion": "Devolución de la TGSS", "recargo": "Recargo por pago fuera de plazo"}
STATUS = {"prevista": ("warning", "Prevista", "hourglass-split"), "pagada": ("success", "Pagada", "check2-circle"),
          "impagada": ("danger", "Impagada", "exclamation-octagon")}


def _year() -> int:
    y = request.values.get("ejercicio", type=int)
    return y if y and 2000 <= y <= 2100 else date.today().year


def _own(pid: int) -> SocialSecurityPayment:
    return SocialSecurityPayment.query.filter_by(id=pid, user_id=current_holder.id).first_or_404()


@bp.route("/")
@login_required
def index():
    year = _year()
    p = get_profile(current_holder.id)
    db.session.commit()
    pays = (SocialSecurityPayment.query.filter_by(user_id=current_holder.id, year=year)
            .order_by(SocialSecurityPayment.month, SocialSecurityPayment.id).all())
    paid = sum((Decimal(x.amount) for x in pays if x.status == "pagada" and x.kind != "devolucion"), Decimal(0))
    refunds = sum((Decimal(x.amount) for x in pays if x.status == "pagada" and x.kind == "devolucion"), Decimal(0))
    pending = sum((Decimal(x.amount) for x in pays if x.status != "pagada" and x.kind != "devolucion"), Decimal(0))
    overdue = [x for x in pays if x.status == "prevista" and x.due_date < date.today() and x.kind == "cuota"]
    reg = estimate_regularization(current_holder.id, year)
    deadline, effect = rules.next_base_change(date.today())
    yr = rules.year_rules(year)
    base = planned_base(p, year) if p.start_date else None
    return render_template("social/index.html", p=p, pays=pays, year=year, paid=money(paid), refunds=money(refunds),
                           pending=money(pending), overdue=overdue, reg=reg, base_deadline=deadline,
                           base_effect=effect, yr=yr, tramos=rules.tramos(year), next_fees=upcoming(current_holder.id),
                           kinds=KINDS, pay_kinds=PAY_KINDS, status=STATUS, planned=base,
                           fee=rules.monthly_fee(base, year) if base else None, today=date.today())


def apply_ss_profile(p, f) -> list[str]:
    """Datos del RETA (pantalla «Mis datos RETA» o MCP). Devuelve errores."""
    errors = []
    nuss = re.sub(r"\D", "", f.get("affiliation_number") or "")
    if nuss and len(nuss) not in (11, 12):
        errors.append("El número de afiliación tiene 12 dígitos (a veces 11).")
    p.affiliation_number = nuss or None
    p.start_date = parse_date(f.get("start_date"))
    p.end_date = parse_date(f.get("end_date"))
    if p.start_date and p.end_date and p.end_date < p.start_date:
        errors.append("La baja no puede ser anterior al alta.")
    p.kind = f.get("kind") if f.get("kind") in KINDS else "persona_fisica"
    inc = parse_decimal(f.get("expected_monthly_income"), None)
    p.expected_monthly_income = money(inc) if inc is not None and inc >= 0 else None
    base = parse_decimal(f.get("chosen_base"), None)
    year = (p.start_date.year if p.start_date and p.start_date.year > date.today().year else date.today().year)
    yr = rules.year_rules(year)
    if base is not None:
        if base < yr.table[0][1] or base > yr.max_base:
            errors.append(f"La base debe estar entre {yr.table[0][1]} € y {yr.max_base} € en {year}.")
        elif p.expected_monthly_income is not None:
            t = rules.tramo_for(p.expected_monthly_income, year)
            if not (t.min_base <= base <= t.max_base):
                errors.append(f"Con {p.expected_monthly_income} €/mes de rendimientos ({t.name}) la base debe estar "
                              f"entre {t.min_base} € y {t.max_base} €.")
    p.chosen_base = money(base) if base is not None else None
    p.flat_rate_start = parse_date(f.get("flat_rate_start"))
    months = f.get("flat_rate_months", type=int) or 0
    p.flat_rate_months = months if months in (0, 12, 24) else 0
    if p.flat_rate_months and not p.flat_rate_start:
        p.flat_rate_start = p.start_date
    p.multiple_activity = f.get("multiple_activity") == "on"
    p.direct_debit = f.get("direct_debit") == "on"
    p.register_as_expense = f.get("register_as_expense") == "on"
    p.notes = (f.get("notes") or "").strip() or None
    if not p.start_date:
        errors.append("Indica la fecha de alta en el RETA para calcular tus cuotas.")
    return errors


@bp.route("/perfil", methods=["GET", "POST"])
@login_required
def profile():
    p = get_profile(current_holder.id)
    if request.method == "POST":
        errors = apply_ss_profile(p, request.form)
        year = (p.start_date.year if p.start_date and p.start_date.year > date.today().year else date.today().year)
        if errors:
            for e in errors:
                flash(e, "danger")
            with db.session.no_autoflush:
                html = render_template("social/profile.html", p=p, kinds=KINDS, tramos=rules.tramos(year), year=year)
            db.session.rollback()
            return html
        db.session.commit()
        n = generate_year(current_holder.id, date.today().year)
        audit("ss_profile", "perfil RETA actualizado")
        flash("Datos guardados. Cuotas del año actualizadas." + (f" {n} nueva(s)." if n else ""), "success")
        return redirect(url_for("social.index"))
    year = date.today().year
    return render_template("social/profile.html", p=p, kinds=KINDS, tramos=rules.tramos(year), year=year)


@bp.route("/generar", methods=["POST"])
@login_required
def generate():
    year = _year()
    p = get_profile(current_holder.id)
    if not p.start_date:
        flash("Primero indica tu fecha de alta en el RETA.", "warning")
        return redirect(url_for("social.profile"))
    n = generate_year(current_holder.id, year)
    flash(f"Cuotas previstas de {year} actualizadas ({n} nueva(s)). Las pagadas no se tocan.", "success")
    return redirect(url_for("social.index", ejercicio=year))


@bp.route("/pagar-vencidas", methods=["POST"])
@login_required
def pay_overdue():
    n = mark_overdue_paid(current_holder)
    flash(f"{n} cuota(s) vencida(s) marcada(s) como pagadas." if n else "No hay cuotas vencidas pendientes.",
          "success" if n else "info")
    return redirect(url_for("social.index", ejercicio=_year()))


@bp.route("/pagos/nuevo", methods=["GET", "POST"])
@bp.route("/pagos/<int:pid>", methods=["GET", "POST"])
@login_required
def payment(pid=None):
    pay = _own(pid) if pid else SocialSecurityPayment(user_id=current_holder.id, year=_year(), month=date.today().month,
                                                      kind=request.args.get("tipo", "regularizacion"),
                                                      status="prevista", due_date=date.today(), amount=Decimal(0))
    if request.method == "POST":
        f = request.form
        errors = []
        if not pay.id:
            pay.kind = f.get("kind") if f.get("kind") in PAY_KINDS else "regularizacion"
            pay.year = f.get("year", type=int) or date.today().year
            pay.month = min(max(f.get("month", type=int) or 1, 1), 12)
        amount = parse_decimal(f.get("amount"), None)
        if amount is None or amount <= 0:
            errors.append("El importe debe ser mayor que 0.")
        else:
            pay.amount = money(amount)
        base = parse_decimal(f.get("base"), None)
        pay.base = money(base) if base else pay.base
        pay.due_date = parse_date(f.get("due_date"), pay.due_date)
        pay.description = (f.get("description") or "").strip()[:255] or PAY_KINDS[pay.kind]
        doc_id = None
        up = request.files.get("documento")
        if up and up.filename and not errors:
            try:
                doc_id = save_upload(current_holder.id, up, kind="justificante").id
            except UploadError as exc:
                errors.append(f"Justificante: {exc}")
        if errors:
            for e in errors:
                flash(e, "danger")
            db.session.rollback()
            return redirect(request.url)
        action = f.get("action", "save")
        db.session.add(pay)
        if action == "pay" and pay.status != "pagada":
            db.session.flush()
            mark_paid(current_holder, pay, parse_date(f.get("paid_date"), date.today()), None, doc_id)
            flash("Pago registrado." + (" Se ha anotado como gasto de la actividad." if pay.invoice_id else ""),
                  "success")
        else:
            if doc_id:
                pay.document_id = doc_id
            if pay.status == "pagada":
                pay.paid_date = parse_date(f.get("paid_date"), pay.paid_date)
            db.session.commit()
            flash("Guardado.", "success")
        return redirect(url_for("social.index", ejercicio=pay.year))
    return render_template("social/payment.html", pay=pay, pay_kinds=PAY_KINDS, status=STATUS, today=date.today())


@bp.route("/pagos/<int:pid>/eliminar", methods=["POST"])
@login_required
def payment_delete(pid):
    pay = _own(pid)
    year = pay.year
    db.session.delete(pay)
    db.session.commit()
    flash("Movimiento eliminado (la factura y el gasto que generó, si los hay, se conservan).", "success")
    return redirect(url_for("social.index", ejercicio=year))


@bp.route("/pagos/<int:pid>/deshacer-pago", methods=["POST"])
@login_required
def payment_unpay(pid):
    pay = _own(pid)
    pay.status = "prevista"
    pay.paid_date = None
    db.session.commit()
    flash("La cuota vuelve a estar prevista. Si se registró como gasto, revísalo en Facturas y en Mis gastos.",
          "info")
    return redirect(url_for("social.index", ejercicio=pay.year))


@bp.route("/tramites")
@login_required
def procedures():
    groups = {"Seguridad Social": [], "Hacienda": [], "Otros": []}
    for proc in rules.PROCEDURES:
        groups.setdefault(proc.org, []).append(proc)
    deadline, effect = rules.next_base_change(date.today())
    from ..fiscal import tramites
    from ..models import TaxProfile

    profile = TaxProfile.query.filter_by(user_id=current_holder.id).first()
    return render_template("social/procedures.html", groups=groups, base_deadline=deadline, base_effect=effect,
                           yr=rules.year_rules(date.today().year), mine=tramites.for_profile(profile),
                           profile=profile)
