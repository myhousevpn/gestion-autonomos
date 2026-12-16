"""Libros e informes contables: diario, mayor, sumas y saldos, balance, pérdidas y ganancias y cuadre con la AEAT."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from ..extensions import db
from ..models import Invoice, JournalEntry, JournalLine, TaxFiling, money
from ..utils import fmt_eur as _eur
from . import engine, pgc

ZERO = Decimal("0.00")
D = Decimal
NO_STATEMENT = ("cierre", "apertura")  # los estados se calculan sin cierre/apertura (los saldos continúan)


def accounting_used(user_id: int, year: int) -> bool:
    """La sociedad lleva la contabilidad en la app ese año (hay asientos con gastos o ingresos)."""
    return db.session.query(JournalLine.id).join(JournalEntry).filter(
        JournalEntry.user_id == user_id, JournalEntry.year == year,
        JournalEntry.kind.notin_(["cierre", "apertura", "regularizacion"]),
        (JournalLine.account.like("6%") | JournalLine.account.like("7%"))).first() is not None


# ---------------------------------------------------------------------------
# Diario y mayor
# ---------------------------------------------------------------------------
def journal(user_id: int, year: int, start: date | None = None, end: date | None = None, account: str = "",
            text: str = "", kind: str = "") -> list[dict]:
    custom = engine.custom_accounts(user_id)
    nums = engine.numbering(user_id, year)
    out = []
    for e in engine.ordered_entries(user_id, year):
        if start and e.date < start or end and e.date > end:
            continue
        if kind and e.kind != kind:
            continue
        if account and not any(ln.account.startswith(account) for ln in e.lines):
            continue
        if text and text.lower() not in (e.concept + " " + (e.document_ref or "") + " " +
                                         " ".join(ln.description or "" for ln in e.lines)).lower():
            continue
        out.append(engine.entry_dict(e, nums.get(e.id), custom))
    return out


def ledger(user_id: int, year: int, account: str) -> dict:
    """Libro mayor de una cuenta (o de todas las que empiezan por ese código) con saldo acumulado."""
    account = pgc.normalize(account)
    if not account:
        raise engine.AccountingError("Indica una cuenta.")
    custom = engine.custom_accounts(user_id)
    nums = engine.numbering(user_id, year)
    start, end = date(year, 1, 1), date(year, 12, 31)
    has_opening = JournalEntry.query.filter_by(user_id=user_id, year=year, kind="apertura").first() is not None
    opening = ZERO
    if not has_opening:
        for acc, (d, c) in engine.balances(user_id, None, date(year - 1, 12, 31), NO_STATEMENT).items():
            if acc.startswith(account) and not pgc.is_pyg(acc):
                opening += d - c
    rows = (db.session.query(JournalLine, JournalEntry).join(JournalEntry)
            .filter(JournalEntry.user_id == user_id, JournalEntry.year == year,
                    JournalLine.account.like(f"{account}%"))
            .all())
    rows.sort(key=lambda t: (t[1].date, engine.KIND_ORDER.get(t[1].kind, 1), t[1].id, t[0].position))
    running = opening
    moves = []
    td = tc = ZERO
    for ln, e in rows:
        running += D(ln.debit) - D(ln.credit)
        td += D(ln.debit)
        tc += D(ln.credit)
        moves.append({"fecha": e.date, "asiento": nums.get(e.id), "asiento_id": e.id, "concepto": e.concept,
                      "cuenta": ln.account, "descripcion": ln.description or "", "debe": D(ln.debit),
                      "haber": D(ln.credit), "saldo": running, "tipo": e.kind})
    return {"cuenta": account, "nombre": pgc.name_of(account, custom) or "", "ejercicio": year,
            "saldo_inicial": opening, "movimientos": moves, "total_debe": td, "total_haber": tc,
            "saldo_final": running, "naturaleza_acreedora": pgc.credit_nature(account),
            "periodo": (start, end)}


def trial_balance(user_id: int, year: int, end: date | None = None, before_closing: bool = True,
                  level: int = 0) -> dict:
    """Balance de comprobación de sumas y saldos. ``level`` agrupa por 3 dígitos (3) o muestra subcuentas (0)."""
    end = end or date(year, 12, 31)
    custom = engine.custom_accounts(user_id)
    excl = ("cierre", "regularizacion") if before_closing else ()
    bal = engine.balances(user_id, date(year, 1, 1), end, excl, year=year)
    has_opening = JournalEntry.query.filter_by(user_id=user_id, year=year, kind="apertura").first() is not None
    if not has_opening:  # saldos que vienen de años sin cerrar
        prior_result = ZERO
        opening: dict[str, Decimal] = {}
        for acc, (d, c) in engine.balances(user_id, None, date(year - 1, 12, 31), NO_STATEMENT).items():
            if pgc.is_pyg(acc):
                prior_result += c - d  # resultado de años sin regularizar: pendiente en la 129
                continue
            opening[acc] = opening.get(acc, ZERO) + d - c
        if prior_result:
            opening["129"] = opening.get("129", ZERO) - prior_result
        for acc, s in opening.items():
            if s == 0:
                continue
            od, oc = bal.get(acc, (ZERO, ZERO))
            bal[acc] = (od + (s if s > 0 else ZERO), oc + (-s if s < 0 else ZERO))
    grouped: dict[str, list] = {}
    for acc, (d, c) in bal.items():
        key = acc[:level] if level else acc
        g = grouped.setdefault(key, [ZERO, ZERO])
        g[0] += d
        g[1] += c
    rows = []
    for acc in sorted(grouped):
        d, c = grouped[acc]
        if d == 0 and c == 0:
            continue
        s = d - c
        rows.append({"cuenta": acc, "nombre": pgc.name_of(acc, custom), "debe": d, "haber": c,
                     "saldo_deudor": s if s > 0 else ZERO, "saldo_acreedor": -s if s < 0 else ZERO})
    tot = {k: sum((r[k] for r in rows), ZERO) for k in ("debe", "haber", "saldo_deudor", "saldo_acreedor")}
    return {"ejercicio": year, "hasta": end, "filas": rows, "totales": tot,
            "cuadra": tot["debe"] == tot["haber"] and tot["saldo_deudor"] == tot["saldo_acreedor"]}


# ---------------------------------------------------------------------------
# Cuentas anuales (modelo de pymes) con casillas del 200
# ---------------------------------------------------------------------------
def _resolve(lines, leaf_values: dict) -> list[dict]:
    values = dict(leaf_values)
    spec = {k: s for k, _b, _l, _lv, s in lines}

    def val(k):
        if k in values:
            return values[k]
        s = spec.get(k)
        if isinstance(s, str) and s.startswith("sum:"):
            values[k] = sum((val(x) for x in s[4:].split(",")), ZERO)
            return values[k]
        values[k] = ZERO
        return ZERO

    return [{"clave": k, "casilla": b, "partida": l, "nivel": lv, "importe": money(val(k)),
             "es_total": isinstance(s, str)} for k, b, l, lv, s in lines]


def pyg_values(user_id: int, start: date, end: date, exclude_tax: bool = False) -> tuple[dict, dict]:
    """(importes por partida, detalle por cuenta) de la cuenta de pérdidas y ganancias entre dos fechas."""
    bal = engine.balances(user_id, start, end, ("cierre", "apertura", "regularizacion"))
    leaves: dict[str, Decimal] = {}
    detail: dict[str, list] = {}
    for acc, (d, c) in bal.items():
        if not pgc.is_pyg(acc):
            continue
        if exclude_tax and acc.startswith(("630", "633", "638")):
            continue
        key = pgc.pyg_slot(acc)
        leaves[key] = leaves.get(key, ZERO) + (c - d)
        detail.setdefault(key, []).append((acc, c - d))
    return leaves, detail


def income_statement(user_id: int, year: int, end: date | None = None, compare: bool = True) -> dict:
    end = end or date(year, 12, 31)
    custom = engine.custom_accounts(user_id)
    leaves, detail = pyg_values(user_id, date(year, 1, 1), end)
    rows = _resolve(pgc.PYG, leaves)
    prev = {}
    if compare:
        pl, _ = pyg_values(user_id, date(year - 1, 1, 1), date(year - 1, 12, 31))
        prev = {r["clave"]: r["importe"] for r in _resolve(pgc.PYG, pl)}
    for r in rows:
        r["anterior"] = prev.get(r["clave"], ZERO)
        r["cuentas"] = [{"cuenta": a, "nombre": pgc.name_of(a, custom), "importe": money(v)}
                        for a, v in sorted(detail.get(r["clave"], [])) if v]
    by = {r["clave"]: r["importe"] for r in rows}
    return {"ejercicio": year, "hasta": end, "filas": rows, "resultado": by["RDO"],
            "resultado_antes_impuestos": by["RAI"], "cifra_negocios": by["P01"], "impuesto": by["P19"]}


def balance_sheet(user_id: int, year: int, end: date | None = None) -> dict:
    end = end or date(year, 12, 31)
    custom = engine.custom_accounts(user_id)
    # Todo el histórico sin cierres ni aperturas (los saldos continúan de un año a otro). La regularización de
    # años anteriores sí cuenta (lleva su resultado a la 129); la de este año no (el resultado se ve aparte).
    bal = engine.balances(user_id, None, end, ("cierre", "apertura"))
    own_reg = JournalEntry.query.filter_by(user_id=user_id, source=f"reg:{year}").first()
    if own_reg:
        for ln in own_reg.lines:
            d0, c0 = bal.get(ln.account, (ZERO, ZERO))
            bal[ln.account] = (d0 - D(ln.debit), c0 - D(ln.credit))
    act: dict[str, Decimal] = {}
    pas: dict[str, Decimal] = {}
    det: dict[tuple, list] = {}
    pyg_current = ZERO
    pyg_previous = ZERO
    start = date(year, 1, 1)
    cur = engine.balances(user_id, start, end, ("cierre", "apertura", "regularizacion"))
    for acc, (d, c) in bal.items():
        s = d - c
        if pgc.is_pyg(acc):
            cd, cc = cur.get(acc, (ZERO, ZERO))
            pyg_current += cc - cd
            pyg_previous += (c - d) - (cc - cd)
            continue
        if s == 0:
            continue
        side, key = pgc.balance_slot(acc, s)
        if side == "A":
            act[key] = act.get(key, ZERO) + s
        else:
            pas[key] = pas.get(key, ZERO) - s
        det.setdefault((side, key), []).append((acc, s if side == "A" else -s))
    # Resultado: el de este año va a «Resultado del ejercicio»; el de años anteriores no regularizados, a
    # «Resultados de ejercicios anteriores» (hasta que se cierre el ejercicio y la junta lo aplique).
    pas["RDO"] = pas.get("RDO", ZERO) + pyg_current
    if pyg_previous:
        pas["REA"] = pas.get("REA", ZERO) + pyg_previous
    a_rows = _resolve(pgc.BALANCE_ACTIVO, act)
    p_rows = _resolve(pgc.BALANCE_PASIVO, pas)
    for side, rows in (("A", a_rows), ("P", p_rows)):
        for r in rows:
            r["cuentas"] = [{"cuenta": a, "nombre": pgc.name_of(a, custom), "importe": money(v)}
                            for a, v in sorted(det.get((side, r["clave"]), [])) if v]
    ta = next(r["importe"] for r in a_rows if r["clave"] == "TA")
    tp = next(r["importe"] for r in p_rows if r["clave"] == "TPP")
    return {"ejercicio": year, "hasta": end, "activo": a_rows, "pasivo": p_rows, "total_activo": ta,
            "total_pasivo": tp, "cuadra": ta == tp, "diferencia": ta - tp,
            "resultado_ejercicio": pyg_current, "resultados_anteriores_sin_cerrar": pyg_previous}


def nondeductible_total(user_id: int, start: date, end: date) -> Decimal:
    rows = (db.session.query(JournalLine).join(JournalEntry)
            .filter(JournalEntry.user_id == user_id, JournalEntry.date.between(start, end),
                    JournalEntry.kind.notin_(["cierre", "apertura", "regularizacion"]),
                    JournalLine.nondeductible.is_(True)).all())
    return money(sum((D(ln.debit) - D(ln.credit) for ln in rows if pgc.is_pyg(ln.account)), ZERO))


# ---------------------------------------------------------------------------
# Cuadre con la AEAT
# ---------------------------------------------------------------------------
def _check(ok, title, detail, level="ok", link=None):
    return {"ok": bool(ok), "titulo": title, "detalle": detail, "nivel": "ok" if ok else level, "enlace": link}


def reconciliation(user_id: int, year: int) -> list[dict]:
    """Comprueba que la contabilidad cuadra por dentro y con los modelos de la AEAT."""
    from ..fiscal.calculators import calc_303, _saved_inputs
    from ..utils import quarter_range

    checks = []
    tb = trial_balance(user_id, year)
    checks.append(_check(tb["cuadra"], "El diario cuadra",
                         f"Debe {_eur(tb['totales']['debe'])} = Haber {_eur(tb['totales']['haber'])}" if tb["cuadra"]
                         else "Las sumas del Debe y del Haber no coinciden: revisa los asientos.", "error"))
    bs = balance_sheet(user_id, year)
    checks.append(_check(bs["cuadra"], "El balance cuadra (activo = patrimonio neto + pasivo)",
                         f"Activo {_eur(bs['total_activo'])} · Patrimonio neto y pasivo {_eur(bs['total_pasivo'])}",
                         "error"))
    if bs["resultados_anteriores_sin_cerrar"]:
        checks.append(_check(False, "Hay ejercicios anteriores sin cerrar",
                             "Su resultado se muestra en «Resultados de ejercicios anteriores». Cierra esos años en "
                             "Contabilidad → Cierre.", "aviso"))
    # Facturas sin asiento
    start, end = date(year, 1, 1), date(year, 12, 31)
    sources = {s for (s,) in db.session.query(JournalEntry.source).filter(
        JournalEntry.user_id == user_id, JournalEntry.source.like("inv:%")).all()}
    missing = 0
    for inv in Invoice.query.filter(Invoice.user_id == user_id).all():
        valid = (inv.direction == "emitida" and inv.status in {"emitida", "pagada"}) or \
                (inv.direction == "recibida" and inv.status not in {"borrador", "anulada"})
        if valid and start <= engine.invoice_date(inv) <= end and f"inv:{inv.id}" not in sources:
            missing += 1
    checks.append(_check(missing == 0, "Todas las facturas están contabilizadas",
                         "Ninguna pendiente." if not missing else f"{missing} factura(s) sin asiento: pulsa "
                         "«Actualizar asientos automáticos».", "aviso"))
    # IVA por trimestre: 477 y 472 de los asientos de facturas frente a las casillas 27 y 45 del 303
    for q in range(1, 5):
        qs, qe = quarter_range(year, q)
        if qs > date.today():
            continue
        acc_rep = acc_sop = ZERO
        rows = (db.session.query(JournalLine).join(JournalEntry)
                .filter(JournalEntry.user_id == user_id, JournalEntry.kind == "factura",
                        JournalEntry.date.between(qs, qe)).all())
        for ln in rows:
            if ln.account.startswith("477"):
                acc_rep += D(ln.credit) - D(ln.debit)
            elif ln.account.startswith("472"):
                acc_sop += D(ln.debit) - D(ln.credit)
        r303 = calc_303(user_id, year, f"{q}T", _saved_inputs(user_id, "303", year, f"{q}T"))
        dev, ded = r303.box("27"), r303.box("45")
        ok = abs(acc_rep - dev) < D("0.05") and abs(acc_sop - ded) < D("0.05")
        checks.append(_check(ok, f"IVA del {q}.º trimestre cuadra con el 303",
                             f"Contabilidad: repercutido {_eur(acc_rep)} y soportado deducible {_eur(acc_sop)}. "
                             f"Modelo 303: devengado (27) {_eur(dev)} y a deducir (45) {_eur(ded)}."
                             + ("" if ok else " La diferencia suele venir de regularizaciones, prorrata o IVA "
                                "deducido en otro trimestre: revísalo."), "aviso"))
        settled = JournalEntry.query.filter_by(user_id=user_id, source=f"iva:{year}:{q}").first()
        nothing = not settled and abs(acc_rep) < D("0.005") and abs(acc_sop) < D("0.005")
        if qe < date.today():
            checks.append(_check(settled is not None or nothing, f"IVA del {q}.º trimestre liquidado en la contabilidad",
                                 "Asiento de liquidación hecho." if settled else (
                                     "Sin IVA en el trimestre: no hay nada que liquidar." if nothing else
                                     "Falta el asiento que lleva el IVA a la 4750 (a pagar) o la 4700 (a compensar): "
                                     "Contabilidad → Cierre → Liquidar IVA."), "aviso"))
    # Modelos presentados sin pago contabilizado
    filed = TaxFiling.query.filter(TaxFiling.user_id == user_id, TaxFiling.status == "presentado",
                                   TaxFiling.model.in_(list(engine.FILING_ACCOUNTS))).all()
    no_pay = [f for f in filed if f.presented_at and f.presented_at.year == year and (f.result_amount or 0) > 0
              and not JournalEntry.query.filter_by(user_id=user_id, source=f"filing:{f.id}").first()]
    checks.append(_check(not no_pay, "Pagos de modelos presentados contabilizados",
                         "Todos los modelos pagados tienen su asiento." if not no_pay else
                         ", ".join(f"{f.model} {f.period}" for f in no_pay) + " sin asiento de pago.", "aviso"))
    # Retenciones practicadas (4751) frente a 111 + 115 + 123
    if year < date.today().year or date.today().month > 1:
        r4751 = ZERO
        for acc, (d, c) in engine.balances(user_id, start, end, ("cierre", "apertura", "regularizacion")).items():
            if acc.startswith("4751"):
                r4751 += c
        from ..fiscal.calculators import calculate

        declared = ZERO
        for model in ("111", "115", "123"):
            for q in range(1, 5):
                if quarter_range(year, q)[0] > date.today():
                    continue
                try:
                    declared += calculate(model, user_id, year, f"{q}T",
                                          _saved_inputs(user_id, model, year, f"{q}T")).result
                except Exception:  # noqa: BLE001 - un modelo sin datos no rompe el cuadre
                    pass
        ok = abs(r4751 - declared) < D("0.05")
        checks.append(_check(ok, "Retenciones practicadas cuadran con 111, 115 y 123",
                             f"Contabilidad (4751, Haber): {_eur(r4751)} · Modelos: {_eur(declared)}.", "aviso"))
    # Resultado contable frente a la estimación del 200
    inc = income_statement(user_id, year, compare=False)
    checks.append(_check(True, "Resultado contable del año",
                         f"Resultado antes de impuestos [00325]: {_eur(inc['resultado_antes_impuestos'])} · "
                         f"Resultado del ejercicio [00500]: {_eur(inc['resultado'])}. Es el punto de partida del "
                         "modelo 200."))
    return checks
