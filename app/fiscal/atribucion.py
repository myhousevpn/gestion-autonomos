"""Entidades en régimen de atribución de rentas: comunidades de bienes, sociedades civiles sin objeto mercantil,
herencias yacentes… (arts. 86-90 LIRPF; arts. 31, 70 y 112 RIRPF; Orden HAP/2250/2015, modelo 184).

La entidad no paga IRPF ni Impuesto sobre Sociedades: calcula su renta y la reparte entre sus miembros por su
porcentaje. Sí lleva con su NIF el IVA (art. 84.Tres LIVA) y las retenciones que practica.

* La renta se determina con las normas del IRPF, sin las reducciones de los arts. 23.2, 23.3, 26.2 y 32 (art. 89.1).
  Cada comunero contribuyente del IRPF aplica las suyas en su Renta (art. 89.4).
* El pago fraccionado (130/131) lo hace cada comunero por su parte (art. 112 RIRPF).
* Las retenciones soportadas se reparten en la misma proporción (art. 89.2).
* La estimación directa simplificada solo cabe si todos los miembros son personas físicas (art. 31.1 RIRPF).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from ..extensions import db
from ..models import EntityMember, Lease, Property, TaxProfile, User, money
from ..utils import fmt_num
from . import sociedades as soc

ZERO = Decimal("0")
HUNDRED = Decimal("100")
MIN_184 = Decimal("3000")   # sin actividad económica y con rentas de hasta 3.000 €: sin 184 (art. 90.5 LIRPF)


def is_legal_person(nif: str | None) -> bool:
    """NIF de persona jurídica o entidad (empieza por letra que no es K, L, M, X, Y ni Z)."""
    nif = (nif or "").strip().upper()
    return bool(nif) and nif[0].isalpha() and nif[0] not in "KLMXYZ"


def members(entity_id: int) -> list[EntityMember]:
    return EntityMember.query.filter_by(user_id=entity_id).order_by(EntityMember.id).all()


def shares(entity_id: int, start: date, end: date) -> list[tuple[EntityMember, Decimal]]:
    """Porcentaje medio de cada miembro en el periodo (por días, si ha habido entradas, salidas o cambios)."""
    p = TaxProfile.query.filter_by(user_id=entity_id).first()
    if p and p.fecha_constitucion and start < p.fecha_constitucion <= end:
        start = p.fecha_constitucion
    total = (end - start).days + 1
    out = []
    for m in members(entity_id):
        a, b = max(start, m.start_date or start), min(end, m.end_date or end)
        days = (b - a).days + 1
        if days > 0:
            out.append((m, Decimal(m.pct) * days / total))
    return out


def split(amount: Decimal, parts: list[tuple[EntityMember, Decimal]]) -> list[Decimal]:
    """Reparte un importe por porcentajes; si suman 100 %, el último se lleva el céntimo del redondeo."""
    out = [money(amount * pct / HUNDRED) for _, pct in parts]
    if out and abs(sum((pct for _, pct in parts), ZERO) - HUNDRED) <= Decimal("0.01"):
        out[-1] += money(amount) - sum(out, ZERO)
    return out


def _rental_invoices(entity_id: int, start: date, end: date) -> tuple[Decimal, Decimal]:
    """(base, retención) de las facturas emitidas a inquilinos cuyas rentas ya están registradas en Inmuebles: son
    rendimientos del capital inmobiliario y no deben contarse otra vez como actividad."""
    from ..models import RentalIncome
    from .calculators import _invoices

    nifs = {(n or "").upper() for (n,) in db.session.query(Lease.tenant_nif).join(
        RentalIncome, RentalIncome.lease_id == Lease.id).filter(
        Lease.user_id == entity_id, RentalIncome.date >= start, RentalIncome.date <= end).distinct() if n}
    base = ret = ZERO
    if nifs:
        for inv in _invoices(entity_id, "emitida", start, end):
            if (inv.contact_nif or "").upper() in nifs:
                base += Decimal(inv.base_total)
                ret += Decimal(inv.irpf_total)
    return money(base), money(ret)


def activity(entity_id: int, start: date, end: date, amortizaciones: Decimal = ZERO) -> dict:
    """Rendimiento de la actividad económica de la entidad en el periodo (con difícil justificación si procede)."""
    from flask import current_app

    from .calculators import _income_expense

    p = TaxProfile.query.filter_by(user_id=entity_id).first()
    income, expenses, withheld, investments = _income_expense(entity_id, start, end, p)
    rent_base, rent_ret = _rental_invoices(entity_id, start, end)
    income -= rent_base
    withheld -= rent_ret
    expenses += amortizaciones
    simplified = p is None or p.regimen_irpf == "directa_simplificada"
    if any(is_legal_person(m.nif) for m, _ in shares(entity_id, start, end)):
        simplified = False
    dj = pct = ZERO
    if simplified and income - expenses > 0:
        cfg = current_app.config
        quarter = None if end.month == 12 and end.day == 31 and start.month == 1 else (end.month - 1) // 3 + 1
        pct, top = soc.dificil_justificacion(end.year, quarter, cfg["DIFICIL_JUSTIFICACION_PCT"],
                                             cfg["DIFICIL_JUSTIFICACION_MAX"],
                                             ceuta=p is not None and p.comunidad_autonoma == "CE")
        dj = money(min((income - expenses) * pct / HUNDRED, top))
    return {"ingresos": income, "gastos": expenses, "dificil": dj, "dificil_pct": pct, "neto": income - expenses - dj,
            "retenciones": withheld, "inversiones": investments, "simplificada": simplified,
            "facturas_alquiler": rent_base}


def rentals(entity_id: int, year: int) -> dict:
    """Capital inmobiliario de la entidad en el año, sin la reducción del art. 23.2 (que se informa aparte)."""
    from ..rentals.calculator import compute

    out = {"ingresos": ZERO, "gastos": ZERO, "neto": ZERO, "reduccion": ZERO, "retenciones": ZERO, "imputada": ZERO,
           "inmuebles": []}
    for prop in Property.query.filter_by(user_id=entity_id).order_by(Property.alias):
        r = compute(prop, year)
        # Los rendimientos positivos de unos inmuebles y negativos de otros se suman; la reducción es de los positivos
        out["ingresos"] += r.income
        out["gastos"] += r.expenses_total
        out["neto"] += r.net
        out["reduccion"] += r.reduction
        out["retenciones"] += r.withholding
        out["imputada"] += r.imputed_income
        if r.income or r.expenses_total or r.imputed_income:
            out["inmuebles"].append({"inmueble": prop.alias, "catastral": prop.catastral_ref or "",
                                     "ingresos": r.income, "gastos": money(r.expenses_total), "neto": r.net,
                                     "retenciones": r.withholding, "reduccion": r.reduction})
    return {k: (money(v) if isinstance(v, Decimal) else v) for k, v in out.items()}


def attributed(user_id: int, start: date, end: date) -> list[dict]:
    """Rentas que atribuyen a esta persona las entidades de su misma cuenta en las que figura con su NIF.

    Las entidades que no se llevan en la app no pueden conocerse: su parte se añade a mano."""
    holder = db.session.get(User, user_id)
    profile = TaxProfile.query.filter_by(user_id=user_id).first()
    if holder is None or profile is None or not profile.nif:
        return []
    account = holder.account_id
    rows = (db.session.query(User).join(TaxProfile, TaxProfile.user_id == User.id)
            .filter(User.owner_id == account, User.id != user_id, TaxProfile.situacion == "atribucion")
            .order_by(User.id).all())
    out = []
    from ..tenancy import holder_name

    for ent in rows:
        parts = shares(ent.id, start, end)
        mine = [i for i, (m, _) in enumerate(parts) if (m.nif or "").upper() == profile.nif.upper()]
        if not mine:
            continue
        saved = _saved_amort(ent.id, end.year) if end == date(end.year, 12, 31) else ZERO
        act = activity(ent.id, start, end, saved)
        row = {"entidad_id": ent.id, "entidad": holder_name(ent),
               "porcentaje": sum((parts[i][1] for i in mine), ZERO).quantize(Decimal("0.0001"))}
        for key in ("ingresos", "gastos", "dificil", "neto", "retenciones"):
            vals = split(act[key], parts)
            row[key] = sum((vals[i] for i in mine), ZERO)
        if start == date(end.year, 1, 1) and end == date(end.year, 12, 31):
            ren = rentals(ent.id, end.year)
            for key in ("ingresos", "gastos", "neto", "reduccion", "retenciones", "imputada"):
                vals = split(ren[key], parts)
                row["alquiler_" + key] = sum((vals[i] for i in mine), ZERO)
        out.append(row)
    return out


def _saved_amort(entity_id: int, year: int) -> Decimal:
    from .calculators import _d, _saved_inputs

    return _d(_saved_inputs(entity_id, "184", year, "0A"), "amortizaciones", ZERO)


def calc_184(user_id: int, year: int, period: str = "0A", inputs: dict | None = None):
    from .calculators import CalcResult, _d

    inputs = inputs or {}
    p = TaxProfile.query.filter_by(user_id=user_id).first()
    r = CalcResult("184", year, "0A", inputs=dict(inputs), official_codes=False)
    start, end = date(year, 1, 1), date(year, 12, 31)
    amort = _d(inputs, "amortizaciones", ZERO)
    r.inputs["amortizaciones"] = amort
    S1, S2, S3 = "Actividad económica", "Capital inmobiliario (alquileres)", "Resumen"
    act, ren = activity(user_id, start, end, amort), rentals(user_id, year)
    r.add("AI", "Ingresos íntegros", act["ingresos"], S1)
    r.add("AG", "Gastos deducibles" + (" (con amortizaciones)" if amort else ""), act["gastos"], S1)
    r.add("ADJ", f"Provisiones y gastos de difícil justificación ({act['dificil_pct']:g} %)", act["dificil"], S1)
    an = r.add("AN", "Rendimiento neto de la actividad a atribuir", act["neto"], S1)
    r.add("II", "Ingresos íntegros", ren["ingresos"], S2)
    r.add("IG", "Gastos deducibles y amortización", ren["gastos"], S2)
    inn = r.add("IN", "Rendimiento neto a atribuir (sin la reducción del art. 23.2)", ren["neto"], S2)
    ret = r.add("RET", "Retenciones e ingresos a cuenta soportados", act["retenciones"] + ren["retenciones"], S3)
    r.add("INCN", "Importe neto de la cifra de negocios", act["ingresos"] + ren["ingresos"], S3)
    parts = shares(user_id, start, end)
    r.add("N", "Número de miembros", len(parts), S3, kind="int")
    cols = [split(v, parts) for v in (an, inn, ret, ren["reduccion"])]
    rows = [{"nif": m.nif or "", "nombre": m.name, "provincia": m.province or "", "pct": f"{fmt_num(pct, 4)} %",
             "actividad": cols[0][i], "alquiler": cols[1][i], "retenciones": cols[2][i], "reduccion": cols[3][i]}
            for i, (m, pct) in enumerate(parts)]
    r.tables.append({"title": "Renta atribuida a cada comunero o partícipe",
                     "columns": ["NIF", "Nombre", "Provincia", "Participación", "Actividad", "Alquiler", "Retenciones",
                                 "Reducción vivienda en su Renta"],
                     "keys": ["nif", "nombre", "provincia", "pct", "actividad", "alquiler", "retenciones",
                              "reduccion"], "rows": rows})
    if ren["inmuebles"]:
        r.tables.append({"title": "Inmuebles alquilados", "columns": ["Inmueble", "Ref. catastral", "Ingresos",
                                                                      "Gastos", "Neto", "Retenciones"],
                         "keys": ["inmueble", "catastral", "ingresos", "gastos", "neto", "retenciones"],
                         "rows": ren["inmuebles"]})
    if p is None or not p.is_atribucion:
        r.warnings.append("Este modelo es de las comunidades de bienes, sociedades civiles sin objeto mercantil y "
                          "herencias yacentes: elige esa situación en Mi perfil si llevas una.")
    has_activity = bool(act["ingresos"] or act["gastos"])
    income = act["ingresos"] + ren["ingresos"]
    if not has_activity and income <= MIN_184:
        r.warnings.append("Sin actividad económica y con rentas de hasta 3.000 € en el año, la entidad no está obligada "
                          "a presentar el 184 (art. 90.5 LIRPF).")
    from ..tenancy import member_warnings

    total = sum((pct for _, pct in parts), ZERO)
    if not parts:
        r.warnings += member_warnings([])
    elif abs(total - HUNDRED) > Decimal("0.01"):
        r.warnings.append(f"Los porcentajes del año suman {fmt_num(total)} % (media por días): deben sumar 100 %. "
                          "Revisa los comuneros y sus fechas; hasta entonces queda renta sin atribuir.")
    if any(not m.nif for m, _ in parts):
        r.warnings.append("Falta el NIF de algún miembro: el 184 lo exige.")
    if not act["simplificada"] and p is not None and p.regimen_irpf == "directa_simplificada" and has_activity:
        r.warnings.append("Algún miembro es una sociedad o entidad: no cabe la estimación directa simplificada (art. 31 "
                          "RIRPF), así que no se restan gastos de difícil justificación.")
    if p is not None and p.regimen_irpf == "modulos":
        r.warnings.append("La entidad está en módulos: el rendimiento a atribuir es el de los módulos, no el de las "
                          "facturas. Corrígelo en el formulario.")
    if any(m.start_date and start < m.start_date <= end or m.end_date and start <= m.end_date < end
           for m, _ in parts):
        r.warnings.append("Ha habido cambios en la composición durante el año: se reparte por días. Si pactasteis otra "
                          "cosa, prevalece el pacto que conste a Hacienda (art. 89.3 LIRPF).")
    if act["facturas_alquiler"]:
        r.warnings.append(f"{fmt_num(act['facturas_alquiler'])} € facturados a inquilinos no se cuentan como actividad, "
                          "porque sus rentas ya están en Inmuebles.")
    if ren["neto"] and ren["reduccion"]:
        r.warnings.append("La reducción por alquiler de vivienda no se resta aquí: la aplica cada comunero en su Renta "
                          "(art. 89.4 LIRPF).")
    if ren["imputada"]:
        r.warnings.append(f"Los días sin alquilar generan además {fmt_num(ren['imputada'])} € de imputación de rentas "
                          "inmobiliarias, que cada titular declara en su Renta por su parte.")
    if act["inversiones"]:
        r.warnings.append(f"Hay {fmt_num(act['inversiones'])} € en bienes de inversión: no son gasto del año. Indica su "
                          "amortización en «Amortizaciones».")
    r.warnings.append("En el mes siguiente al fin del plazo del 184 (febrero) la entidad notifica por escrito a cada "
                      "miembro su renta y sus retenciones (art. 70.2 RIRPF): puedes darles el PDF de esta página.")
    r.result = money(an + inn)
    r.result_type = "informativa"
    r.summary = f"Renta a atribuir {fmt_num(an + inn)} € entre {len(parts)} miembro(s)"
    return r


def must_file_184(user_id: int, year: int) -> bool:
    """Obligación del 184 con los datos registrados: actividad económica o rentas de más de 3.000 €."""
    act = activity(user_id, date(year, 1, 1), date(year, 12, 31))
    if act["ingresos"] or act["gastos"]:
        return True
    return rentals(user_id, year)["ingresos"] > MIN_184


