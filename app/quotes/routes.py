"""Presupuestos: crear, enviar, aceptar (→ factura) o rechazar."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from flask_login import login_required

from ..extensions import db
from ..invoices.routes import _num, logo_path
from ..models import (INCOME_CATEGORIES, OPERATION_KINDS, QUOTE_STATUSES, Contact, InvoiceSeries, Quote, TaxProfile,
                      UserSettings)
from ..pdf import invoice_pdf
from ..security import audit
from ..tenancy import current_holder
from . import services
from .services import QuoteError

bp = Blueprint("quotes", __name__, url_prefix="/presupuestos")
PER_PAGE = 25


def _own(qid: int) -> Quote:
    return Quote.query.filter_by(id=qid, user_id=current_holder.id).first_or_404()


def _values(q: Quote, form=None):
    if form is not None:
        vals = {k: form.get(k) for k in form.keys()}
        lists = [form.getlist(k) for k in ("line_desc", "line_qty", "line_price", "line_discount", "line_vat",
                                           "line_surcharge")]
        lines = [dict(description=d, quantity=qt, unit_price=p, discount_pct=dc, vat_rate=v, surcharge_rate=sr)
                 for d, qt, p, dc, v, sr in zip(*lists)]
    else:
        vals = dict(contact_id=q.contact_id or request.args.get("contacto"),
                    issue_date=q.issue_date.isoformat() if q.issue_date else "",
                    valid_until=q.valid_until.isoformat() if q.valid_until else "", category=q.category,
                    operation_kind=q.operation_kind, irpf_rate=_num(q.irpf_rate), concept=q.concept or "",
                    conditions=q.conditions or "", notes=q.notes or "", payment_method=q.payment_method or "",
                    legal_mention=q.legal_mention or "", tax_kind=q.tax_kind or "IVA",
                    oss_country=q.oss_country or "")
        lines = [dict(description=ln.description, quantity=_num(ln.quantity), unit_price=_num(ln.unit_price),
                      discount_pct=_num(ln.discount_pct), vat_rate=_num(ln.vat_rate),
                      surcharge_rate=_num(ln.surcharge_rate)) for ln in q.lines]
    if not lines:
        from ..fiscal import indirectos

        profile = TaxProfile.query.filter_by(user_id=current_holder.id).first()
        rate = indirectos.default_rate(vals.get("tax_kind") or indirectos.tax_for_profile(profile), profile)
        lines = [dict(description="", quantity="1", unit_price="0", discount_pct="0", vat_rate=_num(rate),
                      surcharge_rate="0")]
    return vals, lines


def _form_ctx(q: Quote, form=None):
    vals, lines = _values(q, form)
    contacts = Contact.query.filter(Contact.user_id == current_holder.id, Contact.kind.in_(("cliente", "ambos"))) \
        .order_by(Contact.name).all()
    has_re = any(str(ln.get("surcharge_rate") or "0") not in {"0", "0.00", ""} for ln in lines)
    from ..fiscal import indirectos
    from ..invoices.routes import tax_info_for
    from ..models import TAX_KINDS, operation_kinds_for

    profile = TaxProfile.query.filter_by(user_id=current_holder.id).first()
    tax = vals.get("tax_kind") or indirectos.tax_for_profile(profile)
    oss = indirectos.oss_status(current_holder.id) if tax == "IVA" else None
    return dict(q=q, vals=vals, lines=lines, contacts=contacts, has_re=has_re, categories=INCOME_CATEGORIES,
                operation_kinds=operation_kinds_for(tax), tax=tax, tax_kinds=TAX_KINDS,
                tax_info=tax_info_for(profile, oss), oss=oss)


@bp.route("/")
@login_required
def index():
    q = Quote.query.filter_by(user_id=current_holder.id)
    status = request.args.get("estado")
    today = date.today()
    if status == "caducado":
        q = q.filter(Quote.status.in_(("borrador", "enviado")), Quote.valid_until < today)
    elif status in QUOTE_STATUSES:
        q = q.filter(Quote.status == status)
    term = (request.args.get("q") or "").strip()
    if term:
        like = f"%{term}%"
        q = q.filter(db.or_(Quote.number.ilike(like), Quote.contact_name.ilike(like), Quote.concept.ilike(like)))
    page = q.order_by(Quote.issue_date.desc(), Quote.id.desc()).paginate(
        page=request.args.get("page", 1, type=int), per_page=PER_PAGE, error_out=False)
    allq = Quote.query.filter_by(user_id=current_holder.id).all()
    pending = [x for x in allq if x.status in {"borrador", "enviado"} and not x.is_expired]
    decided = [x for x in allq if x.status in {"aceptado", "facturado", "rechazado"}]
    won = [x for x in decided if x.status in {"aceptado", "facturado"}]
    stats = {"pending": len(pending), "pending_amount": sum((x.base_total for x in pending), 0),
             "won_amount": sum((x.base_total for x in won), 0),
             "rate": round(100 * len(won) / len(decided)) if decided else None,
             "expired": sum(1 for x in allq if x.is_expired)}
    return render_template("quotes/index.html", page=page, stats=stats, statuses=QUOTE_STATUSES, today=today)


@bp.route("/nuevo", methods=["GET", "POST"])
@bp.route("/<int:qid>/editar", methods=["GET", "POST"])
@login_required
def form(qid=None):
    q = _own(qid) if qid else services.new_quote(current_holder.id)
    if qid and not q.is_editable:
        flash("Este presupuesto ya está aceptado o facturado y no se puede modificar. Puedes duplicarlo.", "warning")
        return redirect(url_for("quotes.detail", qid=q.id))
    if request.method == "POST":
        try:
            services.fill(q, request.form, current_holder.id)
            if q.status == "rechazado":
                services.reopen(q)
            db.session.add(q)
            if request.form.get("action") == "send":
                services.mark_sent(q)
            audit("quote_save", q.number)
            db.session.commit()
            flash(f"Presupuesto {q.number} guardado.", "success")
            return redirect(url_for("quotes.detail", qid=q.id))
        except QuoteError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            if qid:
                q = _own(qid)
            return render_template("quotes/form.html", **_form_ctx(q, request.form)), 400
    return render_template("quotes/form.html", **_form_ctx(q))


@bp.route("/<int:qid>")
@login_required
def detail(qid):
    q = _own(qid)
    series = InvoiceSeries.query.filter_by(user_id=current_holder.id, is_rectificative=False, active=True) \
        .order_by(InvoiceSeries.is_default.desc(), InvoiceSeries.code).all()
    return render_template("quotes/detail.html", q=q, statuses=QUOTE_STATUSES, series=series,
                           categories=INCOME_CATEGORIES, operation_kinds=OPERATION_KINDS)


def _action(qid, fn, ok_msg):
    q = _own(qid)
    try:
        fn(q)
        db.session.commit()
        flash(ok_msg.format(q=q), "success")
    except QuoteError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("quotes.detail", qid=qid))


@bp.route("/<int:qid>/enviado", methods=["POST"])
@login_required
def sent(qid):
    return _action(qid, services.mark_sent, "Presupuesto {q.number} marcado como enviado.")


@bp.route("/<int:qid>/rechazar", methods=["POST"])
@login_required
def reject(qid):
    return _action(qid, lambda q: services.reject(q, request.form.get("reason")),
                   "Presupuesto {q.number} marcado como rechazado.")


@bp.route("/<int:qid>/reabrir", methods=["POST"])
@login_required
def reopen(qid):
    return _action(qid, services.reopen, "Presupuesto {q.number} reabierto.")


@bp.route("/<int:qid>/aceptar", methods=["POST"])
@login_required
def accept(qid):
    q = _own(qid)
    create = "on" in request.form.getlist("create_invoice") or "create_invoice" not in request.form
    issue_now = request.form.get("issue_now") == "on"
    try:
        inv, warning = services.accept(q, create_invoice=create, issue_now=issue_now,
                                       series_id=request.form.get("series_id", type=int))
        audit("quote_accept", q.number + (f" → {inv.display_number}" if inv else ""))
        db.session.commit()
    except QuoteError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("quotes.detail", qid=qid))
    if not inv:
        flash(f"Presupuesto {q.number} aceptado. Genera la factura cuando quieras.", "success")
        return redirect(url_for("quotes.detail", qid=qid))
    if warning:
        flash(warning, "warning")
        return redirect(url_for("invoices.edit", invoice_id=inv.id))
    if inv.status == "borrador":
        flash("Presupuesto aceptado. Revisa la factura y emítela para que cuente en tus modelos.", "success")
        return redirect(url_for("invoices.edit", invoice_id=inv.id))
    flash(f"Presupuesto aceptado y factura {inv.number} emitida: ya cuenta en el 303, el 130 y los libros.",
          "success")
    return redirect(url_for("invoices.detail", invoice_id=inv.id))


@bp.route("/<int:qid>/facturar", methods=["POST"])
@login_required
def to_invoice(qid):
    """Genera la factura de un presupuesto ya aceptado."""
    q = _own(qid)
    if q.status != "aceptado":
        flash("Primero marca el presupuesto como aceptado.", "warning")
        return redirect(url_for("quotes.detail", qid=qid))
    try:
        inv = services.to_invoice(q, request.form.get("series_id", type=int))
        db.session.commit()
    except QuoteError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("quotes.detail", qid=qid))
    flash("Factura creada como borrador: revísala y emítela.", "success")
    return redirect(url_for("invoices.edit", invoice_id=inv.id))


@bp.route("/<int:qid>/duplicar", methods=["POST"])
@login_required
def duplicate(qid):
    q = services.duplicate(_own(qid))
    db.session.commit()
    flash(f"Copia creada: {q.number}. Revísala y guárdala.", "info")
    return redirect(url_for("quotes.form", qid=q.id))


@bp.route("/<int:qid>/eliminar", methods=["POST"])
@login_required
def delete(qid):
    q = _own(qid)
    try:
        number = q.number
        services.delete(q)
        db.session.commit()
        flash(f"Presupuesto {number} eliminado.", "success")
        return redirect(url_for("quotes.index"))
    except QuoteError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("quotes.detail", qid=qid))


@bp.route("/<int:qid>/pdf")
@login_required
def pdf(qid):
    q = _own(qid)
    profile = TaxProfile.query.filter_by(user_id=current_holder.id).first()
    if not profile:
        abort(404)
    settings = UserSettings.query.filter_by(user_id=current_holder.id).first()
    data = invoice_pdf(q, profile, settings, logo_path(current_holder.id))
    disposition = "attachment" if request.args.get("descargar") else "inline"
    return Response(data, mimetype="application/pdf",
                    headers={"Content-Disposition": f'{disposition}; filename="Presupuesto-{q.number}.pdf"'})
