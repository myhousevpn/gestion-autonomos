"""Aggregations shared by Inicio, Dashboards and the MCP server."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from .models import EXPENSE_CATEGORIES, INCOME_CATEGORIES, Invoice, money

ZERO = Decimal("0")


def base_query(user_id: int, start: date | None = None, end: date | None = None, direction: str | None = None,
               contact_id: int | None = None, category: str | None = None, status: str | None = None,
               operation_kind: str | None = None):
    q = Invoice.query.filter(Invoice.user_id == user_id)
    # Only "real" invoices count: issued (not drafts/cancelled) and received.
    q = q.filter(Invoice.status.notin_(["borrador", "anulada"]))
    if start:
        q = q.filter(Invoice.issue_date >= start)
    if end:
        q = q.filter(Invoice.issue_date <= end)
    if direction in {"emitida", "recibida"}:
        q = q.filter(Invoice.direction == direction)
    if contact_id:
        q = q.filter(Invoice.contact_id == contact_id)
    if category:
        q = q.filter(Invoice.category == category)
    if status:
        q = q.filter(Invoice.status == status)
    if operation_kind:
        q = q.filter(Invoice.operation_kind == operation_kind)
    return q


def totals_between(user_id: int, start: date, end: date) -> dict:
    income = expenses = vat_out = vat_in = irpf_retained = ZERO
    for inv in base_query(user_id, start, end).all():
        if inv.direction == "emitida":
            income += Decimal(inv.base_total)
            vat_out += Decimal(inv.vat_total)
            irpf_retained += Decimal(inv.irpf_total)
        else:
            expenses += inv.deductible_base if inv.deductible else ZERO
            vat_in += inv.deductible_vat
    return {"income": money(income), "expenses": money(expenses), "profit": money(income - expenses),
            "vat_out": money(vat_out), "vat_in": money(vat_in), "vat_balance": money(vat_out - vat_in),
            "irpf_retained": money(irpf_retained)}


def _bucket(d: date, granularity: str) -> str:
    if granularity == "day":
        return d.isoformat()
    if granularity == "quarter":
        return f"{d.year}-T{(d.month - 1) // 3 + 1}"
    if granularity == "year":
        return str(d.year)
    return f"{d.year}-{d.month:02d}"


def _buckets_range(start: date, end: date, granularity: str) -> list[str]:
    out = []
    cur = start
    while cur <= end:
        b = _bucket(cur, granularity)
        if b not in out:
            out.append(b)
        if granularity == "day":
            cur = date.fromordinal(cur.toordinal() + 1)
        else:
            cur = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
    return out


def dashboard_data(user_id: int, start: date, end: date, *, direction=None, contact_id=None, category=None,
                   status=None, operation_kind=None, granularity: str = "month") -> dict:
    invoices = base_query(user_id, start, end, direction, contact_id, category, status, operation_kind) \
        .order_by(Invoice.issue_date).all()
    buckets = _buckets_range(start, end, granularity) if (end - start).days <= 3700 else []
    income = defaultdict(lambda: ZERO)
    expense = defaultdict(lambda: ZERO)
    by_cat_exp = defaultdict(lambda: ZERO)
    by_cat_inc = defaultdict(lambda: ZERO)
    by_client = defaultdict(lambda: ZERO)
    by_supplier = defaultdict(lambda: ZERO)
    vat_out = vat_in = ZERO
    for inv in invoices:
        b = _bucket(inv.issue_date, granularity)
        if b not in buckets:
            buckets.append(b)
        if inv.direction == "emitida":
            income[b] += Decimal(inv.base_total)
            by_cat_inc[inv.category or "otros_ingresos"] += Decimal(inv.base_total)
            by_client[inv.contact_name or "—"] += Decimal(inv.base_total)
            vat_out += Decimal(inv.vat_total)
        else:
            amount = Decimal(inv.base_total)
            expense[b] += amount
            by_cat_exp[inv.category or "otros"] += amount
            by_supplier[inv.contact_name or "—"] += amount
            vat_in += inv.deductible_vat
    buckets.sort()
    total_inc = sum(income.values(), ZERO)
    total_exp = sum(expense.values(), ZERO)

    def top(d, n=8):
        return [{"label": k, "value": float(money(v))} for k, v in sorted(d.items(), key=lambda kv: -kv[1])[:n]]

    return {
        "labels": buckets,
        "income": [float(money(income[b])) for b in buckets],
        "expense": [float(money(expense[b])) for b in buckets],
        "profit": [float(money(income[b] - expense[b])) for b in buckets],
        "kpis": {"income": float(money(total_inc)), "expense": float(money(total_exp)),
                 "profit": float(money(total_inc - total_exp)),
                 "margin": float(round((total_inc - total_exp) / total_inc * 100, 1)) if total_inc else 0.0,
                 "vat_balance": float(money(vat_out - vat_in)), "count": len(invoices)},
        "expense_by_category": [{"label": EXPENSE_CATEGORIES.get(x["label"], x["label"]), "key": x["label"],
                                 "value": x["value"]} for x in top(by_cat_exp, 12)],
        "income_by_category": [{"label": INCOME_CATEGORIES.get(x["label"], x["label"]), "key": x["label"],
                                "value": x["value"]} for x in top(by_cat_inc, 12)],
        "top_clients": top(by_client),
        "top_suppliers": top(by_supplier),
    }
