"""Seguridad Social del autónomo: cuotas previstas y pagadas, tramo y regularización estimada."""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from ..extensions import db
from ..models import Invoice, PersonalExpense, SocialSecurityPayment, SocialSecurityProfile
from ..stats import totals_between
from . import rules
from .rules import money

D = Decimal
ZERO = D("0")
TGSS = "Tesorería General de la Seguridad Social"


def get_profile(user_id: int) -> SocialSecurityProfile:
    p = SocialSecurityProfile.query.filter_by(user_id=user_id).first()
    if not p:
        p = SocialSecurityProfile(user_id=user_id, kind="persona_fisica", flat_rate_months=0, direct_debit=True,
                                  register_as_expense=True, multiple_activity=False)
        db.session.add(p)
        db.session.flush()
    return p


def _active_days(p: SocialSecurityProfile, year: int, month: int) -> tuple[int, int]:
    dim = calendar.monthrange(year, month)[1]
    first, last = date(year, month, 1), date(year, month, dim)
    start = max(first, p.start_date) if p.start_date else first
    end = min(last, p.end_date) if p.end_date else last
    return max((end - start).days + 1, 0), dim


def _in_flat_rate(p: SocialSecurityProfile, year: int, month: int) -> bool:
    if not p.flat_rate_start or not p.flat_rate_months:
        return False
    start_index = p.flat_rate_start.year * 12 + p.flat_rate_start.month - 1
    idx = year * 12 + month - 1
    return start_index <= idx < start_index + int(p.flat_rate_months)


def planned_base(p: SocialSecurityProfile, year: int) -> Decimal:
    yr = rules.year_rules(year)
    if p.chosen_base:
        base = D(p.chosen_base)
    elif p.expected_monthly_income is not None:
        base = rules.tramo_for(D(p.expected_monthly_income), year).min_base
    else:
        base = yr.table[0][1]
    if p.kind in {"societario", "familiar"}:
        base = max(base, yr.corporate_min_base)
    return min(max(base, yr.table[0][1]), yr.max_base)


def generate_year(user_id: int, year: int) -> int:
    """Crea o actualiza las cuotas previstas del año (no toca las pagadas)."""
    p = get_profile(user_id)
    if not p.start_date:
        return 0
    yr = rules.year_rules(year)
    existing = {(x.month): x for x in SocialSecurityPayment.query.filter_by(user_id=user_id, year=year, kind="cuota")}
    n = 0
    for month in range(1, 13):
        days, dim = _active_days(p, year, month)
        cur = existing.get(month)
        if days <= 0:
            if cur and cur.status == "prevista":
                db.session.delete(cur)
            continue
        if cur and cur.status != "prevista":
            continue
        base = planned_base(p, year)
        if _in_flat_rate(p, year, month):
            amount = money(yr.flat_rate * days / dim)
            desc = "Cuota de autónomos con tarifa plana"
        else:
            amount = money(rules.monthly_fee(base, year) * days / dim)
            desc = "Cuota de autónomos"
        if days < dim:
            desc += f" ({days} de {dim} días)"
        if not cur:
            cur = SocialSecurityPayment(user_id=user_id, year=year, month=month, kind="cuota", status="prevista")
            db.session.add(cur)
            n += 1
        cur.base, cur.rate, cur.amount = base, yr.rate, amount
        cur.due_date = rules.last_business_day(year, month)
        cur.description = desc
    db.session.commit()
    return n


def _find_existing_invoice(user_id: int, pay: SocialSecurityPayment) -> Invoice | None:
    start = date(pay.year, pay.month, 1)
    end = date(pay.year, pay.month, calendar.monthrange(pay.year, pay.month)[1])
    for inv in Invoice.query.filter(Invoice.user_id == user_id, Invoice.direction == "recibida",
                                    Invoice.category == "seguridad_social", Invoice.issue_date >= start,
                                    Invoice.issue_date <= end):
        if abs(D(inv.total) - D(pay.amount)) <= D("0.05"):
            return inv
    return None


def mark_paid(user, pay: SocialSecurityPayment, paid_date: date | None = None, amount: Decimal | None = None,
              document_id: int | None = None) -> SocialSecurityPayment:
    """Marca una cuota como pagada y, si el perfil lo indica, la registra como gasto de la actividad
    (factura recibida sin IVA, categoría «Cuota de autónomos», concepto AEAT G45) y en «Mis gastos»."""
    from ..mcp.tools import ToolError, registrar_factura_recibida  # import diferido: evita ciclos

    p = get_profile(user.id)
    pay.status = "pagada"
    pay.paid_date = paid_date or pay.due_date
    if amount is not None:
        pay.amount = money(amount)
    if document_id:
        pay.document_id = document_id
    if pay.kind in {"cuota", "regularizacion", "recargo"} and p.register_as_expense and not pay.invoice_id:
        inv = _find_existing_invoice(user.id, pay)
        if not inv:
            label = {"cuota": "Cuota", "regularizacion": "Regularización", "recargo": "Recargo"}[pay.kind]
            try:
                res = registrar_factura_recibida(user, {
                    "proveedor_nombre": TGSS, "numero": f"RETA-{pay.year}-{pay.month:02d}" + (
                        "" if pay.kind == "cuota" else f"-{pay.kind[:3].upper()}{pay.id or ''}"),
                    "fecha": pay.paid_date.isoformat(), "concepto": f"{label} RETA {pay.month:02d}/{pay.year}",
                    "base_imponible": str(pay.amount), "tipo_iva": "0", "categoria": "seguridad_social",
                    "operacion": "nacional",
                    "deducible_pct": "0" if pay.kind == "recargo" else "100"})
                inv = db.session.get(Invoice, res["factura"]["id"])
            except ToolError:
                inv = None
        if inv:
            pay.invoice_id = inv.id
            if pay.document_id:
                from ..models import Document
                doc = db.session.get(Document, pay.document_id)
                if doc and not doc.invoice_id:
                    doc.invoice_id = inv.id
    if not pay.personal_expense_id:
        e = PersonalExpense(
            user_id=user.id, date=pay.paid_date, amount=pay.amount, concept=pay.description or "Cuota de autónomos",
            merchant=TGSS, category="cuota_autonomos", payment_method="domiciliacion" if p.direct_debit else "otro",
            fiscal_status="no_deducible" if pay.kind == "recargo" else "actividad",
            deductible_pct=D("0") if pay.kind == "recargo" else D("100"),
            fiscal_reason=("Los recargos por pago fuera de plazo no son deducibles." if pay.kind == "recargo" else
                           "La cuota del RETA es gasto deducible de la actividad (art. 30.2.1.ª LIRPF)."),
            classified_by="usuario", classified_at=datetime.now(), invoice_id=pay.invoice_id,
            document_id=pay.document_id)
        db.session.add(e)
        db.session.flush()
        pay.personal_expense_id = e.id
    db.session.commit()
    return pay


def mark_overdue_paid(user) -> int:
    today = date.today()
    n = 0
    for pay in SocialSecurityPayment.query.filter(SocialSecurityPayment.user_id == user.id,
                                                  SocialSecurityPayment.status == "prevista",
                                                  SocialSecurityPayment.kind == "cuota",
                                                  SocialSecurityPayment.due_date <= today).order_by(
            SocialSecurityPayment.due_date):
        mark_paid(user, pay)
        n += 1
    return n


@dataclass
class Regularization:
    year: int
    months_considered: int
    projected: bool
    net_activity: Decimal
    fees_paid: Decimal
    computable_year: Decimal
    computable_month: Decimal
    tramo: rules.Tramo
    avg_base: Decimal
    difference: Decimal          # >0 a pagar; <0 a devolver
    flat_rate_months: int
    notes: list[str] = field(default_factory=list)

    @property
    def kind(self) -> str:
        if self.difference > 0:
            return "pagar"
        if self.difference < 0:
            return "devolver"
        return "ninguna"


def estimate_regularization(user_id: int, year: int, today: date | None = None) -> Regularization | None:
    today = today or date.today()
    p = get_profile(user_id)
    pays = [x for x in SocialSecurityPayment.query.filter_by(user_id=user_id, year=year, kind="cuota")]
    if not p.start_date or not pays:
        return None
    end = min(date(year, 12, 31), today)
    if end < date(year, 1, 1):
        return None
    totals = totals_between(user_id, date(year, 1, 1), end)
    fees = sum((D(x.amount) for x in pays if x.status == "pagada"), ZERO)
    # Las cuotas pagadas ya están dentro de los gastos si se registraron como factura recibida:
    fees_in_expenses = sum((D(x.amount) for x in pays if x.status == "pagada" and x.invoice_id), ZERO)
    net = D(totals["profit"])
    months_active = [m for m in range(1, 13) if _active_days(p, year, m)[0] > 0]
    elapsed = [m for m in months_active if date(year, m, 1) <= end]
    projected = year == today.year and today.month < 12
    notes = []
    if projected and elapsed:
        factor = D(len(months_active)) / D(len(elapsed))
        net, fees = net * factor, fees * factor
        fees_in_expenses *= factor
        notes.append(f"Proyección: rendimiento de {len(elapsed)} mes(es) extrapolado a {len(months_active)}.")
    computable = rules.computable_income(net, fees_in_expenses, p.kind)
    months = max(len(months_active), 1)
    monthly = money(computable / months)
    tramo = rules.tramo_for(monthly, year)
    rate = rules.year_rules(year).rate
    diff = ZERO
    flat = 0
    bases = []
    for x in pays:
        if _in_flat_rate(p, year, x.month):
            flat += 1
            continue
        days, dim = _active_days(p, year, x.month)
        base = D(x.base or 0)
        bases.append(base)
        lo, hi = tramo.min_base, tramo.max_base
        if p.kind in {"societario", "familiar"}:
            lo = max(lo, rules.year_rules(year).corporate_min_base)
        if base < lo:
            diff += (lo - base) * rate / 100 * days / dim
        elif base > hi:
            diff -= (base - hi) * rate / 100 * days / dim
    if flat:
        notes.append(f"{flat} mes(es) con tarifa plana no se incluyen en la estimación.")
    if fees_in_expenses < fees:
        notes.append("Algunas cuotas pagadas no están registradas como gasto de la actividad: el rendimiento puede "
                     "estar sobrestimado.")
    if not rules.year_rules(year).official:
        notes.append(f"No hay orden de cotización publicada para {year}: se usan las tablas del último año.")
    return Regularization(year=year, months_considered=months, projected=projected, net_activity=money(net),
                          fees_paid=money(fees), computable_year=computable, computable_month=monthly, tramo=tramo,
                          avg_base=money(sum(bases, ZERO) / len(bases)) if bases else ZERO,
                          difference=money(diff), flat_rate_months=flat, notes=notes)


def upcoming(user_id: int, today: date | None = None, limit: int = 3) -> list[SocialSecurityPayment]:
    today = today or date.today()
    return (SocialSecurityPayment.query.filter(SocialSecurityPayment.user_id == user_id,
                                               SocialSecurityPayment.status == "prevista",
                                               SocialSecurityPayment.due_date >= today)
            .order_by(SocialSecurityPayment.due_date).limit(limit).all())


def events_between(user_id: int, start: date, end: date) -> list[dict]:
    """Eventos de la Seguridad Social para el calendario (cargos de cuota y fin de plazo de cambio de base)."""
    out = []
    for pay in SocialSecurityPayment.query.filter(SocialSecurityPayment.user_id == user_id,
                                                  SocialSecurityPayment.due_date >= start,
                                                  SocialSecurityPayment.due_date <= end):
        out.append({"date": pay.due_date, "title": f"Cuota autónomos {pay.month:02d}/{pay.year}",
                    "detail": f"{pay.amount} €", "status": pay.status, "kind": "cuota"})
    p = SocialSecurityProfile.query.filter_by(user_id=user_id).first()
    if p and p.start_date:
        for y in range(start.year, end.year + 1):
            for first, last, effect in rules.BASE_CHANGE_WINDOWS:
                d = date(y, last, calendar.monthrange(y, last)[1])
                if start <= d <= end:
                    eff = date(y + (1 if effect == 1 else 0), effect, 1)
                    out.append({"date": d, "title": "Último día para cambiar la base de cotización",
                                "detail": f"Efectos desde el {eff:%d/%m/%Y}", "status": "info", "kind": "base"})
    return sorted(out, key=lambda e: e["date"])
