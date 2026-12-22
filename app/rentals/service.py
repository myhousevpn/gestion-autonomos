"""Inquilinos, histórico de rentas e historial de cada inmueble (lo comparten la web y el MCP)."""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from decimal import Decimal

from ..extensions import db
from ..models import Lease, LeaseRent, Property, RentalIncome, TaxProfile, Tenant, money
from ..utils import parse_amount, parse_date, parse_decimal

RENT_REASONS = {
    "ipc": "Actualización anual por IPC",
    "irav": "Actualización anual por el índice de referencia del INE (IRAV)",
    "acuerdo": "Acuerdo con el inquilino",
    "mejoras": "Subida por obras de mejora",
    "rebaja": "Rebaja de la renta",
    "otro": "Otro motivo",
}


class RentalError(ValueError):
    """Error que se enseña tal cual al usuario."""


# ---------------------------------------------------------------------------
# Inquilinos
# ---------------------------------------------------------------------------
def tenants_of(user_id: int) -> list[Tenant]:
    return Tenant.query.filter_by(user_id=user_id).order_by(Tenant.name, Tenant.id).all()


def own_tenant(user_id: int, tid) -> Tenant | None:
    try:
        return Tenant.query.filter_by(id=int(tid), user_id=user_id).first()
    except (TypeError, ValueError):
        return None


def resolve_tenant(user_id: int, name: str, nif: str | None) -> Tenant:
    """La ficha del inquilino con ese NIF (o, sin NIF, con ese mismo nombre); si no existe, la crea."""
    with db.session.no_autoflush:
        found = None
        if nif:
            found = Tenant.query.filter_by(user_id=user_id, nif=nif).first()
        if found is None:
            same = [t for t in Tenant.query.filter_by(user_id=user_id)
                    if t.name.casefold() == name.casefold() and (not nif or not t.nif)]
            found = same[0] if len(same) == 1 else None
        if found is None:
            found = Tenant(user_id=user_id, name=name, nif=nif)
            db.session.add(found)
        elif nif and not found.nif:
            found.nif = nif
    return found


def assign_tenant(lz: Lease, chosen: Tenant | None) -> None:
    """Enlaza el contrato con la ficha de su inquilino. Al corregir el nombre o el NIF en el contrato, se corrige la
    ficha: el inquilino de un contrato no cambia (otro inquilino es otro contrato)."""
    current = lz.tenant
    if chosen is not None:
        if lz.tenant_nif and not chosen.nif:
            chosen.nif = lz.tenant_nif
        lz.tenant = chosen
        return
    nif = lz.tenant_nif
    if current is not None and (not nif or not current.nif or nif == current.nif):
        with db.session.no_autoflush:
            other = Tenant.query.filter(Tenant.user_id == lz.user_id, Tenant.nif == nif,
                                        Tenant.id != current.id).first() if nif else None
        if other is None:
            current.nif = nif or current.nif
            if current.name != lz.tenant_name:
                current.name = lz.tenant_name
                for sibling in current.leases:
                    sibling.tenant_name = lz.tenant_name
            return
    lz.tenant = resolve_tenant(lz.user_id, lz.tenant_name, nif)


def fill_tenant(t: Tenant, form) -> list[str]:
    """Rellena la ficha con un formulario completo. Devuelve los errores."""
    from .routes import _check_nif

    errors: list[str] = []
    old = (t.name, t.nif)
    t.name = (form.get("name") or "").strip()[:200]
    if not t.name:
        errors.append("Indica el nombre del inquilino.")
    t.nif = _check_nif(form.get("nif"), "NIF del inquilino", errors)
    if t.nif and len(t.nif) > 30:
        errors.append("El NIF del inquilino es demasiado largo.")
    with db.session.no_autoflush:
        if t.nif and any(o is not t for o in Tenant.query.filter_by(user_id=t.user_id, nif=t.nif)):
            errors.append(f"Ya tienes un inquilino con el NIF {t.nif}.")
    t.email = (form.get("email") or "").strip()[:255] or None
    if t.email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", t.email):
        errors.append("El e-mail no es válido.")
    t.phone = (form.get("phone") or "").strip()[:30] or None
    t.address = (form.get("address") or "").strip()[:255] or None
    t.iban = (form.get("iban") or "").replace(" ", "").upper()[:40] or None
    t.notes = (form.get("notes") or "").strip() or None
    raw = form.get("birth_date")
    t.birth_date = parse_date(raw)
    if raw and (not t.birth_date or t.birth_date > date.today()):
        errors.append("La fecha de nacimiento no es válida.")
    if not errors and t.id:
        for lz in t.leases:  # corregir un nombre o un NIF corrige también los contratos que lo copiaron
            if lz.tenant_name == old[0]:
                lz.tenant_name = t.name
            if lz.tenant_nif == old[1]:
                lz.tenant_nif = t.nif
    return errors


def delete_tenant(t: Tenant) -> None:
    if t.leases:
        raise RentalError("Este inquilino tiene contratos: forman parte del histórico y de tu declaración de la Renta. "
                          "Elimina antes sus contratos si los creaste por error.")
    db.session.delete(t)


# ---------------------------------------------------------------------------
# Histórico de la renta de un contrato
# ---------------------------------------------------------------------------
def days_in_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def month_rent(lz: Lease, year: int, month: int) -> tuple[Decimal, date, int]:
    """(importe, primer día, días) de la mensualidad, por días y con la renta vigente cada día."""
    total_days = days_in_month(year, month)
    first, last = date(year, month, 1), date(year, month, total_days)
    start, end = max(first, lz.start_date), min(last, lz.end_date or last)
    days = (end - start).days + 1
    if days <= 0:
        return Decimal("0"), start, 0
    amount = sum((lz.rent_on(start + timedelta(days=n)) for n in range(days)), Decimal(0)) / total_days
    return money(amount), start, days


def rent_history(lz: Lease) -> list[dict]:
    """Tramos de renta del contrato, del más antiguo al más reciente."""
    steps = [{"id": None, "from": lz.start_date, "rent": Decimal(lz.monthly_rent or 0), "reason": "Renta inicial",
              "reason_key": "inicial", "notes": None}]
    for r in sorted(lz.rents, key=lambda x: x.effective_date):
        steps.append({"id": r.id, "from": r.effective_date, "rent": Decimal(r.monthly_rent),
                      "reason": RENT_REASONS.get(r.reason, r.reason), "reason_key": r.reason, "notes": r.notes})
    today = date.today()
    for n, s in enumerate(steps):
        nxt = steps[n + 1]["from"] - timedelta(days=1) if n + 1 < len(steps) else None
        s["to"] = nxt or lz.end_date
        prev = steps[n - 1]["rent"] if n else None
        s["change"] = ((s["rent"] - prev) / prev * 100).quantize(Decimal("0.01")) if prev else None
        s["current"] = s["from"] <= today and (s["to"] is None or s["to"] >= today)
    return steps


def update_rent(lz: Lease, effective, *, amount=None, pct=None, reason: str = "acuerdo", notes=None,
                recalc: bool = False) -> tuple[LeaseRent, int, int]:
    """Registra un cambio de renta desde una fecha (importe nuevo o porcentaje sobre la renta vigente).

    Devuelve (actualización, mensualidades recalculadas, mensualidades que siguen con la renta anterior)."""
    day = effective if isinstance(effective, date) else parse_date(effective)
    if not day:
        raise RentalError("Indica desde qué fecha se aplica la nueva renta.")
    if day <= lz.start_date:
        raise RentalError(f"El contrato empieza el {lz.start_date:%d/%m/%Y}: para cambiar la renta inicial, edita el "
                          "contrato.")
    if lz.end_date and day > lz.end_date:
        raise RentalError(f"El contrato terminó el {lz.end_date:%d/%m/%Y}.")
    if reason not in RENT_REASONS:
        raise RentalError("Motivo no válido. Opciones: " + ", ".join(RENT_REASONS) + ".")
    has_amount, has_pct = amount not in (None, ""), pct not in (None, "")
    if has_amount == has_pct:
        raise RentalError("Indica la nueva renta mensual o el porcentaje de variación (solo uno de los dos).")
    if has_pct:
        p = parse_decimal(pct, None)
        base = lz.rent_on(day - timedelta(days=1))
        if p is None or not Decimal("-100") < p <= Decimal("100") or p == 0:
            raise RentalError("El porcentaje debe estar entre −100 y 100 y no puede ser 0.")
        if base <= 0:
            raise RentalError("El contrato no tiene renta sobre la que aplicar el porcentaje: indica el importe.")
        value = money(base * (100 + p) / 100)
    else:
        value = parse_amount(amount)
        if value is None or value <= 0:
            raise RentalError("La nueva renta debe ser mayor que 0.")
        value = money(value)
    affected = _generated_from(lz, day)
    row = next((r for r in lz.rents if r.effective_date == day), None)
    if row is None:
        row = LeaseRent(user_id=lz.user_id, effective_date=day)
        lz.rents.append(row)
    row.monthly_rent, row.reason, row.notes = value, reason, (notes or "").strip()[:255] or None
    done, pending = _apply_new_rent(lz, affected, recalc)
    db.session.flush()
    return row, done, pending


def delete_rent(row: LeaseRent, recalc: bool = False) -> tuple[int, int]:
    lz = row.lease
    affected = _generated_from(lz, row.effective_date)
    lz.rents.remove(row)
    db.session.flush()
    return _apply_new_rent(lz, affected, recalc)


def _generated_from(lz: Lease, day: date) -> list[RentalIncome]:
    """Mensualidades creadas por la app desde el mes de ``day`` y sin retocar (su importe es el calculado)."""
    out = []
    for i in lz.property.incomes:
        if i.lease_id == lz.id and i.concept == "renta" and (i.date.year, i.date.month) >= (day.year, day.month) \
                and Decimal(i.amount) == month_rent(lz, i.date.year, i.date.month)[0]:
            out.append(i)
    return out


def _apply_new_rent(lz: Lease, incomes: list[RentalIncome], recalc: bool) -> tuple[int, int]:
    done = pending = 0
    for i in incomes:
        amount = month_rent(lz, i.date.year, i.date.month)[0]
        if amount == Decimal(i.amount):
            continue
        if recalc:
            i.amount = amount
            i.withholding = money(amount * Decimal(lz.withholding_rate or 0) / 100)
            done += 1
        else:
            pending += 1
    return done, pending


# ---------------------------------------------------------------------------
# Historial de un inmueble y de un inquilino
# ---------------------------------------------------------------------------
def _lease_entry(lz: Lease) -> dict:
    received = sum((Decimal(i.amount) for i in lz.property.incomes if i.lease_id == lz.id and i.collected), Decimal(0))
    unpaid = sum((Decimal(i.amount) for i in lz.property.incomes if i.lease_id == lz.id and not i.collected), Decimal(0))
    today = date.today()
    status = "futuro" if lz.start_date > today else "terminado" if lz.end_date and lz.end_date < today else "vigente"
    return {"lease": lz, "history": rent_history(lz), "received": money(received), "unpaid": money(unpaid),
            "status": status, "current": lz.current_rent}


def property_history(prop: Property) -> dict:
    """Inquilinos que ha tenido el inmueble con sus precios, y los periodos vacíos entre contratos."""
    leases = sorted(prop.leases, key=lambda x: (x.start_date, x.id or 0))
    gaps, overlaps = [], []
    until = None
    open_ended = False
    for n, lz in enumerate(leases):
        if n and not open_ended and until and lz.start_date > until + timedelta(days=1):
            gaps.append({"from": until + timedelta(days=1), "to": lz.start_date - timedelta(days=1),
                         "days": (lz.start_date - until).days - 1})
        if n and (open_ended or (until and lz.start_date <= until)):
            overlaps.append(lz)
        if lz.end_date is None:
            open_ended = True
        else:
            until = max(until, lz.end_date) if until else lz.end_date
    if until and not open_ended and until < date.today() and not prop.sale_date:
        gaps.append({"from": until + timedelta(days=1), "to": None, "days": (date.today() - until).days})
    return {"entries": [_lease_entry(lz) for lz in reversed(leases)], "gaps": gaps, "overlaps": overlaps}


def tenant_history(t: Tenant) -> list[dict]:
    return [_lease_entry(lz) for lz in sorted(t.leases, key=lambda x: x.start_date, reverse=True)]


def tax_regime(user_id: int) -> str:
    """Cómo tributan los alquileres de este titular: «empresa» (Impuesto sobre Sociedades), «atribucion» (se reparten
    entre los comuneros) o «persona» (capital inmobiliario de su Renta)."""
    p = TaxProfile.query.filter_by(user_id=user_id).first()
    if p and p.is_empresa:
        return "empresa"
    return "atribucion" if p and p.is_atribucion else "persona"
