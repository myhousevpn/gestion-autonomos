"""Presupuestos: alta, numeración, estados y conversión en factura.

Un presupuesto no tiene efectos fiscales. Al aceptarlo se genera una factura (borrador
o emitida); solo esa factura cuenta en el 303, el 130, los libros registro y Verifactu.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func

from ..extensions import db
from ..invoices import services as inv_services
from ..invoices.services import InvoiceError
from ..models import (INCOME_CATEGORIES, OPERATION_KINDS, Contact, Invoice, InvoiceLine, InvoiceSeries, Quote,
                      QuoteLine, TaxProfile, utcnow)
from ..utils import parse_date, parse_decimal

DEFAULT_VALIDITY_DAYS = 30


class QuoteError(ValueError):
    pass


def next_number(user_id: int, year: int) -> tuple[int, str]:
    seq = (db.session.query(func.max(Quote.seq)).filter(Quote.user_id == user_id, Quote.year == year).scalar()
           or 0) + 1
    return seq, f"P{year}-{seq:04d}"


def new_quote(user_id: int) -> Quote:
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    today = date.today()
    from ..fiscal import indirectos

    return Quote(user_id=user_id, status="borrador", issue_date=today, tax_kind=indirectos.tax_for_profile(profile),
                 valid_until=today + timedelta(days=DEFAULT_VALIDITY_DAYS), operation_kind="nacional",
                 category="servicios", irpf_rate=inv_services.default_irpf_rate(profile),
                 payment_method="Transferencia bancaria")


def fill(q: Quote, form, user_id: int) -> Quote:
    """Rellena el presupuesto desde un formulario (o un MultiDict del MCP)."""
    if not q.is_editable and q.id:
        raise QuoteError("Este presupuesto ya está aceptado o facturado: duplícalo para hacer otro.")
    contact_id = form.get("contact_id", type=int)
    contact = Contact.query.filter_by(id=contact_id, user_id=user_id).first() if contact_id else None
    if not contact:
        raise QuoteError("Selecciona el cliente del presupuesto.")
    q.contact_id = contact.id
    q.contact_name = contact.name
    q.contact_nif = (contact.nif or "").upper() or None
    q.contact_country = contact.country or "ES"
    q.contact_address = ", ".join(filter(None, [contact.address, contact.postal_code, contact.city, contact.province,
                                                None if contact.country == "ES" else contact.country]))
    q.issue_date = parse_date(form.get("issue_date"), q.issue_date or date.today())
    q.valid_until = parse_date(form.get("valid_until"), None)
    if q.valid_until and q.valid_until < q.issue_date:
        raise QuoteError("La fecha de validez no puede ser anterior a la del presupuesto.")
    cat = form.get("category") or "servicios"
    q.category = cat if cat in INCOME_CATEGORIES else "servicios"
    kind = form.get("operation_kind", "nacional")
    q.operation_kind = kind if kind in OPERATION_KINDS else "nacional"
    from ..fiscal import indirectos
    from ..models import TAX_KINDS

    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    tax = (form.get("tax_kind") or (q.tax_kind if q.id else "") or indirectos.tax_for_profile(profile)).upper()
    q.tax_kind = tax if tax in TAX_KINDS else indirectos.tax_for_profile(profile)
    if q.tax_kind != "IVA" and q.operation_kind in {"intracomunitaria", "oss"}:
        raise QuoteError(f"Con {q.tax_kind} no hay operaciones intracomunitarias ni ventanilla única: las ventas a "
                         "otros países son exportaciones.")
    q.oss_country = indirectos.eu_code((form.get("oss_country") or q.contact_country or "")[:2]) \
        if q.operation_kind == "oss" else None
    q.irpf_rate = parse_decimal(form.get("irpf_rate"), Decimal("0"))
    if q.irpf_rate < 0 or q.irpf_rate > 50:
        raise QuoteError("El porcentaje de retención IRPF no es válido.")
    for f, n in (("concept", 255), ("payment_method", 60), ("legal_mention", 255)):
        setattr(q, f, (form.get(f) or "").strip()[:n] or None)
    q.conditions = (form.get("conditions") or "").strip() or None
    q.notes = (form.get("notes") or "").strip() or None
    try:
        oss = q.operation_kind == "oss"
        default = indirectos.EU_STANDARD_RATES.get(q.oss_country or "", Decimal("21")) if oss else \
            indirectos.default_rate(q.tax_kind, profile)
        lines = inv_services.parse_lines(form, q.tax_kind, default, oss)
    except InvoiceError as exc:
        raise QuoteError(str(exc)) from exc
    q.lines.clear()
    for ln in lines:
        q.lines.append(QuoteLine(position=ln.position, description=ln.description, quantity=ln.quantity,
                                 unit_price=ln.unit_price, discount_pct=ln.discount_pct, vat_rate=ln.vat_rate,
                                 surcharge_rate=ln.surcharge_rate))
    try:
        inv_services.apply_tax_rules(q, profile, form.get("oss_reduced_ok") in ("on", "1", "true", "True"))
    except InvoiceError as exc:
        raise QuoteError(str(exc)) from exc
    q.recompute_totals()
    if not q.id:
        q.year = q.issue_date.year
        q.seq, q.number = next_number(user_id, q.year)
    return q


def mark_sent(q: Quote) -> None:
    if q.status not in {"borrador", "enviado"}:
        raise QuoteError("Solo se puede marcar como enviado un presupuesto en borrador.")
    q.status = "enviado"
    q.sent_at = q.sent_at or utcnow()


def reject(q: Quote, reason: str | None = None) -> None:
    if q.status not in {"borrador", "enviado"}:
        raise QuoteError("Solo se puede rechazar un presupuesto pendiente de respuesta.")
    q.status = "rechazado"
    q.decided_at = utcnow()
    q.rejection_reason = (reason or "").strip()[:255] or None


def reopen(q: Quote) -> None:
    if q.status not in {"rechazado", "aceptado"} or q.invoice_id:
        raise QuoteError("Solo se puede reabrir un presupuesto rechazado o aceptado sin factura.")
    q.status = "enviado" if q.sent_at else "borrador"
    q.decided_at = None
    q.rejection_reason = None


def to_invoice(q: Quote, series_id: int | None = None) -> Invoice:
    """Crea la factura (borrador) con los datos y líneas del presupuesto."""
    if q.invoice_id:
        raise QuoteError("Este presupuesto ya tiene factura.")
    series = None
    if series_id:
        series = InvoiceSeries.query.filter_by(id=series_id, user_id=q.user_id, is_rectificative=False).first()
    if not series:
        series = (InvoiceSeries.query.filter_by(user_id=q.user_id, is_default=True, is_rectificative=False).first()
                  or InvoiceSeries.query.filter_by(user_id=q.user_id, is_rectificative=False, active=True).first())
    if not series:
        raise QuoteError("Crea una serie de facturación en Ajustes para poder facturar.")
    today = date.today()
    inv = Invoice(user_id=q.user_id, direction="emitida", status="borrador", series_id=series.id,
                  invoice_type="F2" if series.is_simplified else "F1", issue_date=today, year=today.year,
                  contact_id=q.contact_id, contact_name=q.contact_name, contact_nif=q.contact_nif,
                  contact_address=q.contact_address, contact_country=q.contact_country, category=q.category,
                  operation_kind=q.operation_kind, tax_kind=q.tax_kind or "IVA", oss_country=q.oss_country,
                  irpf_rate=q.irpf_rate, concept=(q.concept or f"Según presupuesto {q.number}")[:255],
                  notes=f"Según presupuesto {q.number} de {q.issue_date:%d/%m/%Y}.",
                  legal_mention=q.legal_mention, payment_method=q.payment_method)
    for ln in q.lines:
        inv.lines.append(InvoiceLine(position=ln.position, description=ln.description, quantity=ln.quantity,
                                     unit_price=ln.unit_price, discount_pct=ln.discount_pct, vat_rate=ln.vat_rate,
                                     surcharge_rate=ln.surcharge_rate))
    # Si el perfil ha cambiado desde el presupuesto (p. ej. ahora en el REPEP), la factura sigue las reglas de hoy.
    inv_services.apply_tax_rules(inv, TaxProfile.query.filter_by(user_id=q.user_id).first(), reduced_ok=True)
    inv.recompute_totals()
    db.session.add(inv)
    db.session.flush()
    q.invoice_id = inv.id
    q.status = "facturado"
    return inv


def accept(q: Quote, *, create_invoice: bool = True, issue_now: bool = False,
           series_id: int | None = None) -> tuple[Invoice | None, str | None]:
    """Acepta el presupuesto y, si se pide, genera la factura y la emite.

    Devuelve (factura, aviso). Si la emisión falla (p. ej. falta el NIF del cliente), la factura queda en
    borrador y el aviso explica por qué.
    """
    if q.status not in {"borrador", "enviado", "aceptado"} or q.invoice_id:
        raise QuoteError("Este presupuesto ya está rechazado o facturado.")
    q.status = "aceptado"
    q.decided_at = utcnow()
    if not create_invoice:
        return None, None
    inv = to_invoice(q, series_id)
    if not issue_now:
        return inv, None
    try:
        with db.session.begin_nested():
            inv_services.issue(inv)
    except InvoiceError as exc:
        db.session.refresh(inv)
        return inv, f"La factura se ha creado como borrador pero no se ha podido emitir: {exc}"
    return inv, None


def duplicate(src: Quote) -> Quote:
    q = new_quote(src.user_id)
    for f in ("contact_id", "contact_name", "contact_nif", "contact_address", "contact_country", "category",
              "operation_kind", "tax_kind", "oss_country", "irpf_rate", "concept", "conditions", "notes", "payment_method", "legal_mention"):
        setattr(q, f, getattr(src, f))
    for ln in src.lines:
        q.lines.append(QuoteLine(position=ln.position, description=ln.description, quantity=ln.quantity,
                                 unit_price=ln.unit_price, discount_pct=ln.discount_pct, vat_rate=ln.vat_rate,
                                 surcharge_rate=ln.surcharge_rate))
    q.recompute_totals()
    q.year = q.issue_date.year
    q.seq, q.number = next_number(src.user_id, q.year)
    db.session.add(q)
    return q


def delete(q: Quote) -> None:
    if q.status == "facturado":
        raise QuoteError("Un presupuesto facturado no se elimina: queda como respaldo de su factura.")
    db.session.delete(q)


def release_invoice(inv: Invoice) -> None:
    """Si se elimina la factura (borrador) de un presupuesto, este vuelve a «aceptado»."""
    for q in Quote.query.filter_by(user_id=inv.user_id, invoice_id=inv.id).all():
        q.invoice_id = None
        q.status = "aceptado"
