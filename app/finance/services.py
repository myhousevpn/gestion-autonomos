"""Lógica de los gastos personales: alta, clasificación, enlace con Hacienda y resúmenes."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from ..extensions import db
from ..models import EXPENSE_CATEGORIES, Invoice, PersonalExpense, Property, RentalExpense, money, utcnow
from ..rentals import rules as rental_rules
from . import rules

ZERO = Decimal("0")


class FinanceError(ValueError):
    pass


def classify(e: PersonalExpense, status: str, pct=None, reason: str | None = None, by: str = "usuario") -> None:
    if status not in rules.FISCAL_STATUSES:
        raise FinanceError("Clasificación fiscal no válida.")
    if status in {"actividad", "alquiler", "renta"} and pct in (None, ""):
        pct = 100
    e.fiscal_status = status
    e.deductible_pct = rules.valid_pct(status, pct)
    if status in {"actividad", "alquiler", "renta"} and e.deductible_pct == 0:
        raise FinanceError("Un gasto deducible necesita un porcentaje mayor que 0 (o clasifícalo como no deducible).")
    e.fiscal_reason = (reason or "").strip()[:2000] or None
    e.classified_by = (by or "usuario")[:60] if status != "pendiente" else None
    e.classified_at = utcnow() if status != "pendiente" else None


def register_as_business_invoice(e: PersonalExpense, user, data: dict) -> Invoice:
    """Registra el gasto como factura recibida de la actividad y lo enlaza (no se duplica en los totales)."""
    from ..mcp.tools import ToolError, registrar_factura_recibida  # import diferido: evita ciclos

    if e.invoice_id:
        raise FinanceError("Este gasto ya está registrado como factura recibida.")
    from ..fiscal import indirectos
    from ..models import TaxProfile

    profile = TaxProfile.query.filter_by(user_id=user.id).first()
    raw = str(data.get("tipo_iva") if data.get("tipo_iva") not in (None, "") else "")
    tax = (data.get("impuesto") or "").upper() or indirectos.tax_for_profile(profile)
    if "|" in raw:  # desplegable con impuesto y tipo, p. ej. «IGIC|7»
        tax, raw = raw.split("|", 1)
    vat = Decimal(raw) if raw else indirectos.default_rate(tax, profile)
    base = data.get("base_imponible")
    if base in (None, ""):
        base = money(Decimal(e.amount) / (1 + vat / 100))
    args = {
        "proveedor_nombre": data.get("proveedor_nombre") or e.merchant or "Proveedor",
        "proveedor_nif": data.get("proveedor_nif") or e.merchant_nif,
        "numero": (data.get("numero") or "").strip(),
        "fecha": e.date.isoformat(), "concepto": e.concept, "base_imponible": str(base), "tipo_iva": str(vat), "impuesto": tax,
        "retencion_irpf_pct": str(data.get("retencion_irpf_pct") or 0),
        "categoria": data.get("categoria") or rules.CATEGORIES.get(e.category, rules.CATEGORIES["otros"]).business_category
        or "otros",
        "deducible_pct": str(e.deductible_pct or 100), "operacion": data.get("operacion") or "nacional",
    }
    if not args["numero"]:
        raise FinanceError("Indica el número de la factura para registrarla en la actividad.")
    if args["categoria"] not in EXPENSE_CATEGORIES:
        args["categoria"] = "otros"
    try:
        result = registrar_factura_recibida(user, args)
    except ToolError as exc:
        raise FinanceError(str(exc)) from exc
    inv = db.session.get(Invoice, result["factura"]["id"])
    if e.document_id and e.document and not e.document.invoice_id:
        e.document.invoice_id = inv.id
    e.invoice_id = inv.id
    db.session.commit()
    return inv


def register_as_rental_expense(e: PersonalExpense, user_id: int, property_id: int, category: str,
                               allocation: str | None = None) -> RentalExpense:
    if e.rental_expense_id:
        raise FinanceError("Este gasto ya está anotado en un inmueble.")
    prop = Property.query.filter_by(id=property_id, user_id=user_id).first()
    if not prop:
        raise FinanceError("El inmueble no existe.")
    cat = rental_rules.CATEGORIES.get(category)
    if not cat:
        raise FinanceError("Categoría de gasto del inmueble no válida.")
    rexp = RentalExpense(user_id=user_id, property_id=prop.id, date=e.date, category=category,
                         amount=money(Decimal(e.amount) * Decimal(e.deductible_pct or 100) / 100),
                         allocation=allocation if allocation in rental_rules.ALLOCATIONS else cat.allocation,
                         description=e.concept[:255], provider_name=e.merchant, provider_nif=e.merchant_nif,
                         document_id=e.document_id)
    db.session.add(rexp)
    db.session.flush()
    e.rental_expense_id = rexp.id
    db.session.commit()
    return rexp


def import_received_invoices(user_id: int, start: date | None = None) -> int:
    """Añade al registro las facturas recibidas que aún no están (una vez, sin duplicar)."""
    linked = {i for (i,) in db.session.query(PersonalExpense.invoice_id)
              .filter(PersonalExpense.user_id == user_id, PersonalExpense.invoice_id.isnot(None))}
    q = Invoice.query.filter(Invoice.user_id == user_id, Invoice.direction == "recibida",
                             Invoice.status != "borrador")
    if start:
        q = q.filter(Invoice.issue_date >= start)
    n = 0
    reverse = {c.business_category: k for k, c in rules.CATEGORIES.items() if c.business_category}
    reverse.update({"seguridad_social": "cuota_autonomos", "suministros": "suministros_hogar"})
    for inv in q:
        if inv.id in linked:
            continue
        pct = Decimal(inv.deductible_pct if inv.deductible else 0)
        e = PersonalExpense(user_id=user_id, date=inv.issue_date, amount=money(inv.total),
                            concept=(inv.concept or f"Factura {inv.number}")[:255], merchant=inv.contact_name,
                            merchant_nif=inv.contact_nif, category=reverse.get(inv.category, "trabajo"),
                            payment_method="transferencia", invoice_id=inv.id,
                            fiscal_status="actividad" if pct > 0 else "no_deducible", deductible_pct=pct,
                            fiscal_reason="Factura recibida registrada en la actividad.", classified_by="usuario",
                            classified_at=datetime.now())
        db.session.add(e)
        n += 1
    db.session.commit()
    return n


def overview(user_id: int, start: date, end: date) -> dict:
    rows = PersonalExpense.query.filter(PersonalExpense.user_id == user_id, PersonalExpense.date >= start,
                                        PersonalExpense.date <= end).all()
    total = sum((Decimal(r.amount) for r in rows), ZERO)
    by_status = {k: ZERO for k in rules.FISCAL_STATUSES}
    count_status = {k: 0 for k in rules.FISCAL_STATUSES}
    by_cat: dict[str, Decimal] = defaultdict(lambda: ZERO)
    by_month: dict[str, dict[str, Decimal]] = defaultdict(lambda: {"deducible": ZERO, "no_deducible": ZERO,
                                                                     "pendiente": ZERO})
    deductible = ZERO
    for r in rows:
        amt = Decimal(r.amount)
        by_status[r.fiscal_status] = by_status.get(r.fiscal_status, ZERO) + amt
        count_status[r.fiscal_status] = count_status.get(r.fiscal_status, 0) + 1
        by_cat[r.category] += amt
        ded = r.deductible_amount
        deductible += ded
        key = f"{r.date.year}-{r.date.month:02d}"
        if r.fiscal_status == "pendiente":
            by_month[key]["pendiente"] += amt
        else:
            by_month[key]["deducible"] += ded
            by_month[key]["no_deducible"] += amt - ded
    months = []
    cur = date(start.year, start.month, 1)
    while cur <= end:
        months.append(f"{cur.year}-{cur.month:02d}")
        cur = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
    n_months = max(len(months), 1)
    cats = sorted(((k, money(v)) for k, v in by_cat.items()), key=lambda kv: kv[1], reverse=True)
    return {
        "total": money(total), "deductible": money(deductible), "non_deductible": money(total - deductible
                                                                                        - by_status["pendiente"]),
        "pending_amount": money(by_status["pendiente"]), "pending_count": count_status["pendiente"],
        "count": len(rows), "monthly_avg": money(total / n_months),
        "by_status": {k: money(v) for k, v in by_status.items()}, "count_status": count_status,
        "by_category": [{"key": k, "label": rules.CATEGORIES.get(k, rules.CATEGORIES["otros"]).label,
                         "value": float(v)} for k, v in cats],
        "months": months,
        "series": {s: [float(money(by_month[m][s])) for m in months] for s in ("deducible", "no_deducible", "pendiente")},
    }
