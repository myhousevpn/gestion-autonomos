"""Invoices: issued (emitidas) and received (recibidas)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from flask import (Blueprint, Response, abort, flash, redirect, render_template, request, url_for)
from flask_login import current_user, login_required

from ..documents.storage import UploadError, save_bytes, save_upload
from ..extensions import db
from ..models import (EXPENSE_CATEGORIES, INCOME_CATEGORIES, OPERATION_KINDS, VERIFACTU_INVOICE_TYPES, Contact,
                      Document, Invoice, InvoiceLine, InvoiceSeries, TaxProfile, UserSettings)
from ..pdf import invoice_pdf
from ..security import audit
from ..utils import parse_date
from . import services
from .services import InvoiceError

bp = Blueprint("invoices", __name__, url_prefix="/facturas")
PER_PAGE = 25


def _own(invoice_id: int) -> Invoice:
    return Invoice.query.filter_by(id=invoice_id, user_id=current_user.id).first_or_404()


def logo_path(user_id: int):
    from ..settings.routes import logo_file

    return logo_file(user_id)


def _num(v) -> str:
    """Decimal -> editable string (no trailing zeros noise): 21.00 -> '21', 1.500 -> '1.5'."""
    if v is None:
        return ""
    d = Decimal(str(v)).normalize()
    return format(d, "f")


def _form_values(direction: str, inv: Invoice | None, form) -> tuple[dict, list[dict]]:
    profile = TaxProfile.query.filter_by(user_id=current_user.id).first()
    if form is not None:
        vals = {k: form.get(k) for k in form.keys()}
        for flag in ("deductible", "is_investment_good", "paid"):
            vals[flag] = form.get(flag) == "on"
        lists = [form.getlist(k) for k in ("line_desc", "line_qty", "line_price", "line_discount", "line_vat",
                                           "line_surcharge")]
        lines = [dict(description=d, quantity=q, unit_price=p, discount_pct=dc, vat_rate=v, surcharge_rate=sr)
                 for d, q, p, dc, v, sr in zip(*lists)]
    elif inv is not None and inv.id:
        vals = dict(series_id=inv.series_id, invoice_type=inv.invoice_type, number=inv.number,
                    issue_date=inv.issue_date.isoformat(), operation_date=inv.operation_date.isoformat() if inv.operation_date else "",
                    due_date=inv.due_date.isoformat() if inv.due_date else "", contact_id=inv.contact_id,
                    category=inv.category, operation_kind=inv.operation_kind, intracom_key=inv.intracom_key,
                    irpf_rate=_num(inv.irpf_rate), concept=inv.concept, payment_method=inv.payment_method,
                    legal_mention=inv.legal_mention, notes=inv.notes, deductible=inv.deductible,
                    deductible_pct=_num(inv.deductible_pct), is_investment_good=inv.is_investment_good,
                    paid=inv.status == "pagada", aeat_concept=inv.aeat_concept or "")
        lines = [dict(description=l.description, quantity=_num(l.quantity), unit_price=_num(l.unit_price),
                      discount_pct=_num(l.discount_pct), vat_rate=_num(l.vat_rate), surcharge_rate=_num(l.surcharge_rate))
                 for l in inv.lines]
    else:
        vals = dict(issue_date=date.today().isoformat(), invoice_type="F1", operation_kind="nacional",
                    category="servicios" if direction == "emitida" else "otros",
                    irpf_rate=_num(services.default_irpf_rate(profile)) if direction == "emitida" else "0",
                    deductible=True, deductible_pct="100", payment_method="Transferencia bancaria",
                    contact_id=request.args.get("contacto"))
        lines = []
    if not lines:
        lines = [dict(description="", quantity="1", unit_price="0", discount_pct="0", vat_rate="21", surcharge_rate="0")]
    return vals, lines


def _form_context(direction: str, inv: Invoice | None = None, form=None):
    profile = TaxProfile.query.filter_by(user_id=current_user.id).first()
    kinds = ("cliente", "ambos") if direction == "emitida" else ("proveedor", "ambos")
    contacts = Contact.query.filter(Contact.user_id == current_user.id, Contact.kind.in_(kinds)).order_by(Contact.name).all()
    series = InvoiceSeries.query.filter_by(user_id=current_user.id, active=True).order_by(InvoiceSeries.code).all()
    vals, lines = _form_values(direction, inv, form)
    has_re = any(str(l.get("surcharge_rate") or "0") not in {"0", "0.00", ""} for l in lines)
    from ..fiscal.libros import CONCEPTOS_GASTO, CONCEPTOS_INGRESO, GASTO_POR_CATEGORIA, INGRESO_POR_CATEGORIA

    conceptos = CONCEPTOS_INGRESO if direction == "emitida" else CONCEPTOS_GASTO
    by_cat = INGRESO_POR_CATEGORIA if direction == "emitida" else GASTO_POR_CATEGORIA
    return dict(conceptos=conceptos, concepto_por_categoria=by_cat, direction=direction, inv=inv, contacts=contacts, series=series, profile=profile, vals=vals,
                lines=lines, has_re=has_re,
                categories=INCOME_CATEGORIES if direction == "emitida" else EXPENSE_CATEGORIES,
                operation_kinds=OPERATION_KINDS, invoice_types=VERIFACTU_INVOICE_TYPES, today=date.today())


# ---------------------------------------------------------------------------
# List
# ---------------------------------------------------------------------------
@bp.route("/")
@login_required
def index():
    direction = request.args.get("tipo", "emitida")
    if direction not in {"emitida", "recibida"}:
        direction = "emitida"
    q = Invoice.query.filter_by(user_id=current_user.id, direction=direction)
    desde = parse_date(request.args.get("desde"))
    hasta = parse_date(request.args.get("hasta"))
    if desde:
        q = q.filter(Invoice.issue_date >= desde)
    if hasta:
        q = q.filter(Invoice.issue_date <= hasta)
    if request.args.get("estado"):
        q = q.filter(Invoice.status == request.args["estado"])
    if request.args.get("contacto", type=int):
        q = q.filter(Invoice.contact_id == request.args.get("contacto", type=int))
    if request.args.get("categoria"):
        q = q.filter(Invoice.category == request.args["categoria"])
    term = request.args.get("q", "").strip()
    if term:
        like = f"%{term}%"
        q = q.filter(db.or_(Invoice.number.ilike(like), Invoice.contact_name.ilike(like),
                            Invoice.concept.ilike(like), Invoice.contact_nif.ilike(like)))
    totals = q.with_entities(db.func.coalesce(db.func.sum(Invoice.base_total), 0),
                             db.func.coalesce(db.func.sum(Invoice.vat_total), 0),
                             db.func.coalesce(db.func.sum(Invoice.total), 0)).first()
    page = q.order_by(Invoice.issue_date.desc(), Invoice.id.desc()).paginate(
        page=request.args.get("page", 1, type=int), per_page=PER_PAGE, error_out=False)
    contacts = Contact.query.filter_by(user_id=current_user.id).order_by(Contact.name).all()
    return render_template("invoices/index.html", page=page, direction=direction, totals=totals,
                           contacts=contacts,
                           categories=INCOME_CATEGORIES if direction == "emitida" else EXPENSE_CATEGORIES)


# ---------------------------------------------------------------------------
# Create / edit
# ---------------------------------------------------------------------------
@bp.route("/nueva/<direction>", methods=["GET", "POST"])
@login_required
def new(direction):
    if direction not in {"emitida", "recibida"}:
        abort(404)
    inv = Invoice(user_id=current_user.id, direction=direction,
                  status="borrador" if direction == "emitida" else "registrada")
    if request.method == "POST":
        try:
            services.fill_from_form(inv, request.form, current_user.id)
            db.session.add(inv)
            db.session.flush()
            if direction == "recibida":
                f = request.files.get("file")
                if f and f.filename:
                    save_upload(current_user.id, f, invoice_id=inv.id)
            if direction == "emitida" and request.form.get("action") == "issue":
                services.issue(inv)
                flash(f"Factura {inv.number} emitida.", "success")
            else:
                flash("Factura guardada.", "success")
            audit("invoice_create", f"{direction} {inv.display_number}")
            db.session.commit()
            return redirect(url_for("invoices.detail", invoice_id=inv.id))
        except (InvoiceError, UploadError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return render_template("invoices/form.html", **_form_context(direction, None, request.form)), 400
    return render_template("invoices/form.html", **_form_context(direction))


@bp.route("/<int:invoice_id>/editar", methods=["GET", "POST"])
@login_required
def edit(invoice_id):
    inv = _own(invoice_id)
    if inv.is_locked:
        flash("Esta factura ya está emitida y es inalterable. Si hay un error, emite una rectificativa.", "warning")
        return redirect(url_for("invoices.detail", invoice_id=inv.id))
    if request.method == "POST":
        try:
            services.fill_from_form(inv, request.form, current_user.id)
            db.session.flush()
            f = request.files.get("file")
            if f and f.filename:
                save_upload(current_user.id, f, invoice_id=inv.id)
            if inv.direction == "emitida" and request.form.get("action") == "issue":
                services.issue(inv)
                flash(f"Factura {inv.number} emitida.", "success")
            else:
                flash("Cambios guardados.", "success")
            db.session.commit()
            return redirect(url_for("invoices.detail", invoice_id=inv.id))
        except (InvoiceError, UploadError) as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            inv = _own(invoice_id)
            return render_template("invoices/form.html", **_form_context(inv.direction, inv, request.form)), 400
    return render_template("invoices/form.html", **_form_context(inv.direction, inv))


@bp.route("/<int:invoice_id>")
@login_required
def detail(invoice_id):
    inv = _own(invoice_id)
    rectifications = Invoice.query.filter_by(user_id=current_user.id, rectified_invoice_id=inv.id).all()
    return render_template("invoices/detail.html", inv=inv, rectifications=rectifications,
                           categories={**INCOME_CATEGORIES, **EXPENSE_CATEGORIES}, operation_kinds=OPERATION_KINDS,
                           invoice_types=VERIFACTU_INVOICE_TYPES)


@bp.route("/<int:invoice_id>/duplicar", methods=["POST"])
@login_required
def duplicate(invoice_id):
    src = _own(invoice_id)
    inv = Invoice(user_id=current_user.id, direction=src.direction,
                  status="borrador" if src.direction == "emitida" else "registrada",
                  series_id=src.series_id if src.series and not src.series.is_rectificative else None,
                  invoice_type="F1" if src.invoice_type.startswith("R") else src.invoice_type,
                  issue_date=date.today(), year=date.today().year, contact_id=src.contact_id,
                  contact_name=src.contact_name, contact_nif=src.contact_nif, contact_address=src.contact_address,
                  contact_country=src.contact_country, category=src.category, operation_kind=src.operation_kind,
                  intracom_key=src.intracom_key, irpf_rate=src.irpf_rate, concept=src.concept,
                  legal_mention=src.legal_mention, payment_method=src.payment_method, deductible=src.deductible,
                  deductible_pct=src.deductible_pct, number=None)
    if inv.series_id is None and src.direction == "emitida":
        default = InvoiceSeries.query.filter_by(user_id=current_user.id, is_default=True).first()
        inv.series_id = default.id if default else None
    for line in src.lines:
        inv.lines.append(InvoiceLine(position=line.position, description=line.description,
                                     quantity=abs(Decimal(line.quantity)), unit_price=line.unit_price,
                                     discount_pct=line.discount_pct, vat_rate=line.vat_rate,
                                     surcharge_rate=line.surcharge_rate))
    inv.recompute_totals()
    if src.direction == "recibida":
        inv.number = f"{src.number}-copia"
    db.session.add(inv)
    db.session.commit()
    flash("Copia creada como borrador. Revísala antes de emitirla.", "info")
    return redirect(url_for("invoices.edit", invoice_id=inv.id))


# ---------------------------------------------------------------------------
# State transitions
# ---------------------------------------------------------------------------
@bp.route("/<int:invoice_id>/emitir", methods=["POST"])
@login_required
def issue(invoice_id):
    inv = _own(invoice_id)
    try:
        services.issue(inv)
        audit("invoice_issue", inv.number)
        db.session.commit()
        flash(f"Factura {inv.number} emitida. Ya es definitiva e inalterable.", "success")
    except InvoiceError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("invoices.detail", invoice_id=invoice_id))


@bp.route("/<int:invoice_id>/anular", methods=["POST"])
@login_required
def cancel(invoice_id):
    inv = _own(invoice_id)
    try:
        services.cancel(inv)
        audit("invoice_cancel", inv.number)
        db.session.commit()
        flash("Factura anulada.", "success")
    except InvoiceError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("invoices.detail", invoice_id=invoice_id))


@bp.route("/<int:invoice_id>/rectificar", methods=["POST"])
@login_required
def rectify(invoice_id):
    inv = _own(invoice_id)
    if not inv.is_locked or inv.status == "anulada":
        flash("Solo se pueden rectificar facturas emitidas.", "warning")
        return redirect(url_for("invoices.detail", invoice_id=invoice_id))
    reason = (request.form.get("reason") or "").strip() or "Corrección de datos"
    rect = services.create_rectificative(inv, reason)
    db.session.commit()
    flash("Se ha creado un borrador de factura rectificativa con los importes en negativo. "
          "Ajusta las líneas (deja solo la diferencia si es una rectificación parcial) y emítela.", "info")
    return redirect(url_for("invoices.edit", invoice_id=rect.id))


@bp.route("/<int:invoice_id>/pagada", methods=["POST"])
@login_required
def toggle_paid(invoice_id):
    inv = _own(invoice_id)
    if inv.status in {"borrador", "anulada"}:
        flash("No se puede marcar como pagada.", "warning")
    elif inv.status == "pagada":
        inv.status = "emitida" if inv.direction == "emitida" else "registrada"
        inv.paid_date = None
    else:
        inv.status = "pagada"
        inv.paid_date = parse_date(request.form.get("paid_date"), date.today())
    db.session.commit()
    return redirect(request.form.get("next") or url_for("invoices.detail", invoice_id=invoice_id))


@bp.route("/<int:invoice_id>/eliminar", methods=["POST"])
@login_required
def delete(invoice_id):
    inv = _own(invoice_id)
    if inv.is_locked or inv.verifactu_records:
        flash("Las facturas emitidas no se pueden eliminar (obligación legal). Puedes anularla o rectificarla.", "danger")
        return redirect(url_for("invoices.detail", invoice_id=invoice_id))
    direction = inv.direction
    for doc in list(inv.documents):
        doc.invoice_id = None  # documents stay in the library
    audit("invoice_delete", inv.display_number)
    db.session.delete(inv)
    db.session.commit()
    flash("Factura eliminada. Sus documentos siguen disponibles en «Documentos».", "success")
    return redirect(url_for("invoices.index", tipo=direction))


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
@bp.route("/<int:invoice_id>/pdf")
@login_required
def pdf(invoice_id):
    inv = _own(invoice_id)
    if inv.direction != "emitida":
        abort(404)
    profile = TaxProfile.query.filter_by(user_id=current_user.id).first()
    settings = UserSettings.query.filter_by(user_id=current_user.id).first()
    data = invoice_pdf(inv, profile, settings, logo_path(current_user.id))
    filename = f"Factura-{(inv.number or 'borrador').replace('/', '-')}.pdf"
    # Keep an archived copy of the issued invoice (first generation only)
    if inv.is_locked and not any(d.generated for d in inv.documents):
        save_bytes(current_user.id, data, filename, invoice_id=inv.id, generated=True)
        db.session.commit()
    disposition = "attachment" if request.args.get("descargar") else "inline"
    return Response(data, mimetype="application/pdf",
                    headers={"Content-Disposition": f'{disposition}; filename="{filename}"'})
