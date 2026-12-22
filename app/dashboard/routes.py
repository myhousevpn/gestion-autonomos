"""Dashboards: interactive income vs expenses with filters and drill-down."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, jsonify, render_template, request, url_for
from flask_login import login_required

from ..models import EXPENSE_CATEGORIES, INCOME_CATEGORIES, OPERATION_KINDS, Contact
from ..stats import base_query, dashboard_data
from ..tenancy import current_holder
from ..utils import parse_date

bp = Blueprint("dashboard", __name__, url_prefix="/dashboards")


def _filters():
    today = date.today()
    start = parse_date(request.args.get("desde"), date(today.year, 1, 1))
    end = parse_date(request.args.get("hasta"), date(today.year, 12, 31))
    if end < start:
        start, end = end, start
    return dict(
        start=start, end=end,
        direction=request.args.get("tipo") or None,
        contact_id=request.args.get("contacto", type=int),
        category=request.args.get("categoria") or None,
        status=request.args.get("estado") or None,
        operation_kind=request.args.get("operacion") or None,
    )


@bp.route("/")
@login_required
def index():
    contacts = Contact.query.filter_by(user_id=current_holder.id).order_by(Contact.name).all()
    f = _filters()
    return render_template("dashboard/index.html", contacts=contacts, f=f,
                           categories={**INCOME_CATEGORIES, **EXPENSE_CATEGORIES}, operation_kinds=OPERATION_KINDS)


@bp.route("/api/datos")
@login_required
def data():
    f = _filters()
    gran = request.args.get("agrupar", "month")
    if gran not in {"day", "month", "quarter", "year"}:
        gran = "month"
    payload = dashboard_data(current_holder.id, f["start"], f["end"], direction=f["direction"],
                             contact_id=f["contact_id"], category=f["category"], status=f["status"],
                             operation_kind=f["operation_kind"], granularity=gran)
    return jsonify(payload)


@bp.route("/api/facturas")
@login_required
def invoices():
    """Drill-down list (click on a bar / slice → invoices behind it)."""
    f = _filters()
    rows = base_query(current_holder.id, f["start"], f["end"], f["direction"], f["contact_id"], f["category"],
                      f["status"], f["operation_kind"])
    contact_name = request.args.get("nombre")
    if contact_name:
        from ..models import Invoice

        rows = rows.filter(Invoice.contact_name == contact_name)
    out = []
    from ..extensions import db
    from ..models import Invoice as _Invoice

    for inv in rows.options(db.selectinload(_Invoice.documents)).order_by("issue_date").limit(500).all():
        doc = next(iter(inv.documents), None)
        out.append({
            "id": inv.id, "number": inv.display_number, "date": inv.issue_date.strftime("%d/%m/%Y"),
            "direction": inv.direction, "contact": inv.contact_name or "—",
            "category": (INCOME_CATEGORIES | EXPENSE_CATEGORIES).get(inv.category, inv.category or ""),
            "base": float(inv.base_total), "vat": float(inv.vat_total), "total": float(inv.total),
            "status": inv.status, "url": url_for("invoices.detail", invoice_id=inv.id),
            "doc_url": url_for("documents.view", doc_id=doc.id) if doc else (
                url_for("invoices.pdf", invoice_id=inv.id) if inv.direction == "emitida" else None),
            "doc_is_pdf": (doc.is_pdf if doc else inv.direction == "emitida"),
        })
    return jsonify(out)
