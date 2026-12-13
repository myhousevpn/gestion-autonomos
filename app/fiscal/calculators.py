"""Cálculo de los modelos AEAT a partir de las facturas registradas.

Cada calculadora devuelve un :class:`CalcResult` con:

* ``boxes``: lista de casillas (número, descripción, importe, sección).
* ``result`` y ``result_type``: importe final y si es a ingresar, a devolver, etc.
* ``tables``: detalles por tercero (111/190, 115/180, 347, 349).
* ``warnings``: avisos pedagógicos (datos que faltan, supuestos aplicados…).

IMPORTANTE: la numeración de casillas sigue los formularios vigentes de la AEAT
al escribir este código (diseños 2025-2026). Los formularios cambian casi cada
año, así que la app genera un **borrador** para copiar/contrastar en la Sede;
la presentación oficial se hace siempre en la AEAT.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from flask import current_app

from ..models import Invoice, TaxFiling, TaxProfile, money
from ..utils import period_range, quarter_range

ZERO = Decimal("0.00")


@dataclass
class Box:
    code: str
    label: str
    value: Decimal | str | int
    section: str = ""
    kind: str = "money"  # money | pct | int | text


@dataclass
class CalcResult:
    model: str
    year: int
    period: str
    boxes: list[Box] = field(default_factory=list)
    result: Decimal = ZERO
    result_type: str = "informativa"  # ingresar | devolver | compensar | cero | negativa | informativa
    tables: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    inputs: dict = field(default_factory=dict)
    summary: str = ""

    def add(self, code, label, value, section="", kind="money"):
        if kind == "money":
            value = money(value)
        self.boxes.append(Box(str(code), label, value, section, kind))
        return value

    def box(self, code) -> Decimal:
        for b in self.boxes:
            if b.code == str(code):
                return b.value
        return ZERO

    def to_dict(self) -> dict:
        def conv(v):
            return str(v) if isinstance(v, Decimal) else v

        return {
            "model": self.model, "year": self.year, "period": self.period,
            "result": str(self.result), "result_type": self.result_type, "summary": self.summary,
            "boxes": [{"code": b.code, "label": b.label, "value": conv(b.value), "section": b.section,
                       "kind": b.kind} for b in self.boxes],
            "tables": [{**t, "rows": [{k: conv(v) for k, v in r.items()} for r in t["rows"]]} for t in self.tables],
            "warnings": self.warnings,
            "inputs": {k: conv(v) for k, v in self.inputs.items()},
        }


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------
def _invoices(user_id: int, direction: str, start: date, end: date) -> list[Invoice]:
    q = Invoice.query.filter(Invoice.user_id == user_id, Invoice.direction == direction,
                             Invoice.issue_date >= start, Invoice.issue_date <= end)
    if direction == "emitida":
        q = q.filter(Invoice.status.in_(["emitida", "pagada"]))
    return q.order_by(Invoice.issue_date).all()


def _profile(user_id: int) -> TaxProfile | None:
    return TaxProfile.query.filter_by(user_id=user_id).first()


def _d(inputs: dict, key: str, default=ZERO) -> Decimal:
    from ..utils import parse_decimal

    return parse_decimal(inputs.get(key), default) if inputs else default


def _result_type(value: Decimal, quarter_last: bool = False) -> str:
    if value > 0:
        return "ingresar"
    if value == 0:
        return "cero"
    return "devolver" if quarter_last else "compensar"


SELF_ASSESSED = {"intracomunitaria", "isp"}


# ---------------------------------------------------------------------------
# 303 — IVA trimestral
# ---------------------------------------------------------------------------
RATE_BOXES = {Decimal("4"): ("01", "02", "03"), Decimal("10"): ("04", "05", "06"), Decimal("21"): ("07", "08", "09")}
OTHER_RATE_BOXES = ("150", "151", "152")


def _previous_303_to_compensate(user_id: int, year: int, period: str) -> Decimal:
    """Suggest pending quota from the previous period's 303 marked 'compensar'."""
    if not period.endswith("T"):
        return ZERO
    q = int(period[0])
    prev_year, prev_period = (year, f"{q - 1}T") if q > 1 else (year - 1, "4T")
    prev = TaxFiling.query.filter_by(user_id=user_id, model="303", year=prev_year, period=prev_period).first()
    if prev and prev.result_type == "compensar" and prev.result_amount is not None:
        return abs(Decimal(prev.result_amount))
    return ZERO


def calc_303(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    inputs = inputs or {}
    start, end = period_range(year, period)
    r = CalcResult("303", year, period, inputs=dict(inputs))
    S1, S2, S3, S4 = "IVA devengado", "IVA deducible", "Resultado", "Información adicional"

    issued = _invoices(user_id, "emitida", start, end)
    received = _invoices(user_id, "recibida", start, end)

    by_rate: dict[Decimal, dict] = defaultdict(lambda: {"base": ZERO, "vat": ZERO})
    other = {"base": ZERO, "vat": ZERO}
    surcharge = {"base": ZERO, "vat": ZERO}
    intracom_sales = exports = isp_sales = exempt_sales = ZERO
    for inv in issued:
        if inv.operation_kind == "nacional":
            for g in inv.vat_breakdown():
                tgt = by_rate[g["rate"]] if g["rate"] in RATE_BOXES else other
                tgt["base"] += g["base"]
                tgt["vat"] += g["vat"]
                if g["surcharge"]:
                    surcharge["base"] += g["base"]
                    surcharge["vat"] += g["surcharge"]
        elif inv.operation_kind == "intracomunitaria":
            intracom_sales += Decimal(inv.base_total)
        elif inv.operation_kind == "exportacion":
            exports += Decimal(inv.base_total)
        elif inv.operation_kind == "isp":
            isp_sales += Decimal(inv.base_total)
        elif inv.operation_kind in {"exenta", "no_sujeta"}:
            exempt_sales += Decimal(inv.base_total)

    devengado = ZERO
    for rate, (b, t, c) in RATE_BOXES.items():
        r.add(b, f"Régimen general {rate} % — base imponible", by_rate[rate]["base"], S1)
        r.add(t, "Tipo %", rate, S1, kind="pct")
        devengado += r.add(c, f"Régimen general {rate} % — cuota", by_rate[rate]["vat"], S1)
    if other["base"]:
        r.add(OTHER_RATE_BOXES[0], "Otros tipos (0 %, 2 %, 5 %…) — base", other["base"], S1)
        devengado += r.add(OTHER_RATE_BOXES[2], "Otros tipos — cuota", other["vat"], S1)
        r.warnings.append("Tienes operaciones a tipos distintos de 4/10/21 %. Revisa en el formulario de la AEAT "
                          "la casilla exacta del tipo aplicado.")

    # Adquisiciones intracomunitarias / ISP: autorrepercusión (devengado y deducible a la vez)
    ic_base = ic_vat = isp_base = isp_vat = ZERO
    for inv in received:
        if inv.operation_kind == "intracomunitaria":
            ic_base += Decimal(inv.base_total)
            ic_vat += Decimal(inv.vat_total)
        elif inv.operation_kind == "isp":
            isp_base += Decimal(inv.base_total)
            isp_vat += Decimal(inv.vat_total)
    r.add("10", "Adquisiciones intracomunitarias de bienes y servicios — base", ic_base, S1)
    devengado += r.add("11", "Adquisiciones intracomunitarias — cuota", ic_vat, S1)
    r.add("12", "Otras operaciones con inversión del sujeto pasivo — base", isp_base, S1)
    devengado += r.add("13", "Otras operaciones con ISP — cuota", isp_vat, S1)
    if surcharge["vat"]:
        r.add("16", "Recargo de equivalencia — base", surcharge["base"], S1)
        devengado += r.add("18", "Recargo de equivalencia — cuota", surcharge["vat"], S1)
    r.add("27", "Total cuota devengada", devengado, S1)

    # Deducible
    cur_base = cur_vat = inv_base = inv_vat = icd_base = icd_vat = icdi_base = icdi_vat = ZERO
    for inv in received:
        if not inv.deductible:
            continue
        pct = Decimal(inv.deductible_pct) / 100
        base = Decimal(inv.base_total) * pct
        vat = Decimal(inv.vat_total) * pct
        if inv.operation_kind == "intracomunitaria":
            if inv.is_investment_good:
                icdi_base += base; icdi_vat += vat
            else:
                icd_base += base; icd_vat += vat
        elif inv.operation_kind in {"nacional", "isp"}:
            if inv.is_investment_good:
                inv_base += base; inv_vat += vat
            else:
                cur_base += base; cur_vat += vat
    r.add("28", "Cuotas soportadas en operaciones interiores corrientes — base", cur_base, S2)
    deducible = r.add("29", "Cuotas soportadas en operaciones interiores corrientes — cuota", cur_vat, S2)
    r.add("30", "Operaciones interiores con bienes de inversión — base", inv_base, S2)
    deducible += r.add("31", "Operaciones interiores con bienes de inversión — cuota", inv_vat, S2)
    r.add("36", "Adquisiciones intracomunitarias de bienes y servicios corrientes — base", icd_base, S2)
    deducible += r.add("37", "Adquisiciones intracomunitarias corrientes — cuota", icd_vat, S2)
    r.add("38", "Adquisiciones intracomunitarias de bienes de inversión — base", icdi_base, S2)
    deducible += r.add("39", "Adquisiciones intracomunitarias de bienes de inversión — cuota", icdi_vat, S2)
    r.add("45", "Total a deducir", deducible, S2)

    res_rg = r.add("46", "Resultado régimen general (27 − 45)", devengado - deducible, S3)
    r.add("64", "Suma de resultados", res_rg, S3)
    r.add("65", "% atribuible a la Administración del Estado", Decimal("100"), S3, kind="pct")
    r.add("66", "Atribuible a la Administración del Estado", res_rg, S3)

    pending = _d(inputs, "compensar_anteriores", _previous_303_to_compensate(user_id, year, period))
    r.inputs["compensar_anteriores"] = pending
    applied = min(pending, max(res_rg, ZERO))
    r.add("110", "Cuotas a compensar pendientes de periodos anteriores", pending, S3)
    r.add("78", "Cuotas a compensar de periodos anteriores aplicadas en este periodo", applied, S3)
    r.add("87", "Cuotas a compensar pendientes de aplicar en periodos posteriores", pending - applied, S3)
    result = r.add("69", "Resultado (66 − 78)", res_rg - applied, S3)
    r.add("71", "Resultado de la liquidación", result, S3)

    r.add("59", "Entregas intracomunitarias de bienes y servicios", intracom_sales, S4)
    r.add("60", "Exportaciones y operaciones asimiladas", exports, S4)
    r.add("122", "Operaciones con inversión del sujeto pasivo (emitidas)", isp_sales, S4)
    r.add("124", "Operaciones exentas o no sujetas sin derecho a deducción", exempt_sales, S4)

    is_last = period == "4T" or period == "12"
    r.result = money(result)
    r.result_type = _result_type(r.result, is_last)
    if r.result_type == "devolver":
        r.warnings.append("En el último periodo del año puedes elegir entre solicitar la devolución o "
                          "compensar el saldo en el primer trimestre del año siguiente.")
    if pending:
        r.warnings.append("Se ha aplicado el saldo a compensar del periodo anterior. Ajústalo si no es correcto.")
    r.summary = (f"IVA devengado {devengado:.2f} € − IVA deducible {deducible:.2f} € "
                 f"= {res_rg:.2f} €")
    return r


# ---------------------------------------------------------------------------
# 390 — Resumen anual IVA
# ---------------------------------------------------------------------------
def calc_390(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    r = CalcResult("390", year, "0A", inputs=dict(inputs or {}))
    totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    labels: dict[str, str] = {}
    quarters = []
    for q in range(1, 5):
        q_res = calc_303(user_id, year, f"{q}T", {"compensar_anteriores": "0"})
        quarters.append(q_res)
        for b in q_res.boxes:
            if b.kind == "money":
                totals[b.code] += b.value
                labels.setdefault(b.code, b.label)
    S = "Resumen anual (suma de los cuatro 303)"
    for code in ["01", "03", "04", "06", "07", "09", "10", "11", "12", "13", "27", "28", "29", "30", "31",
                 "36", "37", "38", "39", "45", "46", "59", "60", "122", "124"]:
        if code in totals:
            r.add(code, labels[code], totals[code], S)

    start, end = date(year, 1, 1), date(year, 12, 31)
    volume = sum((Decimal(i.base_total) for i in _invoices(user_id, "emitida", start, end)), ZERO)
    r.add("108", "Volumen total de operaciones", volume, "Volumen de operaciones")
    r.tables.append({
        "title": "Resultado por trimestre", "columns": ["Periodo", "Devengado", "Deducible", "Resultado"],
        "keys": ["period", "devengado", "deducible", "resultado"],
        "rows": [{"period": q.period, "devengado": q.box("27"), "deducible": q.box("45"),
                  "resultado": q.box("46")} for q in quarters],
    })
    r.result = money(totals["46"])
    r.result_type = "informativa"
    r.summary = f"Volumen de operaciones {volume:.2f} € · resultado anual {r.result:.2f} €"
    r.warnings.append("El 390 es informativo: no se ingresa nada. Debe cuadrar con tus cuatro 303 presentados.")
    return r


# ---------------------------------------------------------------------------
# 130 — IRPF estimación directa
# ---------------------------------------------------------------------------
def _income_expense(user_id: int, start: date, end: date, profile: TaxProfile | None):
    issued = _invoices(user_id, "emitida", start, end)
    received = _invoices(user_id, "recibida", start, end)
    vat_is_cost = profile is not None and profile.regimen_iva in {"exento", "recargo_equivalencia"}
    income = sum((Decimal(i.base_total) for i in issued), ZERO)
    withholdings = sum((Decimal(i.irpf_total) for i in issued), ZERO)
    expenses = ZERO
    investments = ZERO
    for inv in received:
        if not inv.deductible:
            continue
        amount = inv.deductible_base + (inv.deductible_vat if vat_is_cost else ZERO)
        if inv.is_investment_good:
            investments += amount
        else:
            expenses += amount
    return money(income), money(expenses), money(withholdings), money(investments)


MINORACION = [(Decimal("9000"), Decimal("100")), (Decimal("10000"), Decimal("75")),
              (Decimal("11000"), Decimal("50")), (Decimal("12000"), Decimal("25"))]


def calc_130(user_id: int, year: int, period: str, inputs: dict | None = None, _depth: int = 0) -> CalcResult:
    inputs = inputs or {}
    profile = _profile(user_id)
    q = int(period[0])
    _, end = quarter_range(year, q)
    r = CalcResult("130", year, period, inputs=dict(inputs))
    S1, S2 = "Actividades económicas (acumulado desde el 1 de enero)", "Liquidación"

    income, expenses, withholdings, investments = _income_expense(user_id, date(year, 1, 1), end, profile)
    amortization = _d(inputs, "amortizaciones", ZERO)
    expenses += amortization
    simplified = (profile is None) or profile.regimen_irpf == "directa_simplificada"
    apply_dj = str(inputs.get("dificil_justificacion", "1" if simplified else "0")) in {"1", "true", "on"}
    dj = ZERO
    if simplified and apply_dj and income - expenses > 0:
        cfg = current_app.config
        dj = min((income - expenses) * Decimal(cfg["DIFICIL_JUSTIFICACION_PCT"]) / 100,
                 Decimal(cfg["DIFICIL_JUSTIFICACION_MAX"]))
        dj = money(dj)
    r.inputs.update({"amortizaciones": amortization, "dificil_justificacion": "1" if apply_dj else "0"})

    c01 = r.add("01", "Ingresos computables", income, S1)
    c02 = r.add("02", "Gastos fiscalmente deducibles" + (" (incl. 5 % difícil justificación)" if dj else ""),
                expenses + dj, S1)
    c03 = r.add("03", "Rendimiento neto (01 − 02)", c01 - c02, S1)
    c04 = r.add("04", "20 % del rendimiento neto (si es positivo)", max(c03, ZERO) * Decimal("0.20"), S1)

    prev_positive = ZERO
    prev_negative = ZERO
    if q > 1 and _depth < 4:
        for pq in range(1, q):
            prev = calc_130(user_id, year, f"{pq}T", {**inputs}, _depth=_depth + 1)
            v = prev.box("19")
            if v > 0:
                prev_positive += v
    c05 = r.add("05", "Pagos fraccionados de trimestres anteriores", prev_positive, S1)
    c06 = r.add("06", "Retenciones e ingresos a cuenta", withholdings, S1)
    c07 = r.add("07", "Pago fraccionado previo (04 − 05 − 06)", c04 - c05 - c06, S1)

    c12 = r.add("12", "Suma de pagos fraccionados previos (07 + 11)", c07, S2)
    minor = ZERO
    rna = Decimal(profile.rendimiento_neto_anterior) if profile and profile.rendimiento_neto_anterior is not None else None
    if rna is not None and c12 > 0:
        for limit, amount in MINORACION:
            if rna <= limit:
                minor = min(amount, c12)
                break
    c13 = r.add("13", "Minoración por aplicación de la deducción del art. 110.3.c) RIRPF", minor, S2)
    c14 = r.add("14", "Diferencia (12 − 13)", c12 - c13, S2)
    # Resultados negativos de trimestres anteriores pendientes de deducir
    if q > 1 and _depth < 4 and c14 > 0:
        carry = ZERO
        for pq in range(1, q):
            prev = calc_130(user_id, year, f"{pq}T", {**inputs}, _depth=_depth + 1)
            carry += prev.box("14") if prev.box("14") < 0 else ZERO
        prev_negative = min(abs(carry), c14)
    c15 = r.add("15", "A deducir: resultados negativos de trimestres anteriores", prev_negative, S2)
    c16 = r.add("16", "Deducción por adquisición de vivienda habitual (régimen transitorio)",
                _d(inputs, "deduccion_vivienda", ZERO), S2)
    c17 = r.add("17", "Total (14 − 15 − 16)", c14 - c15 - c16, S2)
    c18 = r.add("18", "A deducir: resultado de declaración anterior (complementaria)",
                _d(inputs, "complementaria", ZERO), S2)
    c19 = r.add("19", "Resultado de la declaración (17 − 18)", c17 - c18, S2)

    r.result = money(c19)
    r.result_type = "ingresar" if c19 > 0 else ("cero" if c19 == 0 else "negativa")
    if investments:
        r.warnings.append(f"Tienes {investments:.2f} € en bienes de inversión: no son gasto directo, sino que se "
                          "amortizan. Indica la amortización del periodo en el campo «Amortizaciones».")
    if r.result_type == "negativa":
        r.warnings.append("Resultado negativo: no se devuelve, se marca como «negativa» y se descuenta en los "
                          "siguientes trimestres del mismo año.")
    if profile and profile.rendimiento_neto_anterior is None:
        r.warnings.append("Indica en tu perfil fiscal el rendimiento neto del año anterior para aplicar la "
                          "minoración de la casilla 13 si te corresponde (≤ 12.000 €).")
    r.summary = f"Beneficio acumulado {c03:.2f} € × 20 % = {c04:.2f} €"
    return r


# ---------------------------------------------------------------------------
# 131 — IRPF módulos
# ---------------------------------------------------------------------------
def calc_131(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    inputs = inputs or {}
    start, end = period_range(year, period)
    r = CalcResult("131", year, period, inputs=dict(inputs))
    S = "Estimación objetiva (módulos)"
    rn = _d(inputs, "rendimiento_neto_modulos", ZERO)
    staff = str(inputs.get("asalariados", "0"))
    pct = {"0": Decimal("2"), "1": Decimal("3")}.get(staff, Decimal("4"))
    if str(inputs.get("agraria", "0")) in {"1", "on", "true"}:
        pct = Decimal("2")
    r.inputs.update({"rendimiento_neto_modulos": rn, "asalariados": staff})
    withholdings = sum((Decimal(i.irpf_total) for i in _invoices(user_id, "emitida", start, end)), ZERO)
    r.add("01", "Rendimiento neto previo anual (según módulos)", rn, S)
    r.add("02", "Porcentaje aplicable", pct, S, kind="pct")
    c03 = r.add("03", "Cuota (01 × 02)", rn * pct / 100, S)
    c04 = r.add("04", "Retenciones e ingresos a cuenta del trimestre", withholdings, S)
    c05 = r.add("05", "Pago fraccionado previo (03 − 04)", c03 - c04, S)
    deducciones = _d(inputs, "deducciones", ZERO)
    c06 = r.add("06", "Otras deducciones / complementaria", deducciones, S)
    res = r.add("07", "Resultado", c05 - c06, S)
    r.result = money(res)
    r.result_type = "ingresar" if res > 0 else ("cero" if res == 0 else "negativa")
    if not rn:
        r.warnings.append("Introduce el rendimiento neto previo calculado con los módulos de tu actividad "
                          "(Orden de módulos del año). Si tienes dudas, consúltalo con tu asesor.")
    r.summary = f"{rn:.2f} € × {pct} % − retenciones"
    return r


# ---------------------------------------------------------------------------
# 111 / 190 — retenciones de profesionales (y trabajo)
# ---------------------------------------------------------------------------
def _withholding_rows(user_id: int, start: date, end: date, rental: bool) -> list[dict]:
    rows: dict[tuple, dict] = {}
    for inv in _invoices(user_id, "recibida", start, end):
        if Decimal(inv.irpf_total) == 0:
            continue
        is_rental = inv.category == "alquiler"
        if is_rental != rental:
            continue
        key = ((inv.contact_nif or "").upper(), inv.contact_name or "")
        row = rows.setdefault(key, {"nif": key[0], "nombre": key[1], "base": ZERO, "retencion": ZERO,
                                    "facturas": 0, "catastral": (inv.contact.catastral_ref if inv.contact else "") or "",
                                    "direccion": (inv.contact.address if inv.contact else "") or ""})
        row["base"] += Decimal(inv.base_total)
        row["retencion"] += Decimal(inv.irpf_total)
        row["facturas"] += 1
    return sorted(rows.values(), key=lambda x: x["nombre"])


def calc_111(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    inputs = inputs or {}
    start, end = period_range(year, period)
    r = CalcResult("111", year, period, inputs=dict(inputs))
    rows = _withholding_rows(user_id, start, end, rental=False)
    S1, S2, S3 = "Rendimientos del trabajo (nóminas)", "Actividades económicas (profesionales)", "Total"
    n_trab = int(_d(inputs, "trabajo_perceptores", ZERO))
    b_trab = _d(inputs, "trabajo_base", ZERO)
    t_trab = _d(inputs, "trabajo_retenciones", ZERO)
    r.inputs.update({"trabajo_perceptores": n_trab, "trabajo_base": b_trab, "trabajo_retenciones": t_trab})
    r.add("01", "Nº de perceptores (trabajo)", n_trab, S1, kind="int")
    r.add("02", "Importe de las percepciones (trabajo)", b_trab, S1)
    c03 = r.add("03", "Importe de las retenciones (trabajo)", t_trab, S1)
    r.add("07", "Nº de perceptores (actividades económicas)", len(rows), S2, kind="int")
    r.add("08", "Importe de las percepciones (actividades económicas)", sum((x["base"] for x in rows), ZERO), S2)
    c09 = r.add("09", "Importe de las retenciones (actividades económicas)",
                sum((x["retencion"] for x in rows), ZERO), S2)
    c28 = r.add("28", "Suma de retenciones", c03 + c09, S3)
    res = r.add("30", "Resultado a ingresar", c28 - _d(inputs, "complementaria", ZERO), S3)
    r.tables.append({"title": "Perceptores (facturas recibidas con retención)",
                     "columns": ["NIF", "Nombre", "Facturas", "Base", "Retención"],
                     "keys": ["nif", "nombre", "facturas", "base", "retencion"], "rows": rows})
    r.result = money(res)
    r.result_type = "ingresar" if res > 0 else "cero"
    if res == 0:
        r.warnings.append("Sin retenciones en el periodo: no es obligatorio presentar el 111.")
    r.summary = f"{len(rows)} perceptores · retenciones {c28:.2f} €"
    return r


def calc_190(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    r = CalcResult("190", year, "0A", inputs=dict(inputs or {}))
    rows = _withholding_rows(user_id, date(year, 1, 1), date(year, 12, 31), rental=False)
    for x in rows:
        x["clave"] = "G"
    r.add("01", "Número total de perceptores", len(rows), "Resumen", kind="int")
    r.add("02", "Importe total de las percepciones", sum((x["base"] for x in rows), ZERO), "Resumen")
    r.add("03", "Importe total de las retenciones", sum((x["retencion"] for x in rows), ZERO), "Resumen")
    r.tables.append({"title": "Registro de perceptores", "columns": ["NIF", "Nombre", "Clave", "Base", "Retención"],
                     "keys": ["nif", "nombre", "clave", "base", "retencion"], "rows": rows})
    r.warnings.append("Clave G = actividades profesionales. Si tienes empleados, añade sus nóminas (clave A) "
                      "en el formulario de la AEAT.")
    r.summary = f"{len(rows)} perceptores en el año"
    return r


# ---------------------------------------------------------------------------
# 115 / 180 — retenciones alquiler
# ---------------------------------------------------------------------------
def calc_115(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    start, end = period_range(year, period)
    r = CalcResult("115", year, period, inputs=dict(inputs or {}))
    rows = _withholding_rows(user_id, start, end, rental=True)
    S = "Retenciones e ingresos a cuenta"
    r.add("01", "Nº de perceptores (arrendadores)", len(rows), S, kind="int")
    r.add("02", "Base de las retenciones (renta sin IVA)", sum((x["base"] for x in rows), ZERO), S)
    c03 = r.add("03", "Retenciones e ingresos a cuenta", sum((x["retencion"] for x in rows), ZERO), S)
    res = r.add("05", "Resultado a ingresar", c03 - _d(inputs or {}, "complementaria", ZERO), S)
    r.tables.append({"title": "Arrendadores", "columns": ["NIF", "Nombre", "Facturas", "Base", "Retención"],
                     "keys": ["nif", "nombre", "facturas", "base", "retencion"], "rows": rows})
    r.result = money(res)
    r.result_type = "ingresar" if res > 0 else "cero"
    r.summary = f"Alquileres: base {r.box('02'):.2f} € · retención {c03:.2f} €"
    return r


def calc_180(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    r = CalcResult("180", year, "0A", inputs=dict(inputs or {}))
    rows = _withholding_rows(user_id, date(year, 1, 1), date(year, 12, 31), rental=True)
    r.add("01", "Número total de perceptores", len(rows), "Resumen", kind="int")
    r.add("02", "Base de las retenciones", sum((x["base"] for x in rows), ZERO), "Resumen")
    r.add("03", "Retenciones e ingresos a cuenta", sum((x["retencion"] for x in rows), ZERO), "Resumen")
    r.tables.append({"title": "Arrendadores e inmuebles",
                     "columns": ["NIF", "Nombre", "Ref. catastral", "Dirección", "Base", "Retención"],
                     "keys": ["nif", "nombre", "catastral", "direccion", "base", "retencion"], "rows": rows})
    if any(not x["catastral"] for x in rows):
        r.warnings.append("Falta la referencia catastral de algún arrendador: añádela en la ficha del proveedor.")
    r.summary = f"{len(rows)} arrendadores"
    return r


# ---------------------------------------------------------------------------
# 349 — operaciones intracomunitarias
# ---------------------------------------------------------------------------
def default_intracom_key(inv: Invoice) -> str:
    services_cats = {"servicios", "servicios_profesionales", "software", "publicidad", "formacion"}
    is_service = inv.category in services_cats or inv.category is None
    if inv.direction == "emitida":
        return "S" if is_service else "E"
    return "I" if is_service else "A"


def calc_349(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    start, end = period_range(year, period)
    r = CalcResult("349", year, period, inputs=dict(inputs or {}))
    rows: dict[tuple, dict] = {}
    for direction in ("emitida", "recibida"):
        for inv in _invoices(user_id, direction, start, end):
            if inv.operation_kind != "intracomunitaria":
                continue
            key_code = inv.intracom_key or default_intracom_key(inv)
            k = ((inv.contact_nif or "").upper(), key_code)
            row = rows.setdefault(k, {"pais": inv.contact_country or "", "nif": k[0], "nombre": inv.contact_name,
                                      "clave": key_code, "base": ZERO})
            row["base"] += Decimal(inv.base_total)
    rows_l = sorted(rows.values(), key=lambda x: (x["clave"], x["nombre"] or ""))
    r.add("01", "Número total de operadores intracomunitarios", len(rows_l), "Resumen", kind="int")
    r.add("02", "Importe de las operaciones intracomunitarias", sum((x["base"] for x in rows_l), ZERO), "Resumen")
    r.tables.append({"title": "Operadores", "columns": ["País", "NIF-IVA", "Nombre", "Clave", "Base imponible"],
                     "keys": ["pais", "nif", "nombre", "clave", "base"], "rows": rows_l})
    if not rows_l:
        r.warnings.append("No hay operaciones intracomunitarias en este periodo: no tienes que presentar el 349.")
    r.summary = f"{len(rows_l)} operadores"
    return r


# ---------------------------------------------------------------------------
# 347 — operaciones con terceros > 3.005,06 €
# ---------------------------------------------------------------------------
THRESHOLD_347 = Decimal("3005.06")


def calc_347(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    r = CalcResult("347", year, "0A", inputs=dict(inputs or {}))
    profile = _profile(user_id)
    groups: dict[tuple, dict] = {}
    for direction, clave in (("recibida", "A"), ("emitida", "B")):
        if direction == "emitida" and profile and profile.is_modulos:
            continue  # en módulos solo se declaran las adquisiciones
        for inv in _invoices(user_id, direction, date(year, 1, 1), date(year, 12, 31)):
            if inv.operation_kind in {"intracomunitaria", "exportacion"}:
                continue  # ya declaradas en 349 / aduanas
            if Decimal(inv.irpf_total) != 0:
                continue  # ya declaradas en 190 / 180
            k = ((inv.contact_nif or "").upper(), clave)
            g = groups.setdefault(k, {"nif": k[0], "nombre": inv.contact_name, "clave": clave, "total": ZERO,
                                      "t1": ZERO, "t2": ZERO, "t3": ZERO, "t4": ZERO})
            amount = Decimal(inv.base_total) + Decimal(inv.vat_total) + Decimal(inv.surcharge_total)
            g["total"] += amount
            g[f"t{inv.quarter}"] += amount
    rows = [g for g in groups.values() if g["total"] > THRESHOLD_347]
    rows.sort(key=lambda x: (x["clave"], -x["total"]))
    r.add("01", "Número total de personas y entidades", len(rows), "Resumen", kind="int")
    r.add("02", "Importe total anual de las operaciones", sum((x["total"] for x in rows), ZERO), "Resumen")
    r.tables.append({"title": "Terceros que superan 3.005,06 € (IVA incluido)",
                     "columns": ["NIF", "Nombre", "Clave", "Total anual", "1T", "2T", "3T", "4T"],
                     "keys": ["nif", "nombre", "clave", "total", "t1", "t2", "t3", "t4"], "rows": rows})
    if not rows:
        r.warnings.append("Ningún cliente o proveedor supera 3.005,06 € este año: no tienes que presentar el 347.")
    missing = [x for x in rows if not x["nif"]]
    if missing:
        r.warnings.append("Hay terceros sin NIF. Complétalos: el 347 exige el NIF de cada declarado.")
    r.summary = f"{len(rows)} terceros por encima del umbral"
    return r


# ---------------------------------------------------------------------------
# 100 — Renta (resumen de actividad económica)
# ---------------------------------------------------------------------------
def calc_100(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    inputs = inputs or {}
    profile = _profile(user_id)
    r = CalcResult("100", year, "0A", inputs=dict(inputs))
    income, expenses, withholdings, investments = _income_expense(user_id, date(year, 1, 1), date(year, 12, 31), profile)
    amort = _d(inputs, "amortizaciones", ZERO)
    S1, S2 = "Rendimiento de la actividad económica", "Pagos a cuenta"
    r.add("I", "Ingresos íntegros de la actividad", income, S1)
    r.add("G", "Gastos fiscalmente deducibles", expenses, S1)
    r.add("A", "Amortizaciones", amort, S1)
    previo = r.add("RP", "Rendimiento neto previo", income - expenses - amort, S1)
    dj = ZERO
    if (profile is None or profile.regimen_irpf == "directa_simplificada") and previo > 0:
        cfg = current_app.config
        dj = min(previo * Decimal(cfg["DIFICIL_JUSTIFICACION_PCT"]) / 100, Decimal(cfg["DIFICIL_JUSTIFICACION_MAX"]))
    r.add("DJ", "Provisiones y gastos de difícil justificación (5 %, máx. 2.000 €)", dj, S1)
    rn = r.add("RN", "Rendimiento neto de la actividad", previo - dj, S1)

    pagos = ZERO
    model = "131" if profile and profile.is_modulos else "130"
    for q in range(1, 5):
        res = (calc_131 if model == "131" else calc_130)(user_id, year, f"{q}T", {})
        if res.result > 0:
            pagos += res.result
    filed = TaxFiling.query.filter_by(user_id=user_id, model=model, year=year, status="presentado").all()
    if filed:
        pagos = sum((Decimal(f.result_amount or 0) for f in filed if (f.result_amount or 0) > 0), ZERO)
    r.add("PF", f"Pagos fraccionados (modelo {model})", pagos, S2)
    r.add("RT", "Retenciones soportadas en tus facturas emitidas", withholdings, S2)
    r.result = money(rn)
    r.result_type = "informativa"
    r.warnings.append("Este es un resumen de tu actividad para contrastar con Renta WEB, donde se calcula la "
                      "cuota final teniendo en cuenta el resto de tus rentas y deducciones.")
    if investments:
        r.warnings.append("Incluye la amortización de tus bienes de inversión en el campo «Amortizaciones».")
    r.summary = f"Rendimiento neto de la actividad: {rn:.2f} €"
    return r


# ---------------------------------------------------------------------------
# 036 — censal (resumen de datos)
# ---------------------------------------------------------------------------
def calc_036(user_id: int, year: int, period: str = "AL", inputs: dict | None = None) -> CalcResult:
    from .ccaa import CCAA

    p = _profile(user_id)
    r = CalcResult("036", year, period, inputs=dict(inputs or {}))
    S = "Datos censales registrados en la app"
    regimes = {"directa_simplificada": "Estimación directa simplificada", "directa_normal": "Estimación directa normal",
               "modulos": "Estimación objetiva (módulos)"}
    iva = {"general": "Régimen general", "simplificado": "Régimen simplificado",
           "recargo_equivalencia": "Recargo de equivalencia", "exento": "Exento"}
    if p:
        for code, label, value in [
            ("NIF", "NIF", p.nif or "—"), ("NOM", "Apellidos y nombre / razón social", p.nombre_fiscal or "—"),
            ("DOM", "Domicilio fiscal", ", ".join(filter(None, [p.direccion, p.codigo_postal, p.municipio, p.provincia])) or "—"),
            ("CA", "Comunidad autónoma", CCAA.get(p.comunidad_autonoma, "—")),
            ("IAE", "Epígrafe IAE", p.epigrafe_iae or "—"), ("ACT", "Actividad", p.actividad or "—"),
            ("FAL", "Fecha de alta", p.fecha_alta.strftime("%d/%m/%Y") if p.fecha_alta else "—"),
            ("IRPF", "Régimen IRPF", regimes.get(p.regimen_irpf, p.regimen_irpf)),
            ("IVA", "Régimen IVA", iva.get(p.regimen_iva, p.regimen_iva)),
            ("ROI", "Registro de Operadores Intracomunitarios", "Sí" if p.obligado_349 else "No"),
            ("RET", "Obligado a retener (111/115)", "Sí" if (p.obligado_111 or p.obligado_115) else "No"),
        ]:
            r.add(code, label, value, S, kind="text")
    if not p or not p.complete:
        r.warnings.append("Completa tu perfil fiscal en Ajustes para ver el resumen censal completo.")
    r.warnings.append("Recuerda: cualquier cambio de estos datos se comunica con un 036 de modificación en el plazo de un mes.")
    r.summary = "Resumen censal"
    return r


CALCULATORS = {
    "303": calc_303, "390": calc_390, "130": calc_130, "131": calc_131, "111": calc_111, "190": calc_190,
    "115": calc_115, "180": calc_180, "349": calc_349, "347": calc_347, "100": calc_100, "036": calc_036,
}


def calculate(model: str, user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    fn = CALCULATORS[model]
    return fn(user_id, year, period, inputs or {})
