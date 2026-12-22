"""Motor contable: asientos (manuales, plantillas y automáticos), ejercicios y operaciones de cierre.

Reglas:
* Cada asiento cuadra (suma del Debe = suma del Haber), tiene al menos dos apuntes y solo usa cuentas de 3 o más
  dígitos del PGC de pymes o subcuentas del usuario.
* Los asientos automáticos (facturas, cobros y pagos, pagos de impuestos presentados) se regeneran desde su origen
  con ``sync``: no se editan a mano. Si la factura cambia, el asiento cambia.
* Un ejercicio cerrado no admite cambios: hay que reabrirlo (se borran regularización, cierre y apertura).

Criterios contables (PGC de pymes, 5.ª parte, definiciones y relaciones contables):
* Factura emitida: 430 (total a cobrar) y 473 (retención soportada) al Debe; 70x/75x (base) y 477 (IVA y recargo
  repercutidos) al Haber.
* Factura recibida: 6xx (o 2xx si es inmovilizado) y 472 (IVA deducible) al Debe; 400/410/523 (total a pagar) y
  4751 (retención practicada) al Haber. El IVA no deducible es más gasto. En inversión del sujeto pasivo y
  adquisiciones intracomunitarias el IVA se autorrepercute (472 al Debe y 477 al Haber).
* Empresario individual: la parte no afecta a la actividad va a la 550 (titular de la explotación), igual que los
  pagos de su IRPF (130, 131, 100) y las retiradas de fondos.
"""
from __future__ import annotations

import json
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import selectinload

from ..extensions import db
from ..models import (AccountingYear, Contact, Invoice, JournalEntry, JournalLine, LedgerAccount, TaxFiling, utcnow,
                      TaxProfile, money)
from ..utils import fmt_eur
from . import pgc

ZERO = Decimal("0.00")
D = Decimal


class AccountingError(ValueError):
    """Error de validación que se muestra al usuario (web) o al asistente (MCP)."""


# ---------------------------------------------------------------------------
# Cuentas
# ---------------------------------------------------------------------------
def custom_accounts(user_id: int) -> dict[str, str]:
    return {a.code: a.name for a in LedgerAccount.query.filter_by(user_id=user_id).all()}


def account_name(user_id: int, code: str, custom: dict | None = None) -> str:
    return pgc.name_of(code, custom if custom is not None else custom_accounts(user_id)) or "Cuenta sin nombre"


def validate_account(user_id: int, code, custom: dict | None = None) -> str:
    code = pgc.normalize(code)
    if not code:
        raise AccountingError("Falta la cuenta en algún apunte.")
    if not pgc.is_postable(code):
        raise AccountingError(f"La cuenta {code} es un grupo o subgrupo: usa una cuenta de 3 dígitos o más "
                              f"(p. ej. {code}0 o {code}00).")
    if len(code) > 12:
        raise AccountingError(f"La cuenta {code} es demasiado larga (máximo 12 dígitos).")
    custom = custom if custom is not None else custom_accounts(user_id)
    if code in pgc.ACCOUNTS or code in custom:
        return code
    if pgc.parent_known(code):
        return code  # subcuenta de una cuenta del PGC: se admite y se nombra como su madre
    raise AccountingError(f"La cuenta {code} no existe en el PGC de pymes. Crea primero la subcuenta en el plan de "
                          "cuentas o usa una cuenta del plan.")


def save_account(user_id: int, code, name: str, contact_id: int | None = None) -> LedgerAccount:
    code = pgc.normalize(code)
    name = (name or "").strip()[:120]
    if len(code) < 4:
        raise AccountingError("Una subcuenta tiene al menos 4 dígitos y empieza por una cuenta del PGC "
                              "(p. ej. 5720001 para un segundo banco o 43000012 para un cliente).")
    if len(code) > 12:
        raise AccountingError("Máximo 12 dígitos.")
    if not pgc.parent_known(code):
        raise AccountingError(f"{code} no empieza por ninguna cuenta del PGC de pymes.")
    if not name:
        raise AccountingError("Ponle un nombre a la subcuenta.")
    acc = LedgerAccount.query.filter_by(user_id=user_id, code=code).first()
    if not acc:
        acc = LedgerAccount(user_id=user_id, code=code, name=name, contact_id=contact_id)
        db.session.add(acc)
    else:
        acc.name = name
        if contact_id:
            acc.contact_id = contact_id
    return acc


def delete_account(user_id: int, code) -> None:
    code = pgc.normalize(code)
    acc = LedgerAccount.query.filter_by(user_id=user_id, code=code).first()
    if not acc:
        raise AccountingError("Solo se pueden borrar las subcuentas que has creado tú.")
    used = (db.session.query(JournalLine.id).join(JournalEntry)
            .filter(JournalEntry.user_id == user_id, JournalLine.account == code).first())
    if used:
        raise AccountingError("La subcuenta tiene apuntes: no se puede borrar.")
    db.session.delete(acc)


# Durante una sincronización se consultan miles de veces las mismas dos cosas (¿está cerrado el ejercicio?, ¿existe
# la subcuenta de este contacto?). Se cargan una vez al empezar y se consultan en memoria: con 400 facturas, las
# pantallas de contabilidad pasaban de 1.300 consultas. Solo vale mientras dura sync() (ContextVar por petición).
_SYNC_CACHE: ContextVar[dict | None] = ContextVar("accounting_sync_cache", default=None)


def _sync_cache(user_id: int) -> dict | None:
    cache = _SYNC_CACHE.get()
    return cache if cache is not None and cache["user_id"] == user_id else None


def contact_account(user_id: int, base: str, contact: Contact | None, name_hint: str | None = None) -> str:
    """Subcuenta del cliente o proveedor (p. ej. 43000012) o la cuenta general si no hay contacto."""
    if not contact:
        return base
    code = f"{base}{contact.id:05d}"
    cache = _sync_cache(user_id)
    acc = cache["accounts"].get(code) if cache else LedgerAccount.query.filter_by(user_id=user_id, code=code).first()
    name = (contact.name or name_hint or "Contacto")[:120]
    if not acc:
        acc = LedgerAccount(user_id=user_id, code=code, name=name, contact_id=contact.id)
        db.session.add(acc)
        if cache:
            cache["accounts"][code] = acc
    elif acc.name != name:
        acc.name = name
    return code


# ---------------------------------------------------------------------------
# Ejercicios
# ---------------------------------------------------------------------------
def year_row(user_id: int, year: int) -> AccountingYear:
    row = AccountingYear.query.filter_by(user_id=user_id, year=year).first()
    if not row:
        row = AccountingYear(user_id=user_id, year=year, status="abierto")
        db.session.add(row)
        db.session.flush()
    return row


def is_closed(user_id: int, year: int) -> bool:
    cache = _sync_cache(user_id)
    if cache:
        return year in cache["closed"]
    row = AccountingYear.query.filter_by(user_id=user_id, year=year).first()
    return bool(row and row.status == "cerrado")


def ensure_open(user_id: int, year: int) -> None:
    if is_closed(user_id, year):
        raise AccountingError(f"El ejercicio {year} está cerrado. Reábrelo en Contabilidad → Cierre si necesitas "
                              "cambiarlo.")


def years_with_data(user_id: int) -> list[int]:
    ys = {y for (y,) in db.session.query(JournalEntry.year).filter_by(user_id=user_id).distinct()}
    ys |= {y for (y,) in db.session.query(Invoice.year).filter(Invoice.user_id == user_id,
                                                                Invoice.year.isnot(None)).distinct()}
    ys.add(date.today().year)
    return sorted(ys, reverse=True)


# ---------------------------------------------------------------------------
# Asientos
# ---------------------------------------------------------------------------
@dataclass
class Line:
    account: str
    debit: Decimal = ZERO
    credit: Decimal = ZERO
    description: str = ""
    nondeductible: bool = False


def _clean_lines(user_id: int, raw_lines, custom=None) -> list[Line]:
    custom = custom if custom is not None else custom_accounts(user_id)
    out: list[Line] = []
    for n, raw in enumerate(raw_lines, start=1):
        if isinstance(raw, Line):
            ln = raw
        else:
            ln = Line(account=raw.get("account") or raw.get("cuenta") or "",
                      debit=D(str(raw.get("debit", raw.get("debe")) or 0)),
                      credit=D(str(raw.get("credit", raw.get("haber")) or 0)),
                      description=(raw.get("description") or raw.get("descripcion") or "")[:255],
                      nondeductible=bool(raw.get("nondeductible", raw.get("no_deducible", False))))
        debit, credit = money(ln.debit), money(ln.credit)
        if debit == 0 and credit == 0 and not ln.account:
            continue  # fila vacía del formulario
        # Importes negativos: se pasan al otro lado (abonos, rectificativas)
        if debit < 0:
            credit, debit = credit - debit, ZERO
        if credit < 0:
            debit, credit = debit - credit, ZERO
        net = debit - credit
        if net == 0:
            if debit == 0:
                continue
            raise AccountingError(f"El apunte {n} tiene el mismo importe en el Debe y en el Haber.")
        debit, credit = (net, ZERO) if net > 0 else (ZERO, -net)
        code = validate_account(user_id, ln.account, custom)
        out.append(Line(code, debit, credit, ln.description, ln.nondeductible))
    if len(out) < 2:
        raise AccountingError("Un asiento necesita al menos dos apuntes (una cuenta al Debe y otra al Haber).")
    td = sum((ln.debit for ln in out), ZERO)
    tc = sum((ln.credit for ln in out), ZERO)
    if td != tc:
        raise AccountingError(f"El asiento no cuadra: Debe {fmt_eur(td)} y Haber {fmt_eur(tc)} (diferencia "
                              f"{fmt_eur(abs(td - tc))}).")
    return out


def post(user_id: int, when: date, concept: str, lines, kind: str = "manual", source: str | None = None,
         document_ref: str | None = None, entry: JournalEntry | None = None, check_closed: bool = True) -> JournalEntry:
    """Crea (o reescribe, si se pasa ``entry``) un asiento validado."""
    if not isinstance(when, date):
        raise AccountingError("Fecha no válida.")
    concept = (concept or "").strip()[:255]
    if not concept:
        raise AccountingError("Escribe un concepto (qué ha pasado).")
    if check_closed:
        ensure_open(user_id, when.year)
        if entry is not None and entry.year != when.year:
            ensure_open(user_id, entry.year)
    clean = _clean_lines(user_id, lines)
    if entry is None:
        entry = JournalEntry(user_id=user_id)
        db.session.add(entry)
    else:
        entry.lines.clear()
    entry.year, entry.date, entry.concept, entry.kind = when.year, when, concept, kind
    entry.source, entry.document_ref = source, (document_ref or None)
    entry.updated_at = utcnow()
    for n, ln in enumerate(clean):
        entry.lines.append(JournalLine(position=n, account=ln.account, debit=ln.debit, credit=ln.credit,
                                       description=ln.description or None, nondeductible=ln.nondeductible))
    year_row(user_id, when.year)
    db.session.flush()
    return entry


def delete_entry(entry: JournalEntry, force: bool = False) -> None:
    if not force:
        ensure_open(entry.user_id, entry.year)
        if entry.kind in AUTO_KINDS and entry.source:
            raise AccountingError("Este asiento lo crea la app desde su origen (factura, cobro, pago de un modelo…). "
                                  "Cambia o borra el origen y se actualizará solo.")
    db.session.delete(entry)


AUTO_KINDS = {"factura", "cobro", "pago", "impuesto", "nomina", "iva", "amortizacion", "impuesto_sociedades", "regularizacion",
              "cierre", "apertura"}
KIND_LABELS = {"manual": "Manual", "plantilla": "Plantilla", "factura": "Factura", "cobro": "Cobro / pago",
               "pago": "Cobro / pago", "impuesto": "Pago de impuesto", "nomina": "Nómina", "iva": "Liquidación de IVA",
               "amortizacion": "Amortización", "impuesto_sociedades": "Impuesto sobre Sociedades",
               "regularizacion": "Regularización", "cierre": "Cierre", "apertura": "Apertura"}
KIND_ORDER = {"apertura": 0, "regularizacion": 8, "cierre": 9}


def ordered_entries(user_id: int, year: int):
    entries = (JournalEntry.query.filter_by(user_id=user_id, year=year)
               .order_by(JournalEntry.date, JournalEntry.id).all())
    entries.sort(key=lambda e: (e.date, KIND_ORDER.get(e.kind, 1), e.id))
    return entries


def numbering(user_id: int, year: int) -> dict[int, int]:
    """Número correlativo de cada asiento en el libro diario (orden cronológico)."""
    return {e.id: n for n, e in enumerate(ordered_entries(user_id, year), start=1)}


# ---------------------------------------------------------------------------
# Asientos automáticos desde facturas y presentaciones
# ---------------------------------------------------------------------------
INCOME_ACCOUNTS = {"ventas": "700", "servicios": "705", "subvenciones": "740", "otros_ingresos": "759"}
EXPENSE_ACCOUNTS = {
    "compras": "600", "servicios_profesionales": "623", "alquiler": "621", "suministros": "628",
    "seguridad_social": "642", "seguros": "625", "material_oficina": "629", "software": "629",
    "formacion": "629", "publicidad": "627", "vehiculo": "624", "dietas": "629", "reparaciones": "622",
    "bancarios": "626", "otros": "629",
}
ASSET_KEYWORDS = [
    ("206", ("software", "licencia", "aplicación", "aplicacion", "programa", "web")),
    ("217", ("ordenador", "portátil", "portatil", "pc ", "monitor", "servidor", "tablet", "impresora", "móvil",
             "movil", "iphone", "macbook", "teléfono", "telefono")),
    ("216", ("mueble", "mesa", "silla", "estantería", "estanteria", "armario", "sofá", "sofa")),
    ("218", ("coche", "vehículo", "vehiculo", "furgoneta", "moto", "camión", "camion", "turismo")),
    ("213", ("maquinaria", "máquina", "maquina", "torno", "horno")),
    ("215", ("instalación", "instalacion", "aire acondicionado", "climatización", "reforma")),
    ("214", ("herramienta", "utillaje")),
]
GOODS_PREFIXES = ("60",)


def _profile(user_id: int) -> TaxProfile | None:
    return TaxProfile.query.filter_by(user_id=user_id).first()


def _is_company(profile) -> bool:
    return bool(profile and profile.situacion == "empresa")


def invoice_account(inv: Invoice, profile=None) -> str:
    if inv.accounting_account and pgc.normalize(inv.accounting_account):
        return pgc.normalize(inv.accounting_account)
    if inv.direction == "emitida":
        if inv.category in INCOME_ACCOUNTS:
            return INCOME_ACCOUNTS[inv.category]
        return "700" if profile and profile.tipo_actividad in {"empresarial", "comercio_minorista", "agraria"} \
            else "705"
    if inv.is_investment_good or inv.category == "inversion":
        text = " ".join(filter(None, [inv.concept or "", *[ln.description or "" for ln in inv.lines]])).lower() + " "
        for code, words in ASSET_KEYWORDS:
            if any(w in text for w in words):
                return code
        return "219"
    if inv.category == "seguridad_social" and not _is_company(profile):
        return "642"  # cuota RETA del titular (gasto de la actividad en estimación directa)
    return EXPENSE_ACCOUNTS.get(inv.category or "otros", "629")


def invoice_date(inv: Invoice) -> date:
    if inv.direction == "emitida":
        return inv.operation_date or inv.issue_date
    return inv.issue_date


def _treasury(inv: Invoice) -> str:
    pm = (inv.payment_method or "").lower()
    return "570" if any(w in pm for w in ("efectivo", "metálico", "metalico", "contado en caja")) else "572"


def invoice_lines(inv: Invoice, profile, user_id: int) -> tuple[list[Line], str]:
    """Apuntes de una factura y cuenta del cliente/proveedor."""
    base, vat = D(inv.base_total), D(inv.vat_total)
    sur, irpf = D(inv.surcharge_total or 0), D(inv.irpf_total)
    total = D(inv.total)
    acc = invoice_account(inv, profile)
    ref = inv.display_number
    if inv.direction == "emitida":
        party = contact_account(user_id, "430", inv.contact, inv.contact_name)
        lines = [Line(party, debit=total, description=f"Factura {ref}")]
        if irpf:
            lines.append(Line("473", debit=irpf, description="Retención soportada"))
        lines.append(Line(acc, credit=base, description=inv.concept or f"Factura {ref}"))
        if vat + sur:
            lines.append(Line("477", credit=vat + sur, description="IVA repercutido" + (" y recargo" if sur else "")))
        return lines, party
    # Recibida
    company = _is_company(profile)
    vat_cost = bool(profile and profile.regimen_iva in {"exento", "recargo_equivalencia"})
    pct = D(inv.deductible_pct or 100) if inv.deductible else D(100)
    deductible_vat = ZERO if vat_cost else D(inv.deductible_vat)
    if not inv.deductible:
        deductible_vat = ZERO
    self_assessed = inv.is_self_assessed
    supplier_base = "523" if acc.startswith("2") else ("400" if acc.startswith(GOODS_PREFIXES) else "410")
    party = contact_account(user_id, supplier_base, inv.contact, inv.contact_name)
    # Coste = base + IVA (y recargo) no deducible. En ISP e intracomunitarias el IVA no se paga al proveedor, pero
    # la parte no deducible del autorrepercutido también es coste.
    gross_cost = base + vat + (ZERO if self_assessed else sur) - deductible_vat
    lines: list[Line] = []
    personal = ZERO
    # Parte afecta (% deducible): base + IVA no deducible de esa parte
    affected = money((base + vat + (ZERO if self_assessed else sur)) * pct / 100) - deductible_vat
    if not company and inv.deductible and pct < 100:
        # Empresario individual: la parte no afecta a la actividad es del titular (550)
        personal = gross_cost - affected
        gross_cost = affected
    nondeductible = not inv.deductible or (company and pct < 100)
    if company and inv.deductible and pct < 100:
        fiscal_part = affected
        lines.append(Line(acc, debit=fiscal_part, description=inv.concept or f"Factura {ref}"))
        lines.append(Line(acc, debit=gross_cost - fiscal_part, description="Parte no deducible en el IS",
                          nondeductible=True))
    else:
        lines.append(Line(acc, debit=gross_cost, description=inv.concept or f"Factura {ref}",
                          nondeductible=nondeductible))
    if personal:
        lines.append(Line("550", debit=personal, description="Parte privada (no afecta a la actividad)"))
    if deductible_vat:
        lines.append(Line("472", debit=deductible_vat, description="IVA soportado deducible"))
    if self_assessed and vat:
        lines.append(Line("477", credit=vat, description="IVA autorrepercutido (ISP / intracomunitaria)"))
    if irpf:
        lines.append(Line("4751", credit=irpf, description="Retención practicada (111/115)"))
    lines.append(Line(party, credit=total, description=f"Factura {ref}"))
    # Redondeos: el coste absorbe el céntimo de diferencia
    diff = sum((ln.debit for ln in lines), ZERO) - sum((ln.credit for ln in lines), ZERO)
    if diff:
        lines[0].debit -= diff
    return lines, party


def _invoice_concept(inv: Invoice) -> str:
    who = inv.contact_name or (inv.contact.name if inv.contact else "")
    return (f"{'Factura emitida' if inv.direction == 'emitida' else 'Factura recibida'} {inv.display_number}"
            + (f" · {who}" if who else ""))[:255]


FILING_ACCOUNTS = {"303": "4750", "111": "4751", "115": "4751", "123": "4751", "202": "473", "200": "4752",
                   "130": "550", "131": "550", "100": "550"}


@dataclass
class SyncReport:
    created: int = 0
    updated: int = 0
    deleted: int = 0
    skipped_closed: list[str] = field(default_factory=list)

    @property
    def changes(self) -> int:
        return self.created + self.updated + self.deleted

    def as_dict(self) -> dict:
        return {"creados": self.created, "actualizados": self.updated, "borrados": self.deleted,
                "no_actualizados_por_ejercicio_cerrado": self.skipped_closed}


def _upsert(user_id, existing: dict, source, when, concept, lines, kind, ref, rep: SyncReport, stamp=None):
    entry = existing.pop(source, None)
    if is_closed(user_id, when.year) or (entry is not None and is_closed(user_id, entry.year)):
        if entry is None or _fingerprint(entry) != _fingerprint_lines(lines, when, concept):
            rep.skipped_closed.append(concept)
        return
    if entry is not None and _fingerprint(entry) == _fingerprint_lines(lines, when, concept):
        return
    post(user_id, when, concept, lines, kind=kind, source=source, document_ref=ref, entry=entry)
    if entry is None:
        rep.created += 1
    else:
        rep.updated += 1


def _fingerprint(entry: JournalEntry):
    return (entry.date, entry.concept, tuple(sorted((ln.account, money(ln.debit), money(ln.credit),
                                                      bool(ln.nondeductible)) for ln in entry.lines)))


def _fingerprint_lines(lines: list[Line], when, concept):
    merged: list = []
    for ln in lines:
        d, c = money(ln.debit), money(ln.credit)
        if d < 0:
            d, c = ZERO, c - d
        if c < 0:
            d, c = d - c, ZERO
        net = d - c
        if net == 0:
            continue
        merged.append((pgc.normalize(ln.account), net if net > 0 else ZERO, -net if net < 0 else ZERO,
                       bool(ln.nondeductible)))
    return (when, concept[:255], tuple(sorted(merged)))


def sync(user_id: int, year: int | None = None) -> SyncReport:
    """Crea, actualiza o borra los asientos automáticos de facturas, cobros/pagos y pagos de modelos."""
    token = _SYNC_CACHE.set({
        "user_id": user_id,
        "closed": {r.year for r in AccountingYear.query.filter_by(user_id=user_id, status="cerrado").all()},
        "accounts": {a.code: a for a in LedgerAccount.query.filter_by(user_id=user_id).all()},
    })
    try:
        return _sync(user_id, year)
    finally:
        _SYNC_CACHE.reset(token)


def _sync(user_id: int, year: int | None) -> SyncReport:
    rep = SyncReport()
    profile = _profile(user_id)
    q = JournalEntry.query.filter(JournalEntry.user_id == user_id, JournalEntry.source.isnot(None),
                                  JournalEntry.kind.in_(["factura", "cobro", "impuesto", "nomina"]))
    if year:
        q = q.filter(JournalEntry.year == year)
    existing = {e.source: e for e in q.all()}

    invs = Invoice.query.filter(Invoice.user_id == user_id).options(selectinload(Invoice.contact))
    if year:
        invs = invs.filter(func.coalesce(Invoice.operation_date, Invoice.issue_date).between(date(year - 1, 1, 1),
                                                                                              date(year, 12, 31))
                           | Invoice.paid_date.between(date(year, 1, 1), date(year, 12, 31)))
    for inv in invs.all():
        valid = (inv.direction == "emitida" and inv.status in {"emitida", "pagada"}) or \
                (inv.direction == "recibida" and inv.status not in {"borrador", "anulada"})
        if not valid or D(inv.total or 0) == 0 and D(inv.base_total or 0) == 0:
            continue
        when = invoice_date(inv)
        lines, party = invoice_lines(inv, profile, user_id)
        if not year or when.year == year:
            _upsert(user_id, existing, f"inv:{inv.id}", when, _invoice_concept(inv), lines, "factura",
                    inv.display_number, rep)
        if inv.paid_date and inv.status == "pagada" and D(inv.total) != 0 and (not year or inv.paid_date.year == year):
            treas = _treasury(inv)
            amount = D(inv.total)
            if inv.direction == "emitida":
                plines = [Line(treas, debit=amount, description="Cobro"), Line(party, credit=amount)]
                concept = f"Cobro de la factura {inv.display_number}"
            else:
                plines = [Line(party, debit=amount), Line(treas, credit=amount, description="Pago")]
                concept = f"Pago de la factura {inv.display_number}"
            if inv.contact_name:
                concept += f" · {inv.contact_name}"
            _upsert(user_id, existing, f"pay:{inv.id}", inv.paid_date, concept[:255], plines, "cobro",
                    inv.display_number, rep)

    # Pagos de modelos presentados con resultado a ingresar
    filings = TaxFiling.query.filter(TaxFiling.user_id == user_id, TaxFiling.status == "presentado",
                                     TaxFiling.model.in_(list(FILING_ACCOUNTS)))
    for f in filings.all():
        amount = D(f.result_amount or 0)
        if amount <= 0 or f.result_type not in {None, "ingresar"}:
            continue
        when = (f.presented_at.date() if f.presented_at else f.updated_at.date())
        if year and when.year != year:
            continue
        acc = FILING_ACCOUNTS[f.model]
        if f.model in {"130", "131", "100"} and _is_company(profile):
            continue
        plines = [Line(acc, debit=amount, description=f"Modelo {f.model} {f.period} {f.year}"),
                  Line("572", credit=amount, description="Pago a Hacienda")]
        _upsert(user_id, existing, f"filing:{f.id}", when, f"Pago del modelo {f.model} ({f.period} {f.year})",
                plines, "impuesto", f"M{f.model}", rep)

    _sync_payroll(user_id, year, existing, rep)

    for source, entry in existing.items():  # orígenes que ya no existen
        if is_closed(user_id, entry.year):
            rep.skipped_closed.append(entry.concept)
            continue
        db.session.delete(entry)
        rep.deleted += 1
    db.session.flush()
    return rep


def payslip_lines(s) -> list[Line]:
    """Asiento de devengo de una nómina (PGC): 640/641/642 a 4751, 476, 460 y 465."""
    import json as _json

    det = _json.loads(s.result)
    gross, indem = D(s.gross), D(s.indemnizacion)
    anticipo = sum((D(str(ln["importe"])) for ln in det["lineas"] if ln["tipo"] == "deduccion"
                    and ln["concepto"] == "Anticipos"), ZERO)
    otras = D(str(det["totales"]["deducciones"])) - D(s.irpf_amount) - D(s.ss_worker) - anticipo
    name = s.employee.full_name if s.employee else ""
    delegated = D(str(det["totales"].get("pago_delegado", 0)))
    lines = [Line("640", debit=gross - indem - delegated, description=f"Sueldo {name}")]
    if delegated:
        lines.append(Line("471", debit=delegated, description="IT en pago delegado (se compensa en los seguros sociales)"))
    if indem:
        lines.append(Line("641", debit=indem, description="Indemnización"))
    if D(s.ss_company):
        lines.append(Line("642", debit=D(s.ss_company), description="Seguridad Social empresa"))
    if D(s.irpf_amount):
        lines.append(Line("4751", credit=D(s.irpf_amount), description="Retención IRPF"))
    ss_total = D(s.ss_worker) + D(s.ss_company)
    if ss_total:
        lines.append(Line("476", credit=ss_total, description="Seguridad Social trabajador + empresa"))
    if anticipo:
        lines.append(Line("460", credit=anticipo, description="Anticipo descontado"))
    lines.append(Line("465", credit=D(s.net) + otras, description="Líquido a pagar"))
    return lines


def _sync_payroll(user_id: int, year: int | None, existing: dict, rep: SyncReport) -> None:
    from ..models import Payslip, PayrollSSPayment

    q = Payslip.query.filter(Payslip.user_id == user_id, Payslip.status != "borrador")
    if year:
        q = q.filter(Payslip.year.in_([year - 1, year]))
    for s in q.all():
        when = s.period_date
        tag = "Finiquito" if s.kind == "finiquito" else "Nómina"
        name = s.employee.full_name if s.employee else ""
        if not year or when.year == year:
            _upsert(user_id, existing, f"nom:{s.id}", when, f"{tag} {s.month:02d}/{s.year} · {name}"[:255],
                    payslip_lines(s), "nomina", f"NOM{s.year}{s.month:02d}", rep)
        if s.status == "pagada" and s.paid_date and (not year or s.paid_date.year == year):
            amount = D(s.net)
            if amount:
                _upsert(user_id, existing, f"nompay:{s.id}", s.paid_date, f"Pago {tag.lower()} {s.month:02d}/{s.year} · {name}"[:255],
                        [Line("465", debit=amount), Line("572", credit=amount, description="Pago de la nómina")],
                        "nomina", f"NOM{s.year}{s.month:02d}", rep)
    from ..labor.service import pago_delegado

    pq = PayrollSSPayment.query.filter_by(user_id=user_id)
    for p in pq.all():
        if year and p.paid_date.year != year:
            continue
        amount = D(p.amount)
        delegated = pago_delegado(Payslip.query.filter(Payslip.user_id == user_id, Payslip.year == p.year,
                                                       Payslip.month == p.month, Payslip.status != "borrador").all())
        lines = [Line("476", debit=amount + delegated)]
        if delegated:
            lines.append(Line("471", credit=delegated, description="Compensación del pago delegado de IT"))
        lines.append(Line("572", credit=amount, description="Recibo de la Seguridad Social"))
        _upsert(user_id, existing, f"ss:{p.year}{p.month:02d}", p.paid_date,
                f"Pago de seguros sociales {p.month:02d}/{p.year}", lines,
                "nomina", p.reference or f"SS{p.year}{p.month:02d}", rep)


# ---------------------------------------------------------------------------
# Saldos
# ---------------------------------------------------------------------------
def balances(user_id: int, start: date | None, end: date, exclude_kinds=(), year: int | None = None) -> dict[str, tuple[Decimal, Decimal]]:
    """{cuenta: (suma Debe, suma Haber)} de los apuntes entre dos fechas."""
    q = (db.session.query(JournalLine.account, func.sum(JournalLine.debit), func.sum(JournalLine.credit))
         .join(JournalEntry).filter(JournalEntry.user_id == user_id, JournalEntry.date <= end))
    if start:
        q = q.filter(JournalEntry.date >= start)
    if year is not None:
        q = q.filter(JournalEntry.year == year)
    if exclude_kinds:
        q = q.filter(JournalEntry.kind.notin_(list(exclude_kinds)))
    return {acc: (money(D(d or 0)), money(D(c or 0))) for acc, d, c in q.group_by(JournalLine.account).all()}


def saldo(user_id: int, prefix: str, start: date | None, end: date, exclude_kinds=("cierre", "apertura")) -> Decimal:
    """Saldo deudor (D − H) de las cuentas que empiezan por ``prefix``."""
    total = ZERO
    for acc, (d, c) in balances(user_id, start, end, exclude_kinds).items():
        if acc.startswith(prefix):
            total += d - c
    return total


# ---------------------------------------------------------------------------
# Liquidación del IVA, amortizaciones, Impuesto sobre Sociedades y cierre
# ---------------------------------------------------------------------------
def quarter_bounds(year: int, q: int) -> tuple[date, date]:
    from ..utils import quarter_range

    return quarter_range(year, q)


def vat_settlement_preview(user_id: int, year: int, q: int) -> dict:
    _start, end = quarter_bounds(year, q)
    src = f"iva:{year}:{q}"
    excl = ("cierre", "apertura")
    bal = balances(user_id, None, end, excl)
    # Se excluye el propio asiento de liquidación (si existe) para recalcularlo
    own = JournalEntry.query.filter_by(user_id=user_id, source=src).first()
    if own:
        for ln in own.lines:
            d, c = bal.get(ln.account, (ZERO, ZERO))
            bal[ln.account] = (d - D(ln.debit), c - D(ln.credit))
    rep = sum((c - d for a, (d, c) in bal.items() if a.startswith("477")), ZERO)
    sop = sum((d - c for a, (d, c) in bal.items() if a.startswith("472")), ZERO)
    prev_credit = sum((d - c for a, (d, c) in bal.items() if a.startswith("4700")), ZERO)
    result = rep - sop
    comp = min(result, prev_credit) if result > 0 and prev_credit > 0 else ZERO
    return {"fecha": end, "iva_repercutido": rep, "iva_soportado": sop, "resultado": result,
            "compensacion_anterior": comp, "a_ingresar": result - comp if result > 0 else ZERO,
            "a_compensar_o_devolver": -result if result < 0 else ZERO}


def post_vat_settlement(user_id: int, year: int, q: int) -> JournalEntry | None:
    if q not in {1, 2, 3, 4}:
        raise AccountingError("Trimestre de 1 a 4.")
    pv = vat_settlement_preview(user_id, year, q)
    src = f"iva:{year}:{q}"
    own = JournalEntry.query.filter_by(user_id=user_id, source=src).first()
    lines: list[Line] = []
    if pv["iva_repercutido"]:
        lines.append(Line("477", debit=pv["iva_repercutido"], description="IVA repercutido del periodo"))
    if pv["iva_soportado"]:
        lines.append(Line("472", credit=pv["iva_soportado"], description="IVA soportado del periodo"))
    if pv["compensacion_anterior"]:
        lines.append(Line("4700", credit=pv["compensacion_anterior"], description="Cuotas a compensar de periodos anteriores"))
    if pv["a_ingresar"]:
        lines.append(Line("4750", credit=pv["a_ingresar"], description="Resultado a ingresar (303)"))
    if pv["a_compensar_o_devolver"]:
        lines.append(Line("4700", debit=pv["a_compensar_o_devolver"],
                          description="A compensar" + (" o devolver" if q == 4 else "")))
    if len(lines) < 2:
        if own:
            delete_entry(own, force=True)
        return None
    return post(user_id, pv["fecha"], f"Liquidación del IVA del {q}.º trimestre de {year} (modelo 303)", lines,
                kind="iva", source=src, entry=own)


# Coeficientes lineales máximos de la tabla del art. 12.1.a) LIS (los más habituales)
DEPRECIATION_RATES = {"206": D(33), "211": D(3), "212": D(10), "213": D(12), "214": D(25), "215": D(10),
                      "216": D(10), "217": D(25), "218": D(16), "219": D(10), "203": D(20), "205": D(10),
                      "202": D(10), "221": D(3)}
NON_DEPRECIABLE = ("210", "220", "204", "209", "23", "239")


def accumulated_account(code: str) -> str | None:
    if code.startswith("20"):
        return "280" + code[2:3]
    if code.startswith("21"):
        return "281" + code[2:3]
    if code.startswith("22"):
        return "282"
    return None


def depreciation_preview(user_id: int, year: int, rates: dict | None = None) -> list[dict]:
    """Bienes de inversión (apuntes al Debe de 20, 21 y 22) y dotación del año por el método lineal."""
    rates = {pgc.normalize(k): D(str(v)) for k, v in (rates or {}).items()}
    end = date(year, 12, 31)
    custom = custom_accounts(user_id)
    rows = (db.session.query(JournalLine, JournalEntry).join(JournalEntry)
            .filter(JournalEntry.user_id == user_id, JournalEntry.date <= end,
                    JournalEntry.kind.notin_(["cierre", "apertura", "amortizacion"]),
                    JournalLine.debit > 0,
                    (JournalLine.account.like("20%") | JournalLine.account.like("21%") |
                     JournalLine.account.like("22%")))
            .order_by(JournalEntry.date).all())
    # Amortización ya dotada en años anteriores por cuenta
    prev = {}
    for ln, e in (db.session.query(JournalLine, JournalEntry).join(JournalEntry)
                  .filter(JournalEntry.user_id == user_id, JournalEntry.kind == "amortizacion",
                          JournalEntry.year < year).all()):
        if ln.description and ln.description.startswith("bien:"):
            key = ln.description.split()[0]
            prev[key] = prev.get(key, ZERO) + D(ln.credit)
    out = []
    for ln, e in rows:
        code = ln.account
        if code.startswith(NON_DEPRECIABLE):
            continue
        acc_code = accumulated_account(code)
        if not acc_code:
            continue
        base3 = code[:3]
        rate = rates.get(code, rates.get(base3, DEPRECIATION_RATES.get(base3, D(10))))
        cost = D(ln.debit)
        start = max(e.date, date(year, 1, 1))
        if e.date.year > year:
            continue
        days = (end - start).days + 1
        year_days = (date(year, 12, 31) - date(year, 1, 1)).days + 1
        key = f"bien:{ln.id}"
        done = prev.get(key, ZERO)
        amount = money(min(cost * rate / 100 * days / year_days, max(cost - done, ZERO)))
        out.append({"clave": key, "cuenta": code, "nombre": pgc.name_of(code, custom), "fecha_alta": e.date,
                    "concepto": e.concept, "coste": cost, "porcentaje": rate, "amortizado_antes": done,
                    "dotacion": amount, "cuenta_amortizacion": acc_code,
                    "cuenta_gasto": "680" if code.startswith("20") else ("682" if code.startswith("22") else "681")})
    return out


def post_depreciation(user_id: int, year: int, rates: dict | None = None) -> JournalEntry | None:
    rows = [r for r in depreciation_preview(user_id, year, rates) if r["dotacion"] > 0]
    src = f"amort:{year}"
    own = JournalEntry.query.filter_by(user_id=user_id, source=src).first()
    if not rows:
        if own:
            delete_entry(own, force=True)
        return None
    lines: list[Line] = []
    by_expense: dict[str, Decimal] = {}
    for r in rows:
        by_expense[r["cuenta_gasto"]] = by_expense.get(r["cuenta_gasto"], ZERO) + r["dotacion"]
    for acc, amount in by_expense.items():
        lines.append(Line(acc, debit=amount, description="Dotación anual"))
    for r in rows:
        lines.append(Line(r["cuenta_amortizacion"], credit=r["dotacion"],
                          description=f"{r['clave']} {r['nombre']} ({r['porcentaje']:g} %)"))
    return post(user_id, date(year, 12, 31), f"Amortización del inmovilizado de {year}", lines,
                kind="amortizacion", source=src, entry=own)


def corporate_tax_preview(user_id: int, year: int) -> dict:
    from ..fiscal.calculators import _saved_inputs, calc_200

    r = calc_200(user_id, year, "0A", {**_saved_inputs(user_id, "200", year, "0A"), "_sin_pf": "1"})
    end = date(year, 12, 31)
    src = f"is:{year}"
    bal = balances(user_id, date(year, 1, 1), end, ("cierre", "apertura", "regularizacion"))
    own = JournalEntry.query.filter_by(user_id=user_id, source=src).first()
    if own:
        for ln in own.lines:
            d, c = bal.get(ln.account, (ZERO, ZERO))
            bal[ln.account] = (d - D(ln.debit), c - D(ln.credit))
    paid = sum((d - c for a, (d, c) in bal.items() if a.startswith("473")), ZERO)
    cuota = max(r.box("CL"), ZERO)
    return {"cuota_liquida": cuota, "retenciones_y_pagos_a_cuenta": paid, "diferencia": cuota - paid,
            "base_imponible": r.box("BI"), "resultado_antes_de_impuestos": r.box("RC"), "fecha": end}


def post_corporate_tax(user_id: int, year: int) -> JournalEntry | None:
    pv = corporate_tax_preview(user_id, year)
    src = f"is:{year}"
    own = JournalEntry.query.filter_by(user_id=user_id, source=src).first()
    lines: list[Line] = []
    if pv["cuota_liquida"]:
        lines.append(Line("6300", debit=pv["cuota_liquida"], description="Impuesto corriente (cuota líquida)"))
    if pv["retenciones_y_pagos_a_cuenta"] > 0:
        lines.append(Line("473", credit=pv["retenciones_y_pagos_a_cuenta"], description="Retenciones y pagos a cuenta"))
    diff = pv["cuota_liquida"] - max(pv["retenciones_y_pagos_a_cuenta"], ZERO)
    if diff > 0:
        lines.append(Line("4752", credit=diff, description="A pagar en el modelo 200"))
    elif diff < 0:
        lines.append(Line("4709", debit=-diff, description="A devolver por Hacienda"))
    if len(lines) < 2:
        if own:
            delete_entry(own, force=True)
        return None
    return post(user_id, pv["fecha"], f"Impuesto sobre Sociedades de {year}", lines, kind="impuesto_sociedades",
                source=src, entry=own)


def close_year(user_id: int, year: int) -> dict:
    """Regularización (grupos 6 y 7 contra la 129), asiento de cierre y apertura del año siguiente."""
    ensure_open(user_id, year)
    end, start = date(year, 12, 31), date(year, 1, 1)
    for src in (f"reg:{year}", f"close:{year}", f"open:{year + 1}"):
        old = JournalEntry.query.filter_by(user_id=user_id, source=src).first()
        if old:
            db.session.delete(old)
    db.session.flush()
    bal = balances(user_id, start, end, ("cierre", "regularizacion"), year=year)
    reg: list[Line] = []
    result = ZERO
    for acc, (d, c) in sorted(bal.items()):
        if pgc.is_pyg(acc) and d != c:
            reg.append(Line(acc, debit=c - d if c > d else ZERO, credit=d - c if d > c else ZERO))
            result += c - d
    if reg:
        reg.append(Line("129", credit=result if result > 0 else ZERO, debit=-result if result < 0 else ZERO,
                        description="Resultado del ejercicio"))
        reg = [ln for ln in reg if ln.debit or ln.credit]
        if len(reg) >= 2:
            post(user_id, end, f"Regularización del ejercicio {year}", reg, kind="regularizacion",
                 source=f"reg:{year}")
    # Saldos de balance (incluida la apertura del propio año y la 129 ya regularizada)
    bal = balances(user_id, start, end, ("cierre",), year=year)
    close_lines, open_lines = [], []
    for acc, (d, c) in sorted(bal.items()):
        if pgc.is_pyg(acc):
            continue
        s = d - c
        if s == 0:
            continue
        close_lines.append(Line(acc, debit=-s if s < 0 else ZERO, credit=s if s > 0 else ZERO))
        open_lines.append(Line(acc, debit=s if s > 0 else ZERO, credit=-s if s < 0 else ZERO))
    if len(close_lines) >= 2:
        post(user_id, end, f"Asiento de cierre del ejercicio {year}", close_lines, kind="cierre",
             source=f"close:{year}")
        if not is_closed(user_id, year + 1):
            post(user_id, date(year + 1, 1, 1), f"Asiento de apertura del ejercicio {year + 1}", open_lines,
                 kind="apertura", source=f"open:{year + 1}")
    row = year_row(user_id, year)
    row.status, row.closed_at = "cerrado", utcnow()
    db.session.flush()
    return {"ejercicio": year, "resultado": result, "estado": "cerrado"}


def reopen_year(user_id: int, year: int) -> None:
    if is_closed(user_id, year + 1):
        raise AccountingError(f"Primero reabre {year + 1}: su apertura depende del cierre de {year}.")
    for src in (f"reg:{year}", f"close:{year}", f"open:{year + 1}"):
        old = JournalEntry.query.filter_by(user_id=user_id, source=src).first()
        if old:
            db.session.delete(old)
    row = year_row(user_id, year)
    row.status, row.closed_at = "abierto", None
    db.session.flush()


# ---------------------------------------------------------------------------
# Plantillas para no contables
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Template:
    key: str
    title: str
    help: str
    fields: tuple  # (nombre, etiqueta)
    who: str = "todos"  # todos | empresa | autonomo


TEMPLATES = [
    Template("aportacion_capital", "Los socios ponen el capital", "Cuando se crea la sociedad (o se amplía capital) y "
             "los socios ingresan dinero en el banco.", (("importe", "Dinero que entra en el banco"),), "empresa"),
    Template("aportacion_titular", "Meto dinero mío en el negocio", "Pasas dinero de tu cuenta personal a la del "
             "negocio.", (("importe", "Importe"),), "autonomo"),
    Template("retirada_titular", "Saco dinero del negocio para mí", "Te pasas dinero del negocio a tu cuenta "
             "personal (no es un gasto).", (("importe", "Importe"),), "autonomo"),
    Template("prestamo_recibido", "Me conceden un préstamo", "El banco te ingresa el préstamo. Lo que devuelvas en "
             "más de un año va a largo plazo.", (("importe", "Importe recibido"),
                                                 ("largo_plazo", "Parte a devolver después de 12 meses"))),
    Template("cuota_prestamo", "Pago una cuota del préstamo", "El banco te cobra la cuota: una parte devuelve el "
             "préstamo (capital) y otra son intereses (gasto).", (("capital", "Capital amortizado"),
                                                                  ("intereses", "Intereses"))),
    Template("nomina", "Nómina de un trabajador", "Registra la nómina del mes (lo ves en la nómina o en el resumen "
             "de la gestoría).", (("bruto", "Salario bruto"), ("irpf", "Retención de IRPF"),
                                 ("ss_trabajador", "Seguridad Social a cargo del trabajador"),
                                 ("ss_empresa", "Seguridad Social a cargo de la empresa"))),
    Template("pago_nomina", "Pago las nóminas", "Transferencia del sueldo neto a los trabajadores.",
             (("importe", "Importe neto pagado"),)),
    Template("pago_seguridad_social", "Pago los seguros sociales", "Cargo mensual de la Seguridad Social de los "
             "trabajadores (Sistema RED).", (("importe", "Importe pagado"),)),
    Template("retribucion_administrador", "Sueldo del administrador", "Lo que la sociedad paga al administrador por "
             "su cargo, con su retención.", (("bruto", "Retribución bruta"), ("irpf", "Retención (35 % o 19 %)")),
             "empresa"),
    Template("comision_bancaria", "El banco me cobra una comisión", "Comisiones y gastos del banco.",
             (("importe", "Importe"),)),
    Template("intereses_cobrados", "El banco me paga intereses", "Intereses de una cuenta o depósito (ya sin la "
             "retención).", (("bruto", "Intereses brutos"), ("retencion", "Retención (19 %)"))),
    Template("tributo", "Pago un impuesto local o tasa", "IAE, IBI, impuesto de circulación, tasas… (no IVA ni "
             "IRPF ni Sociedades).", (("importe", "Importe"),)),
    Template("multa", "Pago una multa o sanción", "No es un gasto deducible en el Impuesto sobre Sociedades.",
             (("importe", "Importe"),)),
    Template("subvencion", "Cobro una subvención", "Ayuda pública para la actividad (no para comprar inmovilizado).",
             (("importe", "Importe"),)),
    Template("socio_presta", "Un socio presta dinero a la sociedad", "El socio ingresa dinero que la sociedad le "
             "devolverá.", (("importe", "Importe"),), "empresa"),
    Template("devolucion_socio", "La sociedad devuelve dinero a un socio", "Devuelve un préstamo del socio.",
             (("importe", "Importe"),), "empresa"),
    Template("aplicacion_resultado", "Reparto del beneficio (junta)", "Lo que decide la junta: reserva legal (10 % "
             "hasta llegar al 20 % del capital), reservas voluntarias, dividendos o compensar pérdidas.",
             (("reserva_legal", "A reserva legal"), ("reservas_voluntarias", "A reservas voluntarias"),
              ("dividendos", "A dividendos"), ("compensar_perdidas", "A compensar pérdidas de años anteriores"),
              ("perdida", "Si hubo pérdidas: importe de la pérdida")), "empresa"),
    Template("pago_dividendo", "Pago el dividendo", "Pagas a los socios el dividendo acordado con la retención del "
             "19 % (modelo 123).", (("bruto", "Dividendo bruto"), ("retencion", "Retención (19 %)")), "empresa"),
    Template("traspaso_caja_banco", "Ingreso en el banco el dinero de la caja", "Pasas efectivo de la caja al "
             "banco.", (("importe", "Importe"),)),
]
TEMPLATE_MAP = {t.key: t for t in TEMPLATES}


def templates_for(profile) -> list[Template]:
    who = "empresa" if _is_company(profile) else "autonomo"
    return [t for t in TEMPLATES if t.who in {"todos", who}]


def template_lines(key: str, data: dict) -> tuple[str, list[Line]]:
    t = TEMPLATE_MAP.get(key)
    if not t:
        raise AccountingError("Esa plantilla no existe.")

    def v(name) -> Decimal:
        raw = data.get(name)
        if raw in (None, ""):
            return ZERO
        try:
            val = money(D(str(raw).replace(",", ".")))
        except Exception as exc:  # noqa: BLE001
            raise AccountingError(f"Importe no válido en «{name}».") from exc
        if val < 0:
            raise AccountingError("Los importes van en positivo.")
        return val

    L = Line
    k = key
    if k == "aportacion_capital":
        a = v("importe")
        return t.title, [L("572", debit=a), L("100", credit=a)]
    if k == "aportacion_titular":
        a = v("importe")
        return t.title, [L("572", debit=a), L("550", credit=a)]
    if k == "retirada_titular":
        a = v("importe")
        return t.title, [L("550", debit=a), L("572", credit=a)]
    if k == "prestamo_recibido":
        a, lp = v("importe"), v("largo_plazo")
        if lp > a:
            raise AccountingError("La parte a largo plazo no puede superar el importe.")
        return t.title, [L("572", debit=a), L("170", credit=lp), L("5200", credit=a - lp)]
    if k == "cuota_prestamo":
        cap, i = v("capital"), v("intereses")
        return t.title, [L("5200", debit=cap), L("662", debit=i), L("572", credit=cap + i)]
    if k == "nomina":
        b, irpf, sst, sse = v("bruto"), v("irpf"), v("ss_trabajador"), v("ss_empresa")
        neto = b - irpf - sst
        if neto < 0:
            raise AccountingError("Las retenciones no pueden superar el bruto.")
        return t.title, [L("640", debit=b), L("642", debit=sse), L("4751", credit=irpf),
                         L("476", credit=sst + sse), L("465", credit=neto)]
    if k == "pago_nomina":
        a = v("importe")
        return t.title, [L("465", debit=a), L("572", credit=a)]
    if k == "pago_seguridad_social":
        a = v("importe")
        return t.title, [L("476", debit=a), L("572", credit=a)]
    if k == "retribucion_administrador":
        b, irpf = v("bruto"), v("irpf")
        return t.title, [L("640", debit=b, description="Retribución del administrador"), L("4751", credit=irpf),
                         L("465", credit=b - irpf)]
    if k == "comision_bancaria":
        a = v("importe")
        return t.title, [L("626", debit=a), L("572", credit=a)]
    if k == "intereses_cobrados":
        b, r = v("bruto"), v("retencion")
        return t.title, [L("572", debit=b - r), L("473", debit=r), L("769", credit=b)]
    if k == "tributo":
        a = v("importe")
        return t.title, [L("631", debit=a), L("572", credit=a)]
    if k == "multa":
        a = v("importe")
        return t.title, [L("678", debit=a, nondeductible=True, description="Sanción (no deducible)"),
                         L("572", credit=a)]
    if k == "subvencion":
        a = v("importe")
        return t.title, [L("572", debit=a), L("740", credit=a)]
    if k == "socio_presta":
        a = v("importe")
        return t.title, [L("572", debit=a), L("551", credit=a)]
    if k == "devolucion_socio":
        a = v("importe")
        return t.title, [L("551", debit=a), L("572", credit=a)]
    if k == "aplicacion_resultado":
        rl, rv, dv, cp, loss = (v("reserva_legal"), v("reservas_voluntarias"), v("dividendos"),
                                v("compensar_perdidas"), v("perdida"))
        if loss:
            return t.title, [L("121", debit=loss), L("129", credit=loss)]
        total = rl + rv + dv + cp
        return t.title, [L("129", debit=total), L("112", credit=rl), L("113", credit=rv), L("526", credit=dv),
                         L("121", credit=cp)]
    if k == "pago_dividendo":
        b, r = v("bruto"), v("retencion")
        return t.title, [L("526", debit=b), L("4751", credit=r, description="Retención (modelo 123)"),
                         L("572", credit=b - r)]
    if k == "traspaso_caja_banco":
        a = v("importe")
        return t.title, [L("572", debit=a), L("570", credit=a)]
    raise AccountingError("Plantilla sin definir.")


def post_template(user_id: int, key: str, when: date, data: dict, concept: str | None = None) -> JournalEntry:
    title, lines = template_lines(key, data)
    lines = [ln for ln in lines if ln.debit or ln.credit]
    return post(user_id, when, concept or title, lines, kind="plantilla")


def entry_dict(e: JournalEntry, number: int | None = None, custom: dict | None = None) -> dict:
    custom = custom if custom is not None else custom_accounts(e.user_id)
    return {"id": e.id, "numero": number, "fecha": e.date.isoformat(), "ejercicio": e.year, "concepto": e.concept,
            "tipo": e.kind, "tipo_texto": KIND_LABELS.get(e.kind, e.kind), "automatico": e.kind in AUTO_KINDS,
            "origen": e.source, "documento": e.document_ref,
            "apuntes": [{"cuenta": ln.account, "nombre_cuenta": pgc.name_of(ln.account, custom),
                         "debe": float(ln.debit or 0), "haber": float(ln.credit or 0),
                         "descripcion": ln.description or "", "no_deducible": bool(ln.nondeductible)}
                        for ln in e.lines],
            "total": float(e.total)}


def audit_json(e: JournalEntry) -> str:
    return json.dumps({"id": e.id, "fecha": e.date.isoformat(), "concepto": e.concept})
