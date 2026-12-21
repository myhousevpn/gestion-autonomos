"""Mis gastos: registro de cualquier gasto con su etiqueta fiscal (finanzas personales)."""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from decimal import Decimal

from flask import Blueprint, Response, flash, jsonify, redirect, render_template, request, url_for
from flask_login import login_required

from ..contacts.routes import validate_spanish_nif
from ..documents.storage import UploadError, save_upload
from ..extensions import db
from ..models import EXPENSE_CATEGORIES, PersonalExpense, Property, money
from ..rentals import rules as rental_rules
from ..security import audit
from ..tenancy import current_holder
from ..utils import csv_row, parse_amount, parse_date, parse_decimal, safe_next
from . import rules
from .services import (FinanceError, classify, import_received_invoices, overview, register_as_business_invoice,
                       register_as_rental_expense)

bp = Blueprint("finance", __name__, url_prefix="/gastos")


def _own(eid: int) -> PersonalExpense:
    return PersonalExpense.query.filter_by(id=eid, user_id=current_holder.id).first_or_404()


def _range() -> tuple[date, date, str]:
    today = date.today()
    preset = request.args.get("periodo", "anio")
    if preset == "mes":
        start, end = date(today.year, today.month, 1), today
    elif preset == "12m":
        start = date(today.year - 1, today.month, 1)
        end = today
    elif preset == "anio_pasado":
        start, end = date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    elif preset == "rango":
        start = parse_date(request.args.get("desde"), date(today.year, 1, 1))
        end = parse_date(request.args.get("hasta"), today)
    else:
        preset = "anio"
        start, end = date(today.year, 1, 1), date(today.year, 12, 31)
    if end < start:
        start, end = end, start
    return start, end, preset


def _filtered(start: date, end: date):
    q = PersonalExpense.query.filter(PersonalExpense.user_id == current_holder.id, PersonalExpense.date >= start,
                                     PersonalExpense.date <= end)
    status = request.args.get("estado")
    if status in rules.FISCAL_STATUSES:
        q = q.filter(PersonalExpense.fiscal_status == status)
    cat = request.args.get("categoria")
    if cat in rules.CATEGORIES:
        q = q.filter(PersonalExpense.category == cat)
    term = (request.args.get("q") or "").strip()
    if term:
        like = f"%{term}%"
        q = q.filter(db.or_(PersonalExpense.concept.ilike(like), PersonalExpense.merchant.ilike(like),
                            PersonalExpense.tags.ilike(like)))
    return q.order_by(PersonalExpense.date.desc(), PersonalExpense.id.desc())


@bp.route("/")
@login_required
def index():
    start, end, preset = _range()
    rows = _filtered(start, end).limit(1000).all()
    data = overview(current_holder.id, start, end)
    total_rows = db.session.query(db.func.count()).select_from(PersonalExpense).filter(
        PersonalExpense.user_id == current_holder.id).scalar()
    return render_template("finance/index.html", rows=rows, data=data, start=start, end=end, preset=preset,
                           statuses=rules.FISCAL_STATUSES, categories=rules.CATEGORIES,
                           payment_methods=rules.PAYMENT_METHODS, has_any=bool(total_rows))


@bp.route("/datos.json")
@login_required
def data_json():
    start, end, _ = _range()
    return jsonify(overview(current_holder.id, start, end) | {"start": start.isoformat(), "end": end.isoformat()})


def _fill(e: PersonalExpense, form, files) -> list[str]:
    errors: list[str] = []
    e.date = parse_date(form.get("date"))
    if not e.date:
        errors.append("Fecha no válida.")
    amount = parse_amount(form.get("amount"))
    if amount is None or amount <= 0:
        errors.append("El importe debe ser mayor que 0.")
    else:
        e.amount = money(amount)
    e.concept = (form.get("concept") or "").strip()[:255]
    if not e.concept:
        errors.append("Escribe un concepto (qué has comprado o pagado).")
    e.merchant = (form.get("merchant") or "").strip()[:200] or None
    nif = (form.get("merchant_nif") or "").strip().upper().replace(" ", "").replace("-", "") or None
    if nif and re.fullmatch(r"[0-9A-Z]{9}", nif) and not validate_spanish_nif(nif):
        errors.append("El NIF del comercio no es válido.")
    e.merchant_nif = nif
    e.category = form.get("category") if form.get("category") in rules.CATEGORIES else "otros"
    e.payment_method = form.get("payment_method") if form.get("payment_method") in rules.PAYMENT_METHODS else "otro"
    tags = [t.strip()[:40] for t in (form.get("tags") or "").split(",") if t.strip()]
    e.tags = ", ".join(dict.fromkeys(tags))[:255] or None
    e.notes = (form.get("notes") or "").strip() or None
    status = form.get("fiscal_status") or "pendiente"
    new_pct = parse_decimal(form.get("deductible_pct"), None)
    try:
        changed = (status != e.fiscal_status or (form.get("fiscal_reason") or "").strip() != (e.fiscal_reason or "")
                   or rules.valid_pct(status, new_pct if new_pct is not None else 100)
                   != Decimal(e.deductible_pct or 0))
        if changed:
            classify(e, status, new_pct, form.get("fiscal_reason"), "usuario")
    except FinanceError as exc:
        errors.append(str(exc))
    f = files.get("documento") if files else None
    if not errors and f and f.filename:
        try:
            e.document_id = save_upload(current_holder.id, f, kind="justificante").id
        except UploadError as exc:
            errors.append(f"Documento: {exc}")
    return errors


def _render_form(e, **extra):
    props = Property.query.filter_by(user_id=current_holder.id).order_by(Property.alias).all()
    suggestions = {k: {"status": c.default_status, "pct": c.default_pct, "hint": c.hint}
                   for k, c in rules.CATEGORIES.items()}
    return render_template("finance/form.html", e=e, statuses=rules.FISCAL_STATUSES, categories=rules.CATEGORIES,
                           payment_methods=rules.PAYMENT_METHODS, suggestions=suggestions, properties=props,
                           business_categories=EXPENSE_CATEGORIES, rental_categories=rental_rules.CATEGORIES,
                           rules_list=rules.RULES, **extra)


@bp.route("/nuevo", methods=["GET", "POST"])
@bp.route("/<int:eid>/editar", methods=["GET", "POST"])
@login_required
def form(eid=None):
    e = _own(eid) if eid else PersonalExpense(user_id=current_holder.id, date=date.today(), category="otros",
                                              payment_method="tarjeta", fiscal_status="pendiente",
                                              deductible_pct=Decimal(0))
    if request.method == "POST":
        errors = _fill(e, request.form, request.files)
        if errors:
            for msg in errors:
                flash(msg, "danger")
            with db.session.no_autoflush:
                html = _render_form(e)
            db.session.rollback()
            return html
        db.session.add(e)
        db.session.commit()
        flash("Gasto guardado.", "success")
        if request.form.get("next_action") == "otro":
            return redirect(url_for("finance.form"))
        return redirect(url_for("finance.form", eid=e.id) if e.fiscal_status in {"actividad", "alquiler"}
                        and not (e.invoice_id or e.rental_expense_id) else url_for("finance.index"))
    return _render_form(e)


@bp.route("/<int:eid>/eliminar", methods=["POST"])
@login_required
def delete(eid):
    e = _own(eid)
    db.session.delete(e)
    db.session.commit()
    flash("Gasto eliminado del registro. Si estaba registrado como factura o en un inmueble, allí se conserva.",
          "success")
    return redirect(safe_next(request.form.get("next")) or url_for("finance.index"))


@bp.route("/<int:eid>/clasificar", methods=["POST"])
@login_required
def quick_classify(eid):
    e = _own(eid)
    try:
        classify(e, request.form.get("fiscal_status", "pendiente"),
                 parse_decimal(request.form.get("deductible_pct"), None), request.form.get("fiscal_reason"), "usuario")
        db.session.commit()
        flash("Clasificación guardada.", "success")
    except FinanceError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(safe_next(request.form.get("next")) or url_for("finance.index"))


@bp.route("/<int:eid>/a-la-actividad", methods=["POST"])
@login_required
def to_business(eid):
    e = _own(eid)
    if e.fiscal_status != "actividad":
        flash("Primero clasifica el gasto como deducible de la actividad.", "warning")
        return redirect(url_for("finance.form", eid=e.id))
    try:
        inv = register_as_business_invoice(e, current_holder, request.form)
        audit("expense_to_invoice", f"{e.id} → {inv.id}")
        flash("Registrado como factura recibida: ya cuenta en el 303, el 130 y los libros registro.", "success")
    except FinanceError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("finance.form", eid=e.id))


@bp.route("/<int:eid>/al-inmueble", methods=["POST"])
@login_required
def to_rental(eid):
    e = _own(eid)
    if e.fiscal_status != "alquiler":
        flash("Primero clasifica el gasto como deducible del alquiler.", "warning")
        return redirect(url_for("finance.form", eid=e.id))
    try:
        register_as_rental_expense(e, current_holder.id, request.form.get("property_id", type=int) or 0,
                                   request.form.get("rental_category", ""), request.form.get("allocation"))
        flash("Anotado en el inmueble: ya cuenta en su ficha de la Renta.", "success")
    except FinanceError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("finance.form", eid=e.id))


@bp.route("/importar-facturas", methods=["POST"])
@login_required
def import_invoices():
    n = import_received_invoices(current_holder.id)
    flash(f"{n} factura(s) recibida(s) añadida(s) al registro de gastos." if n else
          "Todas tus facturas recibidas ya estaban en el registro.", "success" if n else "info")
    return redirect(url_for("finance.index"))


@bp.route("/exportar.csv")
@login_required
def export_csv():
    start, end, _ = _range()
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Fecha", "Concepto", "Comercio", "NIF", "Categoría", "Importe", "Clasificación fiscal",
                "% deducible", "Importe deducible", "Motivo", "Clasificado por", "Etiquetas", "Forma de pago"])
    for e in _filtered(start, end):
        w.writerow(csv_row([e.date.strftime("%d/%m/%Y"), e.concept, e.merchant or "", e.merchant_nif or "",
                            rules.CATEGORIES.get(e.category, rules.CATEGORIES["otros"]).label,
                            str(e.amount).replace(".", ","), rules.FISCAL_STATUSES[e.fiscal_status][0],
                            str(e.deductible_pct).replace(".", ","), str(e.deductible_amount).replace(".", ","),
                            e.fiscal_reason or "", e.classified_by or "", e.tags or "",
                            rules.PAYMENT_METHODS.get(e.payment_method, "")]))
    return Response("﻿" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=gastos_{start}_{end}.csv"})


@bp.route("/guia")
@login_required
def guide():
    return render_template("finance/guide.html", rules_list=rules.RULES, requirements=rules.REQUIREMENTS,
                           categories=rules.CATEGORIES, statuses=rules.FISCAL_STATUSES)
