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
from . import sociedades as soc
from ..utils import PF_PERIODS, period_range, quarter_range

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
    official_codes: bool = True  # False: las referencias no son números de casilla (IGIC, IPSI, 369, 720, 721)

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
            "warnings": self.warnings, "casillas_oficiales": self.official_codes,
            "inputs": {k: conv(v) for k, v in self.inputs.items()},
        }


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------
def _invoices(user_id: int, direction: str, start: date, end: date) -> list[Invoice]:
    """Facturas del periodo. Las emitidas se imputan por la fecha de la operación (devengo del IVA, art. 75 LIVA,
    y del IRPF): si no consta, por la de expedición. Las recibidas, por la fecha de la factura (recepción)."""
    from sqlalchemy import func

    q = Invoice.query.filter(Invoice.user_id == user_id, Invoice.direction == direction)
    if direction == "emitida":
        when = func.coalesce(Invoice.operation_date, Invoice.issue_date)
        q = q.filter(Invoice.status.in_(["emitida", "pagada"]), when >= start, when <= end)
    else:
        q = q.filter(Invoice.status != "borrador", Invoice.issue_date >= start, Invoice.issue_date <= end)
    return q.order_by(Invoice.issue_date, Invoice.id).all()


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
# 303 — IVA trimestral (diseño 2026)
# ---------------------------------------------------------------------------
D = Decimal
# tipo de IVA → (base, tipo, cuota) en el 303
RATE_BOXES = {D("4"): ("01", "02", "03"), D("10"): ("04", "05", "06"), D("21"): ("07", "08", "09")}
EXTRA_RATE_BOXES = {D("0"): ("150", "152"), D("2"): ("165", "167"), D("5"): ("153", "155"), D("7.5"): ("153", "155")}
# tipo de recargo de equivalencia → (base, cuota)
RE_BOXES = {D("5.2"): ("22", "24"), D("1.4"): ("19", "21"), D("1.75"): ("156", "158"), D("0.5"): ("168", "170")}
RE_OTHER = ("16", "18")


def _pending_after(user_id: int, year: int, period: str) -> Decimal:
    """Quota left to compensate after a given 303 (its own negative result + its box 87)."""
    import json as _json

    f = TaxFiling.query.filter_by(user_id=user_id, model="303", year=year, period=period).first()
    if f and f.status == "presentado":
        pending = abs(Decimal(f.result_amount or 0)) if f.result_type == "compensar" else ZERO
        try:
            boxes = {b["code"]: b["value"] for b in _json.loads(f.data_json or "{}").get("boxes", [])}
            pending += Decimal(str(boxes.get("87", "0")))
        except (ValueError, TypeError):
            pass
        return pending
    if not period.endswith("T"):
        return ZERO
    if period == "4T" and f is None and not _has_invoices(user_id, year):
        return ZERO  # año sin actividad en la app: no hay nada que arrastrar (y aquí se corta la cadena hacia atrás)
    prev = calc_303(user_id, year, period, {})
    return (abs(prev.result) if prev.result_type == "compensar" else ZERO) + prev.box("87")


def _has_invoices(user_id: int, year: int) -> bool:
    return Invoice.query.filter(Invoice.user_id == user_id, Invoice.issue_date >= date(year, 1, 1),
                                Invoice.issue_date <= date(year, 12, 31), Invoice.status != "borrador").first() is not None


def _box_of_last_303(user_id: int, year: int, calc, code: str) -> Decimal:
    """Casilla del último 303 del año: la presentada si consta, y si no la calculada."""
    import json as _json

    f = TaxFiling.query.filter_by(user_id=user_id, model="303", year=year, period=calc.period,
                                  status="presentado").first()
    if f:
        try:
            boxes = {b["code"]: b["value"] for b in _json.loads(f.data_json or "{}").get("boxes", [])}
            if code in boxes:
                return Decimal(str(boxes[code]))
        except (ValueError, TypeError):
            pass
    return calc.box(code)


def _previous_303_to_compensate(user_id: int, year: int, period: str) -> Decimal:
    """Cuotas a compensar que vienen de los 303 anteriores (casilla 110).

    El saldo es el resultado «a compensar» del periodo anterior más lo que le quedó sin aplicar (su casilla 87).
    El 1T lo toma del 4T del año anterior: el saldo no se pierde al cambiar de ejercicio.
    """
    if not period.endswith("T"):
        return ZERO
    q = int(period[0])
    if q == 1:
        return _pending_after(user_id, year - 1, "4T")
    return _pending_after(user_id, year, f"{q - 1}T")


def _is_service(inv: Invoice) -> bool:
    key = inv.intracom_key or default_intracom_key(inv)
    return key in {"S", "I"}


def iva_breakdown(user_id: int, start: date, end: date) -> dict:
    """Aggregate every VAT concept of a period (shared by 303 and 390)."""
    agg: dict[str, Decimal] = defaultdict(lambda: ZERO)

    def add(key, value):
        agg[key] += Decimal(value)

    for inv in _invoices(user_id, "emitida", start, end):
        kind = inv.operation_kind
        if (inv.tax_kind or "IVA") != "IVA":
            continue  # IGIC o IPSI: fuera del territorio del IVA (modelos 420 o IPSI)
        if kind == "oss":
            add("vol_oss", inv.base_total)  # ventanilla única: no sujeta en España (casilla 123 del 303, 126 del 390)
            continue
        if kind == "nacional":
            rect = inv.invoice_type.startswith("R")
            for g in inv.vat_breakdown():
                rate = D(g["rate"]).normalize()
                if rect:
                    add("dev_mod_base", g["base"]); add("dev_mod_cuota", g["vat"])
                else:
                    add(f"dev_base_{rate}", g["base"]); add(f"dev_cuota_{rate}", g["vat"])
                if g["surcharge"]:
                    sr = D(g["surcharge_rate"]).normalize()
                    if rect:
                        add("re_mod_base", g["base"]); add("re_mod_cuota", g["surcharge"])
                    else:
                        add(f"re_base_{sr}", g["base"]); add(f"re_cuota_{sr}", g["surcharge"])
            add("vol_rg", inv.base_total)
        elif kind == "intracomunitaria":
            add("vol_intracom", inv.base_total)
        elif kind == "exportacion":
            add("vol_export", inv.base_total)
        elif kind == "isp":
            add("vol_isp_emitidas", inv.base_total)
        elif kind == "exenta":
            add("vol_exentas", inv.base_total)
        elif kind == "no_sujeta":
            add("vol_no_sujetas", inv.base_total)

    for inv in _invoices(user_id, "recibida", start, end):
        kind = inv.operation_kind
        pct = D(inv.deductible_pct) / 100 if inv.deductible else ZERO
        if (inv.tax_kind or "IVA") != "IVA":
            continue  # el IGIC o el IPSI soportado no se deduce en el 303
        if kind == "intracomunitaria":
            sub = "serv" if _is_service(inv) else ("inv" if inv.is_investment_good else "bienes")
            for g in inv.vat_breakdown():
                rate = D(g["rate"]).normalize()
                add(f"aic_{'serv' if sub == 'serv' else 'bienes'}_base_{rate}", g["base"])
                add(f"aic_{'serv' if sub == 'serv' else 'bienes'}_cuota_{rate}", g["vat"])
                add(f"ded_aic_{sub}_base_{rate}", D(g["base"]) * pct)
                add(f"ded_aic_{sub}_cuota_{rate}", D(g["vat"]) * pct)
        elif kind == "exportacion" and not inv.is_service:
            # Importación de bienes: el IVA liquidado en aduana se deduce con el DUA (casillas 32-35 del 303).
            if not inv.is_dua:
                add("imp_sin_dua", inv.vat_total)
                continue
            sub = "inv" if inv.is_investment_good else "corr"
            for g in inv.vat_breakdown():
                rate = D(g["rate"]).normalize()
                add(f"ded_imp_{sub}_base_{rate}", D(g["base"]) * pct)
                add(f"ded_imp_{sub}_cuota_{rate}", D(g["vat"]) * pct)
        elif kind in {"nacional", "isp", "exportacion"}:
            if kind in {"isp", "exportacion"}:
                # ISP interior o servicio prestado por un empresario no establecido en la UE (art. 84.Uno.2º LIVA)
                add("isp_base", inv.base_total); add("isp_cuota", inv.vat_total)
            sub = "inv" if inv.is_investment_good else "corr"
            # Abono o factura rectificativa de un proveedor: corrige una deducción ya practicada y va, con su
            # signo, a «Rectificación de deducciones» (casillas 40-41 del 303 y 639-62 del 390), no a las de
            # cuotas soportadas, que no admiten importes negativos.
            rect = (inv.invoice_type or "").startswith("R") or D(inv.base_total) < 0
            for g in inv.vat_breakdown():
                rate = D(g["rate"]).normalize()
                if rect:
                    add("ded_rect_base", D(g["base"]) * pct)
                    add("ded_rect_cuota", D(g["vat"]) * pct)
                else:
                    add(f"ded_int_{sub}_base_{rate}", D(g["base"]) * pct)
                    add(f"ded_int_{sub}_cuota_{rate}", D(g["vat"]) * pct)
            if not inv.deductible or pct < 1:
                add("no_deducible_base", D(inv.base_total) * (1 - pct))
    return {k: money(v) for k, v in agg.items()}


def _sum(agg: dict, prefix: str) -> Decimal:
    return money(sum((v for k, v in agg.items() if k.startswith(prefix)), ZERO))


def calc_303(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    inputs = inputs or {}
    start, end = period_range(year, period)
    r = CalcResult("303", year, period, inputs=dict(inputs))
    S1, S2, S3, S4 = "IVA devengado", "IVA deducible", "Resultado", "Información adicional"
    a = iva_breakdown(user_id, start, end)
    get = lambda k: a.get(k, ZERO)  # noqa: E731

    devengado = ZERO
    for rate, (bb, tb, cb) in RATE_BOXES.items():
        r.add(bb, f"Régimen general {rate} % — base imponible", get(f"dev_base_{rate}"), S1)
        r.add(tb, "Tipo %", rate, S1, kind="pct")
        devengado += r.add(cb, f"Régimen general {rate} % — cuota", get(f"dev_cuota_{rate}"), S1)
    extra = defaultdict(lambda: [ZERO, ZERO])
    for rate, boxes in EXTRA_RATE_BOXES.items():
        extra[boxes][0] += get(f"dev_base_{rate.normalize()}")
        extra[boxes][1] += get(f"dev_cuota_{rate.normalize()}")
    labels = {("150", "152"): "0 %", ("165", "167"): "2 %", ("153", "155"): "5 % / 7,5 %"}
    for (bb, cb), (base, cuota) in extra.items():
        if base or cuota:
            r.add(bb, f"Régimen general {labels[(bb, cb)]} — base imponible", base, S1)
            devengado += r.add(cb, f"Régimen general {labels[(bb, cb)]} — cuota", cuota, S1)
    aic_base = _sum(a, "aic_bienes_base_") + _sum(a, "aic_serv_base_")
    aic_cuota = _sum(a, "aic_bienes_cuota_") + _sum(a, "aic_serv_cuota_")
    r.add("10", "Adquisiciones intracomunitarias de bienes y servicios — base", aic_base, S1)
    devengado += r.add("11", "Adquisiciones intracomunitarias — cuota", aic_cuota, S1)
    r.add("12", "Otras operaciones con inversión del sujeto pasivo — base", get("isp_base"), S1)
    devengado += r.add("13", "Otras operaciones con ISP — cuota", get("isp_cuota"), S1)
    if get("dev_mod_base") or get("dev_mod_cuota"):
        r.add("14", "Modificación de bases y cuotas (facturas rectificativas) — base", get("dev_mod_base"), S1)
        devengado += r.add("15", "Modificación de bases y cuotas — cuota", get("dev_mod_cuota"), S1)
    re_other_base = re_other_cuota = ZERO
    for key in [k for k in a if k.startswith("re_base_")]:
        rate = D(key.split("_")[-1])
        if rate in RE_BOXES:
            bb, cb = RE_BOXES[rate]
            r.add(bb, f"Recargo de equivalencia {rate} % — base", a[key], S1)
            devengado += r.add(cb, f"Recargo de equivalencia {rate} % — cuota", a.get(f"re_cuota_{rate}", ZERO), S1)
        else:
            re_other_base += a[key]; re_other_cuota += a.get(f"re_cuota_{rate}", ZERO)
    if re_other_base:
        r.add(RE_OTHER[0], "Recargo de equivalencia (otros tipos) — base", re_other_base, S1)
        devengado += r.add(RE_OTHER[1], "Recargo de equivalencia (otros tipos) — cuota", re_other_cuota, S1)
    if get("re_mod_base"):
        r.add("25", "Modificación de recargo de equivalencia — base", get("re_mod_base"), S1)
        devengado += r.add("26", "Modificación de recargo de equivalencia — cuota", get("re_mod_cuota"), S1)
    r.add("27", "Total cuota devengada", devengado, S1)

    deducible = ZERO
    r.add("28", "Cuotas soportadas en operaciones interiores corrientes — base", _sum(a, "ded_int_corr_base_"), S2)
    deducible += r.add("29", "Cuotas soportadas en operaciones interiores corrientes — cuota", _sum(a, "ded_int_corr_cuota_"), S2)
    r.add("30", "Operaciones interiores con bienes de inversión — base", _sum(a, "ded_int_inv_base_"), S2)
    deducible += r.add("31", "Operaciones interiores con bienes de inversión — cuota", _sum(a, "ded_int_inv_cuota_"), S2)
    r.add("32", "Importaciones de bienes corrientes — base", _sum(a, "ded_imp_corr_base_"), S2)
    deducible += r.add("33", "Importaciones de bienes corrientes — cuota", _sum(a, "ded_imp_corr_cuota_"), S2)
    r.add("34", "Importaciones de bienes de inversión — base", _sum(a, "ded_imp_inv_base_"), S2)
    deducible += r.add("35", "Importaciones de bienes de inversión — cuota", _sum(a, "ded_imp_inv_cuota_"), S2)
    r.add("36", "Adquisiciones intracomunitarias de bienes y servicios corrientes — base",
          _sum(a, "ded_aic_bienes_base_") + _sum(a, "ded_aic_serv_base_"), S2)
    deducible += r.add("37", "Adquisiciones intracomunitarias corrientes — cuota",
                       _sum(a, "ded_aic_bienes_cuota_") + _sum(a, "ded_aic_serv_cuota_"), S2)
    r.add("38", "Adquisiciones intracomunitarias de bienes de inversión — base", _sum(a, "ded_aic_inv_base_"), S2)
    deducible += r.add("39", "Adquisiciones intracomunitarias de bienes de inversión — cuota", _sum(a, "ded_aic_inv_cuota_"), S2)
    if get("ded_rect_base") or get("ded_rect_cuota"):
        r.add("40", "Rectificación de deducciones — base", get("ded_rect_base"), S2)
        deducible += r.add("41", "Rectificación de deducciones — cuota", get("ded_rect_cuota"), S2)
    r.add("45", "Total a deducir", deducible, S2)
    if get("imp_sin_dua"):
        r.warnings.append("Hay compras de bienes fuera de la UE sin DUA: el IVA de importación solo se deduce con el "
                          "DUA. Registra el DUA (número de 18 caracteres) como factura recibida para deducirlo.")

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
    c69 = r.add("69", "Resultado (66 + 77 − 78 + 68)", res_rg - applied, S3)
    prev_result = _d(inputs, "complementaria", ZERO)
    if prev_result:
        r.add("70", "A deducir: resultado de la autoliquidación anterior (rectificativa)", prev_result, S3)
    result = r.add("71", "Resultado de la liquidación (69 − 70)", c69 - prev_result, S3)

    r.add("59", "Entregas intracomunitarias de bienes y servicios", get("vol_intracom"), S4)
    r.add("60", "Exportaciones y operaciones asimiladas", get("vol_export"), S4)
    r.add("120", "Operaciones no sujetas por reglas de localización", get("vol_no_sujetas"), S4)
    r.add("122", "Operaciones sujetas con inversión del sujeto pasivo (emitidas)", get("vol_isp_emitidas"), S4)
    if get("vol_oss"):
        r.add("123", "Operaciones no sujetas por reglas de localización acogidas a la ventanilla única (OSS)",
              get("vol_oss"), S4)
        r.warnings.append("Tus ventas con el IVA de otros países de la UE no van al IVA devengado del 303: se "
                          "declaran en el modelo 369 (ventanilla única). Aquí solo se informan en la casilla 123.")

    is_last = period in ("4T", "12")
    r.result = money(result)
    r.result_type = _result_type(r.result, is_last)
    if r.result_type == "devolver":
        r.warnings.append("En el último periodo del año puedes elegir entre solicitar la devolución (indica tu IBAN) o "
                          "compensar el saldo en el primer trimestre del año siguiente.")
    if pending:
        r.warnings.append("Se ha aplicado el saldo a compensar del periodo anterior. Ajústalo si no es correcto.")
    if get("vol_exentas"):
        r.warnings.append(f"Tienes {get('vol_exentas'):.2f} € de operaciones exentas: no van al 303, pero sí al "
                          "volumen de operaciones del 390.")
    r.summary = f"IVA devengado {devengado:.2f} € − IVA deducible {deducible:.2f} € = {res_rg:.2f} €"
    return r


# ---------------------------------------------------------------------------
# 390 — Resumen anual IVA (numeración propia del modelo 390)
# ---------------------------------------------------------------------------
R390_DEV = {D("0"): ("700", None), D("4"): ("01", "02"), D("10"): ("03", "04"), D("21"): ("05", "06")}
R390_AIC_BIENES = {D("0"): ("716", None), D("4"): ("21", "22"), D("10"): ("23", "24"), D("21"): ("25", "26")}
R390_AIC_SERV = {D("0"): ("720", None), D("4"): ("545", "546"), D("10"): ("547", "548"), D("21"): ("551", "552")}
R390_RE = {D("0.5"): ("35", "36"), D("1.4"): ("599", "600"), D("5.2"): ("601", "602"), D("1.75"): ("41", "42")}
R390_DED_CORR = {D("2"): ("695", "696"), D("4"): ("190", "191"), D("5"): ("724", "725"), D("7.5"): ("697", "698"),
                 D("10"): ("603", "604"), D("21"): ("605", "606")}
R390_DED_INV = {D("4"): ("196", "197"), D("10"): ("611", "612"), D("21"): ("613", "614")}
R390_DED_AIC_BIENES = {D("2"): ("765", "766"), D("4"): ("214", "215"), D("5"): ("736", "737"), D("7.5"): ("767", "768"),
                       D("10"): ("627", "628"), D("21"): ("629", "630")}
R390_DED_AIC_INV = {D("4"): ("220", "221"), D("10"): ("631", "632"), D("21"): ("633", "634")}
R390_DED_IMP_CORR = {D("2"): ("757", "758"), D("4"): ("202", "203"), D("5"): ("732", "733"), D("7.5"): ("759", "760"),
                     D("10"): ("619", "620"), D("21"): ("621", "622")}
R390_DED_IMP_INV = {D("2"): ("761", "762"), D("4"): ("208", "209"), D("5"): ("734", "735"), D("7.5"): ("763", "764"),
                    D("10"): ("623", "624"), D("21"): ("625", "626")}
R390_DED_AIC_SERV = {D("4"): ("587", "588"), D("10"): ("635", "636"), D("21"): ("637", "638")}


def calc_390(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    inputs = inputs or {}
    r = CalcResult("390", year, "0A", inputs=dict(inputs))
    a = iva_breakdown(user_id, date(year, 1, 1), date(year, 12, 31))
    get = lambda k: a.get(k, ZERO)  # noqa: E731
    S5, S5d, S7, S9, S10, S11 = ("5. Régimen general — IVA devengado", "5. Régimen general — IVA deducible",
                                 "7. Resultado de la liquidación anual", "9. Resultado de las liquidaciones",
                                 "10. Volumen de operaciones", "11. Operaciones específicas")
    ignored = ZERO

    def rows(mapping, base_prefix, cuota_prefix, section, label):
        tb = tc = ZERO
        for rate, (bb, cb) in mapping.items():
            base, cuota = get(f"{base_prefix}{rate.normalize()}"), get(f"{cuota_prefix}{rate.normalize()}")
            if base or cuota or rate in (D("4"), D("10"), D("21")):
                tb += r.add(bb, f"{label} {rate} % — base imponible", base, section)
                if cb:
                    tc += r.add(cb, f"{label} {rate} % — cuota", cuota, section)
        return tb, tc

    b1, c1 = rows(R390_DEV, "dev_base_", "dev_cuota_", S5, "Régimen ordinario")
    for rate in (D("2"), D("5"), D("7.5")):
        ignored += get(f"dev_base_{rate.normalize()}")
    b2, c2 = rows(R390_AIC_BIENES, "aic_bienes_base_", "aic_bienes_cuota_", S5, "Adquisiciones intracomunitarias de bienes")
    b3, c3 = rows(R390_AIC_SERV, "aic_serv_base_", "aic_serv_cuota_", S5, "Adquisiciones intracomunitarias de servicios")
    b4 = r.add("27", "IVA devengado por inversión del sujeto pasivo — base", get("isp_base"), S5)
    c4 = r.add("28", "IVA devengado por inversión del sujeto pasivo — cuota", get("isp_cuota"), S5)
    b5 = r.add("29", "Modificación de bases y cuotas — base", get("dev_mod_base"), S5)
    c5 = r.add("30", "Modificación de bases y cuotas — cuota", get("dev_mod_cuota"), S5)
    total_base = r.add("33", "Total bases imponibles de IVA", b1 + b2 + b3 + b4 + b5, S5)
    total_cuota = r.add("34", "Total cuotas de IVA", c1 + c2 + c3 + c4 + c5, S5)
    re_cuota = ZERO
    for rate, (bb, cb) in R390_RE.items():
        if get(f"re_base_{rate.normalize()}"):
            r.add(bb, f"Recargo de equivalencia {rate} % — base", get(f"re_base_{rate.normalize()}"), S5)
            re_cuota += r.add(cb, f"Recargo de equivalencia {rate} % — cuota", get(f"re_cuota_{rate.normalize()}"), S5)
    if get("re_mod_base"):
        r.add("43", "Modificación recargo de equivalencia — base", get("re_mod_base"), S5)
        re_cuota += r.add("44", "Modificación recargo de equivalencia — cuota", get("re_mod_cuota"), S5)
    c47 = r.add("47", "Total cuotas de IVA y recargo de equivalencia", total_cuota + re_cuota, S5)

    def drows(mapping, base_prefix, cuota_prefix, label, total_codes):
        tb = tc = ZERO
        for rate, (bb, cb) in mapping.items():
            base, cuota = get(f"{base_prefix}{rate.normalize()}"), get(f"{cuota_prefix}{rate.normalize()}")
            if base or cuota:
                tb += r.add(bb, f"{label} {rate} % — base", base, S5d)
                tc += r.add(cb, f"{label} {rate} % — cuota", cuota, S5d)
        r.add(total_codes[0], f"Total {label.lower()} — base", tb, S5d)
        return r.add(total_codes[1], f"Total {label.lower()} — cuota", tc, S5d)

    d1 = drows(R390_DED_CORR, "ded_int_corr_base_", "ded_int_corr_cuota_", "Operaciones interiores corrientes", ("48", "49"))
    d2 = drows(R390_DED_INV, "ded_int_inv_base_", "ded_int_inv_cuota_", "Operaciones interiores bienes de inversión", ("50", "51"))
    d_imp1 = drows(R390_DED_IMP_CORR, "ded_imp_corr_base_", "ded_imp_corr_cuota_", "Importaciones de bienes corrientes",
                   ("52", "53"))
    d_imp2 = drows(R390_DED_IMP_INV, "ded_imp_inv_base_", "ded_imp_inv_cuota_", "Importaciones de bienes de inversión",
                   ("54", "55"))
    d3 = drows(R390_DED_AIC_BIENES, "ded_aic_bienes_base_", "ded_aic_bienes_cuota_",
               "Adquisiciones intracomunitarias de bienes corrientes", ("56", "57"))
    d4 = drows(R390_DED_AIC_INV, "ded_aic_inv_base_", "ded_aic_inv_cuota_",
               "Adquisiciones intracomunitarias de bienes de inversión", ("58", "59"))
    d5 = drows(R390_DED_AIC_SERV, "ded_aic_serv_base_", "ded_aic_serv_cuota_",
               "Adquisiciones intracomunitarias de servicios", ("597", "598"))
    d_rect = ZERO
    if get("ded_rect_base") or get("ded_rect_cuota"):
        r.add("639", "Rectificación de deducciones — base", get("ded_rect_base"), S5d)
        d_rect = r.add("62", "Rectificación de deducciones — cuota", get("ded_rect_cuota"), S5d)
    c64 = r.add("64", "Suma de deducciones", d1 + d2 + d_imp1 + d_imp2 + d3 + d4 + d5 + d_rect, S5d)
    c65 = r.add("65", "Resultado régimen general (47 − 64)", c47 - c64, S5d)

    c84 = r.add("84", "Suma de resultados", c65, S7)
    prev_comp = _d(inputs, "compensar_ejercicio_anterior", _previous_303_to_compensate(user_id, year, "1T"))
    r.inputs["compensar_ejercicio_anterior"] = prev_comp
    c85 = r.add("85", "Compensación de cuotas del ejercicio anterior", prev_comp, S7)
    r.add("86", "Resultado de la liquidación", c84 - c85, S7)

    quarters = [calc_303(user_id, year, f"{q}T", {}) for q in range(1, 5)]
    filed = {f.period: f for f in TaxFiling.query.filter_by(user_id=user_id, model="303", year=year).all()}

    def q_result(q):
        f = filed.get(q.period)
        return (Decimal(f.result_amount), f.result_type) if f and f.result_amount is not None and f.status == "presentado" \
            else (q.result, q.result_type)

    to_pay = sum((q_result(q)[0] for q in quarters if q_result(q)[0] > 0), ZERO)
    r.add("95", "Total resultados a ingresar en las autoliquidaciones del ejercicio", to_pay, S9)
    last_amount, last_type = q_result(quarters[-1])
    r.add("97", "Resultado del último periodo: a compensar", abs(last_amount) if last_type == "compensar" else ZERO, S9)
    r.add("98", "Resultado del último periodo: a devolver", abs(last_amount) if last_type == "devolver" else ZERO, S9)
    r.add("662", "Cuotas pendientes de compensación generadas en el ejercicio y distintas de las de la casilla 97",
          _box_of_last_303(user_id, year, quarters[-1], "87"), S9)

    v99 = r.add("99", "Operaciones en régimen general", get("vol_rg"), S10)
    v103 = r.add("103", "Entregas intracomunitarias de bienes y servicios", get("vol_intracom"), S10)
    v104 = r.add("104", "Exportaciones y otras operaciones exentas con derecho a deducción", get("vol_export"), S10)
    v105 = r.add("105", "Operaciones exentas sin derecho a deducción", get("vol_exentas"), S10)
    v110 = r.add("110", "Operaciones no sujetas por reglas de localización", get("vol_no_sujetas") + get("vol_isp_emitidas"), S10)
    if get("vol_oss"):
        v110 += r.add("126", "Operaciones no sujetas por reglas de localización acogidas a la ventanilla única",
                      get("vol_oss"), S10)
    volume = r.add("108", "Total volumen de operaciones", v99 + v103 + v104 + v105 + v110, S10)
    r.add("232", "Bases imponibles del IVA soportado no deducible", get("no_deducible_base"), S11)

    r.tables.append({
        "title": "Resultado por trimestre (modelos 303)", "columns": ["Periodo", "Devengado", "Deducible", "Resultado"],
        "keys": ["period", "devengado", "deducible", "resultado"],
        "rows": [{"period": q.period, "devengado": q.box("27"), "deducible": q.box("45"), "resultado": q.box("71")}
                 for q in quarters],
    })
    r.result = money(c65)
    r.result_type = "informativa"
    r.summary = f"Volumen de operaciones {volume:.2f} € · resultado anual {c65:.2f} €"
    r.warnings.append("El 390 es informativo: no se ingresa nada. Debe cuadrar con tus cuatro 303 presentados.")
    if ignored:
        r.warnings.append("Tienes operaciones a tipos del 2 %, 5 % o 7,5 %: revisa sus casillas en el formulario del 390.")
    return r


# ---------------------------------------------------------------------------
# 130 — IRPF estimación directa
# ---------------------------------------------------------------------------
def _income_expense(user_id: int, start: date, end: date, profile: TaxProfile | None):
    issued = _invoices(user_id, "emitida", start, end)
    received = _invoices(user_id, "recibida", start, end)
    from .indirectos import is_repep, tax_for_profile

    home = tax_for_profile(profile)
    vat_is_cost = profile is not None and profile.regimen_iva in {"exento", "recargo_equivalencia"}
    income = sum((Decimal(i.base_total) for i in issued), ZERO)
    withholdings = sum((Decimal(i.irpf_total) for i in issued), ZERO)
    expenses = ZERO
    investments = ZERO
    for inv in received:
        if not inv.deductible:
            continue
        tax = inv.tax_kind or "IVA"
        # El impuesto soportado es gasto cuando no se puede deducir: IVA en recargo o exento, IPSI (art. 20.3 Ley
        # 8/1991), IGIC en el régimen del pequeño empresario, o un impuesto distinto del de tu territorio.
        if tax == "IPSI" or tax != home:
            cost = True
        elif tax == "IGIC":
            cost = is_repep(profile)
        else:
            cost = vat_is_cost
        amount = inv.deductible_base + (inv.deductible_vat if cost else ZERO)
        if inv.is_investment_good:
            investments += amount
        else:
            expenses += amount
    return money(income), money(expenses), money(withholdings), money(investments)


MINORACION = [(Decimal("9000"), Decimal("100")), (Decimal("10000"), Decimal("75")),
              (Decimal("11000"), Decimal("50")), (Decimal("12000"), Decimal("25"))]


def _filed_result(user_id: int, model: str, year: int, period: str) -> Decimal | None:
    f = TaxFiling.query.filter_by(user_id=user_id, model=model, year=year, period=period, status="presentado").first()
    return Decimal(f.result_amount) if f and f.result_amount is not None else None


def _filed_boxes(user_id: int, model: str, year: int, period: str) -> dict[str, Decimal]:
    """Casillas de un modelo ya presentado (vacío si no consta o no se guardaron)."""
    import json as _json

    f = TaxFiling.query.filter_by(user_id=user_id, model=model, year=year, period=period, status="presentado").first()
    if not f or not f.data_json:
        return {}
    out = {}
    try:
        for b in _json.loads(f.data_json).get("boxes", []):
            try:
                out[str(b["code"])] = Decimal(str(b["value"]))
            except (ArithmeticError, ValueError, TypeError, KeyError):
                continue
    except (ValueError, TypeError, AttributeError):
        return {}
    return out


def attributed(user_id: int, start: date, end: date) -> list[dict]:
    """Rentas que le atribuyen las comunidades de bienes de su cuenta (ver ``atribucion.attributed``)."""
    from .atribucion import attributed as _attributed

    return _attributed(user_id, start, end)


def calc_130(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    """Modelo 130. Los trimestres anteriores se recalculan en orden (o se toma el importe ya presentado)
    para obtener las casillas 05 (pagos anteriores) y 15 (resultados negativos pendientes)."""
    inputs = inputs or {}
    profile = _profile(user_id)
    target_q = int(period[0])
    simplified = (profile is None) or profile.regimen_irpf == "directa_simplificada"
    apply_dj = str(inputs.get("dificil_justificacion", "1" if simplified else "0")) in {"1", "true", "on"}
    rna = Decimal(profile.rendimiento_neto_anterior) if profile and profile.rendimiento_neto_anterior is not None else None
    cfg = current_app.config
    incn_prev = profile.cifra_negocios_anterior if profile else None
    started = profile.fecha_alta if profile else None
    pf_rate = soc.irpf_pf_rate(year, incn_prev, started)
    ceuta = profile is not None and profile.comunidad_autonoma == "CE"
    # Ceuta y Melilla: los pagos a cuenta de rendimientos con derecho a la deducción del art. 68.4 LIRPF se reducen
    # un 60 % (art. 110 RIRPF, en la redacción del RD 1461/2018): 20 % → 8 %.
    # La Palma: en 2026 la deducción del art. 68.4 se aplica también a los residentes en la isla y, con ella, la
    # reducción del pago fraccionado, pero solo en los pagos cuyo plazo empezó tras el RDL 23/2026 (3.º y 4.º
    # trimestre): DA 57.ª LIRPF. Se reconoce por el código postal (387xx) del perfil.
    la_palma = (profile is not None and profile.comunidad_autonoma == "CN" and year == 2026
                and (profile.codigo_postal or "").strip().startswith("387"))
    in_ceuta_melilla = profile is not None and profile.comunidad_autonoma in {"CE", "ML"}
    cm_default = "1" if in_ceuta_melilla or (la_palma and target_q >= 3) else "0"
    ceuta_melilla = str(inputs.get("ceuta_melilla", cm_default)) in {"1", "true", "on"}
    base_rate = Decimal(pf_rate)

    def rate_for(q: int) -> Decimal:
        reduced = ceuta_melilla and (in_ceuta_melilla or not la_palma or q >= 3)
        return (base_rate * Decimal("0.4")).normalize() if reduced else base_rate

    pf_rate = rate_for(target_q)

    # Encadenamiento entre trimestres según las instrucciones del modelo:
    #   05 = casillas 07 positivas de los trimestres anteriores, menos sus casillas 16;
    #   15 = resultados negativos (casilla 19) de los trimestres anteriores, hasta el importe positivo de la 14.
    paid_before = ZERO       # casilla 05
    negatives_pending = ZERO  # resultados negativos aún no aplicados (casilla 15)
    r = None
    investments = ZERO
    for q in range(1, target_q + 1):
        is_target = q == target_q
        q_inputs = inputs if is_target else {}
        _, end = quarter_range(year, q)
        income, expenses, withholdings, investments = _income_expense(user_id, date(year, 1, 1), end, profile)
        amortization = _d(q_inputs, "amortizaciones", ZERO)
        expenses += amortization
        # Comunidades de bienes en las que participa: cada comunero paga por su parte (art. 112 RIRPF)
        from_entities = attributed(user_id, date(year, 1, 1), end)
        dj = ZERO
        dj_pct, dj_max = soc.dificil_justificacion(year, q, cfg["DIFICIL_JUSTIFICACION_PCT"],
                                                   cfg["DIFICIL_JUSTIFICACION_MAX"], ceuta=ceuta)
        if simplified and apply_dj and income - expenses > 0:
            dj = money(min((income - expenses) * dj_pct / 100, dj_max))
        # La renta atribuida llega ya calculada por la entidad, con sus propios gastos de difícil justificación
        income += sum((x["ingresos"] for x in from_entities), ZERO)
        expenses += sum((x["gastos"] + x["dificil"] for x in from_entities), ZERO)
        withholdings += sum((x["retenciones"] for x in from_entities), ZERO)
        r = CalcResult("130", year, f"{q}T", inputs=dict(q_inputs))
        S1, S2 = "Actividades económicas (acumulado desde el 1 de enero)", "Liquidación"
        c01 = r.add("01", "Ingresos computables", income, S1)
        c02 = r.add("02", "Gastos fiscalmente deducibles" +
                    (f" (incl. {dj_pct:g} % difícil justificación)" if dj else ""), expenses + dj, S1)
        c03 = r.add("03", "Rendimiento neto (01 − 02)", c01 - c02, S1)
        rate_q = rate_for(q)
        c04 = r.add("04", f"{rate_q:g} % del rendimiento neto (si es positivo)", max(c03, ZERO) * rate_q / 100, S1)
        c05 = r.add("05", "Pagos fraccionados de trimestres anteriores", paid_before, S1)
        c06 = r.add("06", "Retenciones e ingresos a cuenta", withholdings, S1)
        c07 = r.add("07", "Pago fraccionado previo (04 − 05 − 06)", c04 - c05 - c06, S1)
        # 12: si 07 + 11 sale negativo se consigna cero (las retenciones que sobran no generan saldo a favor)
        c12 = r.add("12", "Suma de pagos fraccionados previos (07 + 11; si es negativa, cero)", max(c07, ZERO), S2)
        minor = ZERO
        if rna is not None:
            for limit, amount in MINORACION:
                if rna <= limit:
                    minor = amount  # íntegra: si supera la casilla 12, la 14 queda negativa y se arrastra
                    break
        c13 = r.add("13", "Minoración por aplicación de la deducción del art. 110.3.c) RIRPF", minor, S2)
        c14 = r.add("14", "Diferencia (12 − 13)", c12 - c13, S2)
        applied = min(negatives_pending, max(c14, ZERO))
        c15 = r.add("15", "A deducir: resultados negativos de trimestres anteriores", applied, S2)
        c16 = r.add("16", "Deducción por adquisición de vivienda habitual (régimen transitorio)",
                    _d(q_inputs, "deduccion_vivienda", ZERO), S2)
        c17 = r.add("17", "Total (14 − 15 − 16)", c14 - c15 - c16, S2)
        c18 = r.add("18", "A deducir: resultado de declaración anterior (complementaria)",
                    _d(q_inputs, "complementaria", ZERO), S2)
        c19 = r.add("19", "Resultado de la declaración (17 − 18)", c17 - c18, S2)
        if not is_target:
            # Si ese trimestre ya se presentó, cuenta lo que se declaró entonces (casillas 07, 16 y 19 guardadas)
            filed = _filed_boxes(user_id, "130", year, f"{q}T")
            q07 = filed.get("07", c07)
            q16 = filed.get("16", c16)
            actual = _filed_result(user_id, "130", year, f"{q}T")
            q19 = actual if actual is not None else c19
            negatives_pending -= filed.get("15", applied)
            paid_before += max(q07, ZERO) - q16
            if q19 < 0:
                negatives_pending += abs(q19)
            negatives_pending = max(negatives_pending, ZERO)
    r.inputs.update({"amortizaciones": _d(inputs, "amortizaciones", ZERO), "dificil_justificacion": "1" if apply_dj else "0",
                     "ceuta_melilla": "1" if ceuta_melilla else "0"})
    if ceuta_melilla and la_palma and not in_ceuta_melilla:
        r.warnings.append(f"Residencia en La Palma: en el 3.º y 4.º trimestre de 2026 el pago fraccionado se reduce un "
                          f"60 % ({pf_rate:g} % en vez del general), porque la deducción del art. 68.4 de la Ley del "
                          "IRPF se aplica también a la isla (DA 57.ª LIRPF, Real Decreto-ley 23/2026). Exige "
                          "residencia habitual y efectiva en La Palma: si no es tu caso, desmárcalo.")
    elif ceuta_melilla:
        r.warnings.append(f"Rendimientos obtenidos en Ceuta o Melilla: el pago fraccionado se reduce un 60 % ({pf_rate:g} % "
                          "en vez del general) porque tienen derecho a la deducción del art. 68.4 de la Ley del IRPF "
                          "(art. 110 del Reglamento). Si tu actividad no cumple los requisitos, desmárcalo.")
    if from_entities and any(x["ingresos"] or x["gastos"] for x in from_entities):
        r.warnings.append("Incluye tu parte de la actividad de " + ", ".join(
            f"{x['entidad']} ({x['porcentaje'].normalize():f} %)" for x in from_entities) + ": la comunidad no presenta "
            "el 130, lo hace cada comunero por su participación (art. 112 RIRPF).")
    c19 = r.box("19")
    r.result = money(c19)
    r.result_type = "ingresar" if c19 > 0 else ("cero" if c19 == 0 else "negativa")
    if investments:
        r.warnings.append(f"Tienes {investments:.2f} € en bienes de inversión: no son gasto directo, sino que se "
                          "amortizan. Indica la amortización acumulada en el campo «Amortizaciones».")
    if r.result_type == "negativa":
        r.warnings.append("Resultado negativo (por la minoración de la casilla 13): no se devuelve; se declara como "
                          "«negativa» y se descuenta en los siguientes trimestres del mismo año (casilla 15).")
    if r.box("07") < 0:
        r.warnings.append("Te han retenido más de lo que correspondería pagar a cuenta: la casilla 12 es cero y este "
                          "trimestre no pagas. Ese exceso no se arrastra a los trimestres siguientes: lo recuperas en "
                          "la declaración de la Renta.")
    if profile and profile.rendimiento_neto_anterior is None:
        r.warnings.append("Indica en tu perfil fiscal el rendimiento neto del año anterior para aplicar la "
                          "minoración de la casilla 13 si te corresponde (≤ 12.000 €).")
    if year == 2026 and target_q == 4 and simplified and apply_dj:
        r.warnings.append(f"4.º trimestre de 2026: los gastos de difícil justificación son del {15 if ceuta else 10} % "
                          "con un máximo de 3.000 € (antes 5 % y 2.000 €)" +
                          (" por desarrollar la actividad en Ceuta" if ceuta else "") + ". " + soc.RDL_43_2026_NOTE)
    if year >= 2027:
        ref = soc.pf_reference_year(year)
        if pf_rate == 19 and started is not None and started.year > ref:
            r.warnings.append(f"El pago fraccionado es del 19 % porque en {ref}, el ejercicio de referencia, todavía "
                              "no ejercías la actividad (art. 101.11 LIRPF). " + soc.RDL_43_2026_NOTE)
        elif pf_rate == 19:
            r.warnings.append(f"El pago fraccionado es del 19 % porque tu cifra de negocios de {ref} (la de tu última "
                              "Renta presentada antes del 1 de abril) fue inferior a 250.000 € (art. 101.11 LIRPF). "
                              + soc.RDL_43_2026_NOTE)
        elif incn_prev is None:
            r.warnings.append(f"Desde 2027 el pago fraccionado baja al 19 % si tu cifra de negocios de {ref} (la de tu "
                              "última Renta presentada antes del 1 de abril) fue inferior a 250.000 €: indícala en "
                              "Mi perfil.")
        if profile and soc.irpf_pf_exempt(year, incn_prev, profile.renta_anterior_a_devolver):
            r.warnings.append(f"No estás obligado a este pago fraccionado: tu cifra de negocios de {ref} fue "
                              "inferior a 85.000 € y tu última Renta salió a devolver al menos lo pagado a cuenta "
                              "(art. 109.2 RIRPF). " + soc.RDL_43_2026_NOTE)
    r.summary = f"Beneficio acumulado {r.box('03'):.2f} € × {pf_rate:g} % = {r.box('04'):.2f} €"
    return r


# ---------------------------------------------------------------------------
# 131 — IRPF módulos
# ---------------------------------------------------------------------------
def _minoracion(rna: Decimal | None, cap: Decimal) -> Decimal:
    """Art. 110.3.c RIRPF: 100/75/50/25 € por trimestre si el rendimiento neto del año anterior ≤ 12.000 €."""
    if rna is None or cap <= 0:
        return ZERO
    for limit, amount in MINORACION:
        if rna <= limit:
            return min(amount, cap)
    return ZERO


def calc_131(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    """Modelo 131 (estimación objetiva) con la numeración oficial de casillas (diseño DR131_2026)."""
    inputs = inputs or {}
    start, end = period_range(year, period)
    profile = _profile(user_id)
    r = CalcResult("131", year, period, inputs=dict(inputs))
    S1, S2, S3, S4 = ("I. Actividades en estimación objetiva", "II. Actividades sin datos base",
                      "III. Actividades agrícolas, ganaderas y forestales", "IV. Total liquidación")
    agraria = str(inputs.get("agraria", "0")) in {"1", "on", "true"}
    staff = str(inputs.get("asalariados", "0"))
    rn = _d(inputs, "rendimiento_neto_modulos", ZERO)
    r.inputs.update({"rendimiento_neto_modulos": rn, "asalariados": staff, "agraria": "1" if agraria else "0"})
    issued = _invoices(user_id, "emitida", start, end)
    withholdings = sum((Decimal(i.irpf_total) for i in issued), ZERO)
    if agraria:
        volume = sum((Decimal(i.base_total) for i in issued), ZERO)
        r.add("05", "Volumen de ingresos del trimestre", volume, S3)
        c06 = r.add("06", "Pago fraccionado previo (2 % de la casilla 05)", volume * Decimal("0.02"), S3)
        c02 = ZERO
    else:
        pct = {"0": Decimal("2"), "1": Decimal("3")}.get(staff, Decimal("4"))
        r.add("A1R", "Actividad 1 — rendimiento neto previo anual según módulos", rn, S1)
        r.add("A1P", "Actividad 1 — porcentaje aplicable", pct, S1, kind="pct")
        a1c = r.add("A1C", "Actividad 1 — resultado (rendimiento × porcentaje)", rn * pct / 100, S1)
        r.add("01", "Suma de rendimientos netos", rn, S1)
        c02 = r.add("02", "Pago fraccionado previo: suma de resultados", a1c, S1)
        c06 = ZERO
    c07 = r.add("07", "Suma de los pagos fraccionados previos del trimestre (02 + 04 + 06)", c02 + c06, S4)
    c08 = r.add("08", "A deducir: retenciones e ingresos a cuenta", withholdings, S4)
    rna = Decimal(profile.rendimiento_neto_anterior) if profile and profile.rendimiento_neto_anterior is not None else None
    c09 = r.add("09", "Minoración por aplicación de la deducción (art. 110.3.c RIRPF)", _minoracion(rna, c07 - c08), S4)
    c10 = r.add("10", "Diferencia (07 − 08 − 09)", c07 - c08 - c09, S4)
    pending = ZERO
    q = int(period[0]) if period.endswith("T") else 1
    for prev_q in range(1, q):
        res_prev = _filed_result(user_id, "131", year, f"{prev_q}T")
        if res_prev is not None and res_prev < 0:
            pending += abs(res_prev)
    c11 = r.add("11", "A deducir: resultados negativos de trimestres anteriores", min(pending, max(c10, ZERO)), S4)
    c12 = r.add("12", "Deducción por pago de préstamos para la adquisición de vivienda habitual",
                _d(inputs, "deduccion_vivienda", ZERO), S4)
    c13 = r.add("13", "Total (10 − 11 − 12)", c10 - c11 - c12, S4)
    c14 = r.add("14", "A deducir: resultado a ingresar de las anteriores declaraciones (complementaria)",
                _d(inputs, "complementaria", ZERO), S4)
    res = r.add("15", "Resultado de la declaración (13 − 14)", c13 - c14, S4)
    r.result = money(res)
    r.result_type = "ingresar" if res > 0 else ("cero" if res == 0 else "negativa")
    if not agraria and not rn:
        r.warnings.append("Introduce el rendimiento neto previo calculado con los módulos de tu actividad "
                          "(Orden de módulos del año). Si tienes dudas, consúltalo con tu asesor.")
    if c09:
        r.warnings.append("Se aplica la minoración de la casilla 09 por tu rendimiento neto del año anterior.")
    r.summary = (f"Ingresos {r.box('05'):.2f} € × 2 %" if agraria else f"{rn:.2f} € × {r.box('A1P')} %") + " − retenciones"
    return r


# ---------------------------------------------------------------------------
# 111 / 190 — retenciones de profesionales (y trabajo)
# ---------------------------------------------------------------------------
def _withheld_invoices(user_id: int, start: date, end: date) -> list[Invoice]:
    """Facturas recibidas con retención que corresponden al periodo.

    La obligación de retener e ingresar nace cuando se PAGA la renta (art. 78.1 RIRPF), no con la fecha de la
    factura: una factura de diciembre pagada en enero va al 111/115 del primer trimestre y al 190/180 del año
    siguiente. Si no consta la fecha de pago se toma la de la factura.
    """
    from sqlalchemy import func

    when = func.coalesce(Invoice.paid_date, Invoice.issue_date)
    return (Invoice.query.filter(Invoice.user_id == user_id, Invoice.direction == "recibida",
                                 Invoice.status != "borrador", Invoice.irpf_total != 0, when >= start, when <= end)
            .order_by(when, Invoice.id).all())


def _withholding_rows(user_id: int, start: date, end: date, rental: bool) -> list[dict]:
    rows: dict[tuple, dict] = {}
    for inv in _withheld_invoices(user_id, start, end):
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
    typed = any(str(inputs.get(k, "")).strip() not in ("", "0", "0.00") for k in
                ("trabajo_perceptores", "trabajo_base", "trabajo_retenciones"))
    from ..labor.service import withholdings as _payslip_withholdings

    slips = None if typed else _payslip_withholdings(user_id, start, end)
    payroll = None if typed or slips else _payroll_from_books(user_id, start, end)
    if slips:
        n_trab, b_trab, t_trab, count = slips
        r.warnings.append(f"Rendimientos del trabajo tomados de tus nóminas confirmadas ({count} "
                          f"{'nómina' if count == 1 else 'nóminas'} de {n_trab} "
                          f"{'trabajador' if n_trab == 1 else 'trabajadores'}). Si hay nóminas en borrador, "
                          "confírmalas antes de presentar.")
    elif payroll:
        b_trab, t_trab, entries = payroll
        n_trab = n_trab or 1
        r.warnings.append(f"Nóminas tomadas de tu contabilidad ({entries} asiento(s) con sueldos 640 y retención 4751). "
                          "Revisa el número de perceptores y corrígelo arriba si hace falta.")
    r.inputs.update({"trabajo_perceptores": n_trab, "trabajo_base": b_trab, "trabajo_retenciones": t_trab})
    r.add("01", "Nº de perceptores (trabajo)", n_trab, S1, kind="int")
    r.add("02", "Importe de las percepciones (trabajo)", b_trab, S1)
    c03 = r.add("03", "Importe de las retenciones (trabajo)", t_trab, S1)
    r.add("07", "Nº de perceptores (actividades económicas)", len(rows), S2, kind="int")
    r.add("08", "Importe de las percepciones (actividades económicas)", sum((x["base"] for x in rows), ZERO), S2)
    c09 = r.add("09", "Importe de las retenciones (actividades económicas)",
                sum((x["retencion"] for x in rows), ZERO), S2)
    c28 = r.add("28", "Suma de retenciones", c03 + c09, S3)
    c29 = r.add("29", "Resultado a ingresar de autoliquidaciones anteriores (complementaria)",
                _d(inputs, "complementaria", ZERO), S3)
    res = r.add("30", "Resultado a ingresar (28 − 29)", c28 - c29, S3)
    r.tables.append({"title": "Perceptores (facturas recibidas con retención)",
                     "columns": ["NIF", "Nombre", "Facturas", "Base", "Retención"],
                     "keys": ["nif", "nombre", "facturas", "base", "retencion"], "rows": rows})
    r.result = money(res)
    r.result_type = "ingresar" if res > 0 else "cero"
    if res == 0:
        r.warnings.append("Sin retenciones en el periodo: no es obligatorio presentar el 111.")
    profile = _profile(user_id)
    if profile and profile.situacion == "empresa" and profile.paga_administrador:
        rate = soc.admin_withholding(profile.cifra_negocios_anterior)
        r.warnings.append(f"Incluye la retribución del administrador en «Rendimientos del trabajo» con una retención del "
                          f"{rate:g} % (35 %, o 19 % si la cifra de negocios del último ejercicio fue inferior a "
                          "100.000 €; art. 101.2 LIRPF).")
    r.summary = f"{len(rows)} perceptores · retenciones {c28:.2f} €"
    return r


def _payroll_from_books(user_id: int, start: date, end: date):
    """Sueldos (640) y retenciones (4751) de los asientos de nómina o del administrador del periodo.

    Solo cuenta los asientos que tienen a la vez un cargo en la 640 y un abono en la 4751 (las retenciones de
    facturas y de dividendos van por otro camino). Devuelve ``None`` si no hay ninguno."""
    from ..models import JournalEntry

    base = ret = ZERO
    n = 0
    for e in JournalEntry.query.filter(JournalEntry.user_id == user_id, JournalEntry.date >= start,
                                       JournalEntry.date <= end, JournalEntry.kind.in_(("manual", "plantilla"))):
        sal = sum((Decimal(ln.debit or 0) for ln in e.lines if ln.account.startswith("640")), ZERO)
        wh = sum((Decimal(ln.credit or 0) - Decimal(ln.debit or 0) for ln in e.lines
                  if ln.account.startswith("4751")), ZERO)
        if sal > 0 and wh > 0:
            base, ret, n = base + sal, ret + wh, n + 1
    return (money(base), money(ret), n) if n else None


def calc_190(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    r = CalcResult("190", year, "0A", inputs=dict(inputs or {}))
    from ..labor.service import annual_by_employee

    rows = _withholding_rows(user_id, date(year, 1, 1), date(year, 12, 31), rental=False)
    for x in rows:
        x["clave"] = "G"
    employees = annual_by_employee(user_id, year)
    for x in employees:
        rows.append({k: x[k] for k in ("nif", "nombre", "clave", "subclave", "base", "retencion", "adicionales", "cp")})
        if x["indemnizacion_exenta"]:
            rows.append({"nif": x["nif"], "nombre": x["nombre"], "clave": "L", "subclave": "05",
                         "base": x["indemnizacion_exenta"], "retencion": ZERO, "cp": x["cp"]})
    if employees:
        r.warnings.append(f"Incluye {len(employees)} trabajador(es) con clave A tomados de las nóminas confirmadas, con "
                          "los datos del modelo 145 que tienes en su ficha. Las indemnizaciones exentas van con clave "
                          "L.05.")
    r.add("01", "Número total de perceptores", len(rows), "Resumen", kind="int")
    r.add("02", "Importe total de las percepciones", sum((x["base"] for x in rows), ZERO), "Resumen")
    r.add("03", "Importe total de las retenciones", sum((x["retencion"] for x in rows), ZERO), "Resumen")
    r.tables.append({"title": "Registro de perceptores", "columns": ["NIF", "Nombre", "Clave", "Base", "Retención"],
                     "keys": ["nif", "nombre", "clave", "base", "retencion"], "rows": rows})
    if not employees:
        r.warnings.append("Clave G = actividades profesionales. Si tienes empleados, haz sus nóminas en «Personal» y "
                          "aparecerán aquí con clave A.")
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
    c04 = r.add("04", "Resultado de autoliquidaciones anteriores (complementaria)", _d(inputs or {}, "complementaria", ZERO), S)
    res = r.add("05", "Resultado a ingresar (03 − 04)", c03 - c04, S)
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


def _same_kind_period(period: str, d: date) -> str:
    """Period code of a date using the same periodicity as ``period`` (quarterly '1T' or monthly '01')."""
    return f"{(d.month - 1) // 3 + 1}T" if period.endswith("T") else f"{d.month:02d}"


def _intracom_base(user_id: int, nif: str, clave: str, start: date, end: date, exclude_late_rect: date | None) -> Decimal:
    """Base declared for an operator/key in a past period (invoices of that period, without later rectifications)."""
    total = ZERO
    for direction in ("emitida", "recibida"):
        for inv in _invoices(user_id, direction, start, end):
            if inv.operation_kind != "intracomunitaria" or (inv.contact_nif or "").upper() != nif:
                continue
            if (inv.intracom_key or default_intracom_key(inv)) != clave:
                continue
            total += Decimal(inv.base_total)
    return total


def calc_349(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    """Modelo 349. Las rectificativas de operaciones de un periodo anterior se declaran como registros de
    rectificación (ejercicio y periodo corregidos, nueva base total y base declarada anteriormente), tal y
    como exige el diseño de registro (Orden HAC/174/2020, posiciones 147-178)."""
    start, end = period_range(year, period)
    r = CalcResult("349", year, period, inputs=dict(inputs or {}))
    rows: dict[tuple, dict] = {}
    corrections: dict[tuple, dict] = {}
    for direction in ("emitida", "recibida"):
        for inv in _invoices(user_id, direction, start, end):
            if inv.operation_kind != "intracomunitaria":
                continue
            key_code = inv.intracom_key or default_intracom_key(inv)
            nif = (inv.contact_nif or "").upper()
            orig = inv.rectified_invoice if inv.invoice_type.startswith("R") else None
            orig_date = (orig.operation_date or orig.issue_date) if orig is not None else None
            if orig is not None and orig_date < start:
                op = _same_kind_period(period, orig_date)
                k = (nif, key_code, orig_date.year, op)
                c = corrections.setdefault(k, {"pais": inv.contact_country or "", "nif": nif, "nombre": inv.contact_name,
                                               "clave": key_code, "ejercicio": orig_date.year, "periodo": op,
                                               "delta": ZERO})
                c["delta"] += Decimal(inv.base_total)
                continue
            k = (nif, key_code)
            row = rows.setdefault(k, {"pais": inv.contact_country or "", "nif": nif, "nombre": inv.contact_name,
                                      "clave": key_code, "base": ZERO})
            row["base"] += Decimal(inv.base_total)
    rows_l = sorted(rows.values(), key=lambda x: (x["clave"], x["nombre"] or ""))
    refunds = []
    for (nif, clave, oy, op), c in sorted(corrections.items()):
        os_, oe = period_range(oy, op)
        prev = _intracom_base(user_id, nif, clave, os_, oe, None)
        refunds.append(dict(c, base_prev=money(prev), base=money(prev + c["delta"])))
    r.add("01", "Número total de operadores intracomunitarios", len(rows_l), "Resumen", kind="int")
    r.add("02", "Importe de las operaciones intracomunitarias", sum((x["base"] for x in rows_l), ZERO), "Resumen")
    r.add("03", "Número de operadores con rectificaciones", len(refunds), "Resumen", kind="int")
    r.add("04", "Importe de las rectificaciones (nuevas bases)", sum((x["base"] for x in refunds), ZERO), "Resumen")
    r.tables.append({"title": "Operadores", "columns": ["País", "NIF-IVA", "Nombre", "Clave", "Base imponible"],
                     "keys": ["pais", "nif", "nombre", "clave", "base"], "rows": rows_l})
    if refunds:
        r.tables.append({"title": "Rectificaciones de periodos anteriores",
                         "columns": ["NIF-IVA", "Nombre", "Clave", "Ejercicio", "Periodo", "Base declarada", "Nueva base"],
                         "keys": ["nif", "nombre", "clave", "ejercicio", "periodo", "base_prev", "base"], "rows": refunds})
        if any(x["base"] < 0 for x in refunds):
            r.warnings.append("Alguna rectificación deja una base negativa: revisa las facturas rectificativas.")
    if not rows_l and not refunds:
        r.warnings.append("No hay operaciones intracomunitarias en este periodo: no tienes que presentar el 349.")
    r.summary = f"{len(rows_l)} operadores" + (f" y {len(refunds)} rectificaciones" if refunds else "")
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
            if inv.category == "seguridad_social":
                continue  # las cotizaciones no son entregas ni servicios: no se declaran (consulta DGT 124082)
            k = ((inv.contact_nif or "").upper(), clave)
            g = groups.setdefault(k, {"nif": k[0], "nombre": inv.contact_name, "clave": clave, "total": ZERO,
                                      "t1": ZERO, "t2": ZERO, "t3": ZERO, "t4": ZERO})
            amount = Decimal(inv.base_total) + Decimal(inv.vat_total) + Decimal(inv.surcharge_total)
            g["total"] += amount
            when = (inv.operation_date or inv.issue_date) if direction == "emitida" else inv.issue_date
            g[f"t{(when.month - 1) // 3 + 1}"] += amount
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
    cfg = current_app.config
    dj_pct, dj_max = soc.dificil_justificacion(year, None, cfg["DIFICIL_JUSTIFICACION_PCT"],
                                               cfg["DIFICIL_JUSTIFICACION_MAX"],
                                               ceuta=profile is not None and profile.comunidad_autonoma == "CE")
    if (profile is None or profile.regimen_irpf == "directa_simplificada") and previo > 0:
        dj = min(previo * dj_pct / 100, dj_max)
    r.add("DJ", f"Provisiones y gastos de difícil justificación ({dj_pct:g} %, máx. {dj_max:,.0f} €)".replace(",", "."),
          dj, S1)
    rn = r.add("RN", "Rendimiento neto de la actividad", previo - dj, S1)

    pagos = ZERO
    model = "131" if profile and profile.is_modulos else "130"
    for q in range(1, 5):
        res = calc_131(user_id, year, f"{q}T", {}) if model == "131" else calc_130(user_id, year, f"{q}T", {})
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
    if year == 2026:
        r.warnings.append("Renta 2026: gastos de difícil justificación del 10 % con un máximo de 3.000 € y reducción "
                          "general de módulos 5 puntos mayor. " + soc.RDL_43_2026_NOTE)
    entities = attributed(user_id, date(year, 1, 1), date(year, 12, 31))
    if entities:
        S3 = "Rentas atribuidas por comunidades de bienes (régimen de atribución de rentas)"
        r.add("ATA", "Rendimiento neto de actividades atribuido", sum((x["neto"] for x in entities), ZERO), S3)
        r.add("ATI", "Rendimiento neto de alquileres atribuido (antes de la reducción)",
              sum((x["alquiler_neto"] for x in entities), ZERO), S3)
        r.add("ATV", "Reducción por alquiler de vivienda que puedes aplicar (art. 89.4 LIRPF)",
              sum((x["alquiler_reduccion"] for x in entities), ZERO), S3)
        r.add("ATR", "Retenciones atribuidas", sum((x["retenciones"] + x["alquiler_retenciones"] for x in entities),
                                                   ZERO), S3)
        r.tables.append({"title": "Entidades en las que participas", "columns": [
            "Entidad", "Participación %", "Actividad", "Alquiler", "Retenciones"],
            "keys": ["entidad", "pct", "neto", "alquiler_neto", "ret"], "rows": [
                {"entidad": x["entidad"], "pct": f"{x['porcentaje'].normalize():f}", "neto": x["neto"],
                 "alquiler_neto": x["alquiler_neto"], "ret": x["retenciones"] + x["alquiler_retenciones"]}
                for x in entities]})
        r.warnings.append("Las rentas atribuidas van en Renta WEB en el apartado de «Regímenes especiales · Atribución de "
                          "rentas», con el NIF de la entidad y tu porcentaje. Deben coincidir con su modelo 184.")
    if profile and profile.is_atribucion:
        r.warnings.insert(0, "Una comunidad de bienes no presenta la Renta: presenta el modelo 184 y cada comunero "
                             "declara su parte en la suya.")
    if profile and profile.situacion == "empresa":
        r.warnings.insert(0, "Las sociedades no presentan la Renta: su impuesto es el de Sociedades (modelo 200). "
                             "Los socios declaran en su Renta los sueldos y dividendos que cobren.")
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
    if p and p.is_entidad:
        r.add("NIF", "NIF", p.nif or "—", S, kind="text")
        r.add("NOM", "Razón social", p.nombre_fiscal or "—", S, kind="text")
        r.add("FJ", "Forma jurídica", soc.FORMAS.get(p.forma_juridica or "", "—"), S, kind="text")
        r.add("DOM", "Domicilio fiscal", ", ".join(filter(None, [p.direccion, p.codigo_postal, p.municipio,
                                                                p.provincia])) or "—", S, kind="text")
        r.add("CA", "Comunidad autónoma", CCAA.get(p.comunidad_autonoma, "—"), S, kind="text")
        r.add("IAE", "Epígrafe IAE", p.epigrafe_iae or "—", S, kind="text")
        r.add("ACT", "Actividad", p.actividad or "—", S, kind="text")
        r.add("FC", "Fecha de constitución", p.fecha_constitucion.strftime("%d/%m/%Y") if p.fecha_constitucion
              else "—", S, kind="text")
        if p.is_empresa:
            r.add("IS", "Impuesto directo", "Impuesto sobre Sociedades", S, kind="text")
            r.add("PF", "Pagos fraccionados (202)", soc.MODALIDADES_202.get(p.modalidad_202, "—"), S, kind="text")
        else:
            r.add("IS", "Impuesto directo", "Régimen de atribución de rentas (tributan los miembros)", S, kind="text")
            r.add("IRPF", "Determinación del rendimiento", regimes.get(p.regimen_irpf, p.regimen_irpf), S, kind="text")
            from ..tenancy import members_of

            for n, m in enumerate(members_of(user_id), start=1):
                r.add(f"M{n}", f"Miembro {n}", f"{m.name} · {m.nif or 'sin NIF'} · {Decimal(m.pct).normalize():f} %"
                      + (f" · hasta {m.end_date:%d/%m/%Y}" if m.end_date else ""), S, kind="text")
        r.add("IVA", "Régimen IVA", iva.get(p.regimen_iva, p.regimen_iva), S, kind="text")
        r.add("ROI", "Registro de Operadores Intracomunitarios", "Sí" if p.obligado_349 else "No", S, kind="text")
        r.add("RET", "Obligado a retener (111/115/123)",
              "Sí" if (p.obligado_111 or p.obligado_115 or p.reparte_dividendos) else "No", S, kind="text")
        if p.is_empresa:
            r.warnings.append("La modalidad de base imponible del 202 se elige (o se renuncia a ella) con el 036 en "
                              "febrero.")
        else:
            r.warnings.append("El 036 de la entidad incluye la relación de miembros con su porcentaje: comunica cada "
                              "entrada, salida o cambio de participación en el plazo de un mes.")
    elif p:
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


# ---------------------------------------------------------------------------
# Sociedades: 200 (Impuesto sobre Sociedades), 202 (pagos fraccionados), 123, 193 y 232
# ---------------------------------------------------------------------------
def _saved_inputs(user_id: int, model: str, year: int, period: str) -> dict:
    """Datos adicionales guardados con el borrador o la presentación de un modelo."""
    import json

    f = TaxFiling.query.filter_by(user_id=user_id, model=model, year=year, period=period).first()
    if f and f.data_json:
        try:
            return json.loads(f.data_json).get("inputs", {}) or {}
        except ValueError:
            return {}
    return {}


def _filed_box(user_id: int, model: str, year: int, period: str, box: str) -> Decimal | None:
    import json

    f = TaxFiling.query.filter_by(user_id=user_id, model=model, year=year, period=period, status="presentado").first()
    if not f or not f.data_json:
        return None
    try:
        for b in json.loads(f.data_json).get("boxes", []):
            if b.get("code") == box:
                return Decimal(str(b.get("value") or 0))
    except (ValueError, ArithmeticError):
        return None
    return None


def _company_result(user_id: int, start: date, end: date, inputs: dict, profile, r: "CalcResult", section: str):
    """Resultado contable de una sociedad entre dos fechas.

    Si la sociedad lleva la contabilidad en la app, sale de la cuenta de pérdidas y ganancias (casillas del 200,
    sin el propio Impuesto sobre Sociedades). Si no, se estima con las facturas y los datos que se añadan.
    Devuelve (resultado antes de impuestos, retenciones soportadas, inversiones, cifra de negocios, gastos no
    deducibles contabilizados).
    """
    from ..accounting import reports as acc_reports

    use_books = (profile is not None and profile.situacion == "empresa" and str(inputs.get("fuente", "")) != "facturas"
                 and acc_reports.accounting_used(user_id, start.year))
    if use_books:
        from ..accounting import engine as acc_engine
        from ..accounting import pgc as acc_pgc

        acc_engine.sync(user_id, start.year)  # que las facturas recién cambiadas estén en la contabilidad

        leaves, _detail = acc_reports.pyg_values(user_id, start, end, exclude_tax=True)
        rows = acc_reports._resolve(acc_pgc.PYG, leaves)
        for row in rows:
            if row["clave"] in {"P19", "RDO"} or (not row["importe"] and not row["es_total"]):
                continue
            if row["clave"] == "RAI":
                continue
            r.add(row["casilla"], f"{row['partida']} [{row['casilla']}]", row["importe"], section)
        rc = r.add("RC", "Resultado contable antes de impuestos [00325] (de tu contabilidad)",
                   next(x["importe"] for x in rows if x["clave"] == "RAI"), section)
        withholdings = ZERO
        for acc, (d, _c) in acc_engine.balances(user_id, start, end, ("cierre", "apertura", "regularizacion",
                                                                       "impuesto", "impuesto_sociedades")).items():
            if acc.startswith("473"):
                withholdings += d
        income = next(x["importe"] for x in rows if x["clave"] == "P01")
        nded = acc_reports.nondeductible_total(user_id, start, end)
        _warn_unbilled_rents(user_id, start, end, r)
        r.inputs["fuente"] = "contabilidad"
        r.warnings.append("Cifras tomadas de tu contabilidad (cuenta de pérdidas y ganancias del PGC de pymes). Los "
                          "campos de gastos de personal, amortizaciones y otros gastos no se usan: apúntalos como "
                          "asientos. Para calcular solo con facturas, elige «Facturas» como origen de los datos.")
        return rc, money(withholdings), ZERO, income, nded
    issued = _invoices(user_id, "emitida", start, end)
    received = _invoices(user_id, "recibida", start, end)
    vat_is_cost = profile is not None and profile.regimen_iva == "exento"
    income = sum((Decimal(i.base_total) for i in issued), ZERO)
    expenses = investments = ZERO
    for inv in received:
        if not inv.deductible:
            continue
        amount = inv.deductible_base + (inv.deductible_vat if vat_is_cost else ZERO)
        if inv.is_investment_good:
            investments += amount
        else:
            expenses += amount
    i1 = r.add("I1", "Importe neto de la cifra de negocios (facturas emitidas)", income, section)
    i2 = r.add("I2", "Otros ingresos (subvenciones, financieros, extraordinarios…)", _d(inputs, "otros_ingresos"), section)
    g1 = r.add("G1", "Gastos con factura (facturas recibidas deducibles)", expenses, section)
    g2 = r.add("G2", "Gastos de personal (sueldos, administrador y Seguridad Social a cargo de la empresa)",
               _d(inputs, "gastos_personal"), section)
    g3 = r.add("G3", "Amortizaciones", _d(inputs, "amortizaciones"), section)
    g4 = r.add("G4", "Otros gastos sin factura (tributos, seguros, intereses, comisiones bancarias…)",
               _d(inputs, "otros_gastos"), section)
    rc = r.add("RC", "Resultado contable antes de impuestos", i1 + i2 - g1 - g2 - g3 - g4, section)
    _warn_unbilled_rents(user_id, start, end, r)
    withholdings = sum((Decimal(i.irpf_total) for i in issued), ZERO)
    return rc, money(withholdings), money(investments), income, ZERO


def _warn_unbilled_rents(user_id: int, start: date, end: date, r: "CalcResult") -> None:
    """Una sociedad tributa por sus alquileres en el Impuesto sobre Sociedades: las rentas apuntadas solo en Inmuebles
    (sin factura) no están en su cuenta de resultados."""
    from ..models import RentalIncome

    rents = sum((Decimal(i.amount) for i in RentalIncome.query.filter(
        RentalIncome.user_id == user_id, RentalIncome.date >= start, RentalIncome.date <= end)), ZERO)
    if rents:
        r.warnings.append(f"En Inmuebles hay {rents:.2f} € de rentas de este periodo. Aquí solo cuentan las que tienen "
                          "factura emitida: si no las has facturado, añádelas en «Otros ingresos» y los gastos de los "
                          "inmuebles sin factura en «Otros gastos» y «Amortizaciones».")


def _company_inputs(inputs: dict) -> dict:
    keys = ("otros_ingresos", "gastos_personal", "amortizaciones", "otros_gastos", "ajustes_positivos",
            "ajustes_negativos", "bin_compensar", "reserva_capitalizacion", "reserva_nivelacion", "deducciones",
            "retenciones_otras", "complementaria")
    return {k: _d(inputs, k) for k in keys}


def calc_200(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    """Estimación del Impuesto sobre Sociedades del ejercicio (año natural).

    Parte de las facturas y de los datos que la contabilidad aporta (nóminas, amortizaciones, ajustes…). El 200 se
    confecciona en Sociedades WEB con el balance y la cuenta de pérdidas y ganancias oficiales.
    """
    inputs = inputs or {}
    profile = _profile(user_id)
    no_pf = str(inputs.get("_sin_pf", "")) == "1"
    clean = {k: v for k, v in inputs.items() if not k.startswith("_")}
    r = CalcResult("200", year, "0A", inputs=dict(clean))
    r.inputs.update(_company_inputs(clean))
    S1, S2, S3, S4 = ("Cuenta de pérdidas y ganancias (estimada)", "Base imponible", "Cuota", "Liquidación")
    rc, withholdings, investments, income, nded = _company_result(user_id, date(year, 1, 1), date(year, 12, 31),
                                                                  clean, profile, r, S1)
    if nded:
        r.add("ND", "Gastos contabilizados como no deducibles (multas, parte no afecta…)", nded, S2)
    ap = r.add("AP", "Ajustes positivos (gastos no deducibles: el propio IS, multas, donativos, liberalidades…)",
               _d(clean, "ajustes_positivos") + nded, S2)
    an = r.add("AN", "Ajustes negativos (ingresos exentos, libertad de amortización…)", _d(clean, "ajustes_negativos"), S2)
    bip = r.add("BIP", "Base imponible antes de reserva de capitalización y compensación [00550]", rc + ap - an, S2)
    wanted = _d(clean, "bin_compensar")
    allowed = ZERO
    if bip > 0 and wanted > 0:
        cap = bip if bip <= Decimal("1000000") else max(Decimal("1000000"), bip * Decimal("0.70"))
        allowed = min(wanted, cap)
        if allowed < wanted:
            r.warnings.append("La compensación de bases negativas se limita al 70 % de la base previa (siempre se puede "
                              "compensar hasta 1 M€; art. 26 LIS).")
    binc = r.add("BIN", "Compensación de bases imponibles negativas de años anteriores [00547]", allowed, S2)
    after_bin = bip - binc
    rcap = r.add("RCAP", "Reducción por reserva de capitalización (art. 25 LIS)",
                 min(_d(clean, "reserva_capitalizacion"), max(after_bin, ZERO)), S2)
    size = soc.size_label(profile.cifra_negocios_anterior if profile else None)
    rniv_in = _d(clean, "reserva_nivelacion")
    if rniv_in and size not in {"micro", "erd"}:
        r.warnings.append("La reserva de nivelación solo la aplican las entidades de reducida dimensión (art. 105 LIS).")
        rniv_in = ZERO
    rniv = r.add("RNIV", "Reducción por reserva de nivelación (ERD, art. 105 LIS) [01033]",
                 min(rniv_in, max(after_bin - rcap, ZERO) * Decimal("0.10"), Decimal("1000000")), S2)
    bi = r.add("BI", "Base imponible [00552 − nivelación = 01330]", after_bin - rcap - rniv, S2)

    tramos, rate_text = soc.is_rates(profile, year) if profile else ([(None, soc.GENERAL_RATE)], "Tipo general del 25 %")
    cuota, detail = soc.apply_rates(bi, tramos)
    for n, (span, rate, q) in enumerate(detail, start=1):
        r.add(f"T{n}", f"Base al {rate:g} %", span, S3)
        r.add(f"Q{n}", f"Cuota al {rate:g} %", q, S3)
    ci = r.add("CI", "Cuota íntegra [00562]", cuota, S3)
    ded = r.add("DED", "Deducciones y bonificaciones", min(_d(clean, "deducciones"), ci), S3)
    cl = r.add("CL", "Cuota líquida [00592]", ci - ded, S3)
    ret = r.add("RET", "Retenciones e ingresos a cuenta (facturas emitidas con retención y otras)",
                withholdings + _d(clean, "retenciones_otras"), S4)
    r.add("CE", "Cuota del ejercicio a ingresar o a devolver (cuota líquida − retenciones) [00599]", cl - ret, S4)
    r.add("B202", "Base de los pagos fraccionados del año siguiente (modalidad de cuota): cuota líquida − retenciones",
          max(cl - ret, ZERO), S4)
    pf = ZERO
    if not no_pf:
        filed = [f for f in TaxFiling.query.filter_by(user_id=user_id, model="202", year=year, status="presentado")]
        if filed:
            pf = sum((Decimal(f.result_amount or 0) for f in filed if (f.result_amount or 0) > 0), ZERO)
        elif profile is not None and profile.situacion == "empresa":
            for per in ("1P", "2P", "3P"):
                res = calc_202(user_id, year, per, _saved_inputs(user_id, "202", year, per))
                if res.result > 0:
                    pf += res.result
    if "pagos_fraccionados" in clean and str(clean.get("pagos_fraccionados")).strip() != "":
        pf = _d(clean, "pagos_fraccionados")
        r.inputs["pagos_fraccionados"] = pf
    pfb = r.add("PF", "Pagos fraccionados del ejercicio (modelo 202)", pf, S4)
    cd = r.add("CD", "Cuota diferencial (cuota líquida − retenciones − pagos fraccionados) [00611]", cl - ret - pfb, S4)
    comp = r.add("COMP", "A deducir: resultado de la declaración anterior (complementaria)",
                 _d(clean, "complementaria"), S4)
    res = r.add("RES", "Resultado de la autoliquidación [01586]", cd - comp, S4)
    r.result = money(res)
    r.result_type = "ingresar" if res > 0 else ("cero" if res == 0 else "devolver")
    r.summary = f"Base imponible {bi:.2f} € · {rate_text.split(':')[0]} · cuota líquida {cl:.2f} €"
    r.warnings.append(rate_text + ".")
    if profile is None or profile.situacion != "empresa":
        r.warnings.insert(0, "Este modelo es para sociedades: elige «Empresa» en Mi perfil si llevas una sociedad.")
    if r.inputs.get("fuente") != "contabilidad":
        r.warnings.append("Estimación a partir de tus facturas y de los datos que añadas. Si llevas la contabilidad en la "
                          "app (menú Contabilidad), el 200 sale de tu cuenta de pérdidas y ganancias. Se presenta con "
                          "Sociedades WEB, que pide el balance y la cuenta de pérdidas y ganancias.")
    if bi < 0:
        r.warnings.append(f"Base imponible negativa: {-bi:.2f} € de pérdidas que podrás compensar con beneficios de "
                          "los años siguientes, sin límite temporal (art. 26 LIS). Anótalas para el próximo 200.")
    if investments:
        r.warnings.append(f"Tienes {investments:.2f} € en bienes de inversión: no son gasto del año; indica su "
                          "amortización en «Amortizaciones».")
    if profile and profile.cifra_negocios_anterior is None:
        r.warnings.append("Indica en Mi perfil la cifra de negocios del ejercicio anterior para aplicar el tipo de "
                          "microempresa o de reducida dimensión.")
    if income >= soc.MICRO_LIMIT and size == "micro":
        r.warnings.append("Este año has facturado 1 M€ o más: el año que viene no aplicarás los tipos de microempresa.")
    if rcap and after_bin > 0 and rcap > after_bin * Decimal("0.25"):
        r.warnings.append("Revisa la reserva de capitalización: tiene un límite porcentual de la base (art. 25 LIS).")
    return r


def calc_202(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    """Pago fraccionado del Impuesto sobre Sociedades (art. 40 LIS): modalidad de cuota (40.2) o de base (40.3)."""
    inputs = inputs or {}
    if period not in PF_PERIODS:
        period = "1P"
    profile = _profile(user_id)
    incn = profile.cifra_negocios_anterior if profile else None
    forced_base = incn is not None and Decimal(incn) > soc.PF_BASE_MANDATORY
    modalidad = "base" if forced_base else (inputs.get("modalidad") or (profile.modalidad_202 if profile else "cuota"))
    if modalidad not in {"cuota", "base"}:
        modalidad = "cuota"
    r = CalcResult("202", year, period, inputs=dict(inputs))
    r.inputs["modalidad"] = modalidad
    comp = _d(inputs, "complementaria")
    if modalidad == "cuota":
        S = "A) Modalidad artículo 40.2 LIS (cuota del último ejercicio vencido)"
        src_year = year - 2 if period == "1P" else year - 1
        if str(inputs.get("base_40_2", "")).strip() != "":
            base = _d(inputs, "base_40_2")
            origin = "dato introducido"
        else:
            filed = _filed_box(user_id, "200", src_year, "0A", "B202")
            if filed is not None:
                base, origin = filed, f"modelo 200 de {src_year} presentado"
            else:
                src = calc_200(user_id, src_year, "0A", {**_saved_inputs(user_id, "200", src_year, "0A"), "_sin_pf": "1"})
                base, origin = src.box("B202"), f"estimación del 200 de {src_year} en la app"
                if not src.box("I1") and not src.box("G1"):
                    r.warnings.append(f"No hay datos de {src_year} en la app: indica la base del pago fraccionado "
                                      f"(cuota íntegra − deducciones − bonificaciones − retenciones de tu 200 de {src_year}).")
        r.inputs["base_40_2"] = base
        c01 = r.add("01", f"Base del pago fraccionado ({origin})", base, S)
        c02 = r.add("02", "Resultado de la declaración anterior (solo complementarias)", comp, S)
        c03 = r.add("03", "A ingresar (18 % de la base − complementaria)", max(c01, ZERO) * Decimal("0.18") - c02, S)
        res = c03
        r.summary = f"18 % × {base:.2f} € (cuota del 200 de {src_year})"
        r.warnings.append(f"El pago de {'abril' if period == '1P' else ('octubre' if period == '2P' else 'diciembre')} "
                          f"se calcula con el 200 de {src_year}, el último cuyo plazo había vencido el día 1 del mes.")
    else:
        S1, S2 = "B) Modalidad artículo 40.3 LIS (base imponible del año en curso)", "Liquidación"
        start, end = period_range(year, period)
        rc, withholdings, _inv, _income, nded = _company_result(user_id, start, end, inputs, profile, r, S1)
        ap = r.add("AP", "Ajustes positivos", _d(inputs, "ajustes_positivos") + nded, S1)
        an = r.add("AN", "Ajustes negativos", _d(inputs, "ajustes_negativos"), S1)
        bip = rc + ap - an
        binc = r.add("BIN", "Compensación de bases imponibles negativas", min(_d(inputs, "bin_compensar"), max(bip, ZERO)), S1)
        base = r.add("BASE", f"Base del pago fraccionado (1 de enero a {end:%d/%m})", bip - binc, S1)
        tramos, rate_text = soc.is_rates(profile, year) if profile else ([(None, soc.GENERAL_RATE)], "")
        pf_tramos = [(lim, soc.pf_percentage(rate, incn)) for lim, rate in tramos]
        amount, detail = soc.apply_rates(base, pf_tramos)
        for n, (span, pct, q) in enumerate(detail, start=1):
            r.add(f"P{n}", f"Base al {pct:g} % (5/7 del tipo del {tramos[n - 1][1]:g} %, redondeado por defecto)", span, S1)
            r.add(f"I{n}", f"Importe al {pct:g} %", q, S1)
        imp = r.add("IMP", "Importe del pago fraccionado", amount, S2)
        ded = r.add("DED", "Bonificaciones", _d(inputs, "deducciones"), S2)
        ret = r.add("RET", "Retenciones e ingresos a cuenta del periodo", withholdings + _d(inputs, "retenciones_otras"), S2)
        prev = ZERO
        for p_prev in list(PF_PERIODS)[: list(PF_PERIODS).index(period)]:
            filed = _filed_result(user_id, "202", year, p_prev)
            if filed is None:
                filed = calc_202(user_id, year, p_prev, {**_saved_inputs(user_id, "202", year, p_prev),
                                                         "modalidad": "base"}).result
            prev += max(filed, ZERO)
        pa = r.add("PA", "Pagos fraccionados anteriores del mismo ejercicio", prev, S2)
        c02 = r.add("COMP", "Resultado de la declaración anterior (solo complementarias)", comp, S2)
        res = imp - ded - ret - pa - c02
        r.summary = f"Base {base:.2f} € × porcentaje 40.3 − retenciones − pagos anteriores"
        if incn is not None and Decimal(incn) >= soc.PF_BIG:
            r.warnings.append("Con 10 M€ o más de cifra de negocios hay un pago mínimo del 23 % del resultado contable "
                              "positivo (DA 14.ª LIS): calcúlalo con tu asesor.")
    res = max(res, ZERO)
    r.add("RES", "Resultado a ingresar", res, "Resultado")
    r.result = money(res)
    r.result_type = "ingresar" if res > 0 else "cero"
    if res == 0:
        r.warnings.append("No hay nada que ingresar." + (" Con más de 6 M€ de cifra de negocios debes presentarlo "
                                                        "igualmente (marcando «negativa»)." if forced_base else
                                                        " Si no superas 6 M€ de cifra de negocios, no tienes que "
                                                        "presentarlo."))
    if forced_base:
        r.warnings.append("Tu cifra de negocios supera 6 M€: la modalidad de base imponible es obligatoria.")
    if profile is None or profile.situacion != "empresa":
        r.warnings.insert(0, "Este modelo es para sociedades: elige «Empresa» en Mi perfil si llevas una sociedad.")
    return r


def calc_123(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    """Retenciones sobre dividendos e intereses pagados en el trimestre (19 %)."""
    inputs = inputs or {}
    r = CalcResult("123", year, period, inputs=dict(inputs))
    S1, S2 = "Rentas pagadas en el periodo", "Liquidación"
    n = int(_d(inputs, "perceptores"))
    div = r.add("DIV", "Dividendos y participaciones en beneficios (importe íntegro)", _d(inputs, "dividendos"), S1)
    intr = r.add("INT", "Intereses y otras rentas del capital (importe íntegro)", _d(inputs, "intereses"), S1)
    r.add("N", "Número de perceptores", n, S1, kind="int")
    rate = _d(inputs, "porcentaje", Decimal("19")) or Decimal("19")
    r.inputs.update({"dividendos": div, "intereses": intr, "perceptores": n, "porcentaje": rate})
    ret = r.add("RET", f"Retenciones e ingresos a cuenta ({rate:g} %)", (div + intr) * rate / 100, S2)
    comp = r.add("COMP", "Resultado de la declaración anterior (complementaria)", _d(inputs, "complementaria"), S2)
    res = r.add("RES", "Resultado a ingresar", ret - comp, S2)
    r.result = money(res)
    r.result_type = "ingresar" if res > 0 else "cero"
    if not (div or intr):
        r.warnings.append("Indica los dividendos o intereses pagados en el trimestre. Si no pagaste ninguno, no "
                          "presentas el 123.")
    r.summary = f"Rentas {div + intr:.2f} € × {rate:g} %"
    return r


def calc_193(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    r = CalcResult("193", year, "0A", inputs=dict(inputs or {}))
    rows = []
    total_base = total_ret = ZERO
    for q in range(1, 5):
        res = calc_123(user_id, year, f"{q}T", _saved_inputs(user_id, "123", year, f"{q}T"))
        base = res.box("DIV") + res.box("INT")
        if base:
            rows.append({"periodo": f"{q}T", "base": base, "retencion": res.box("RET")})
            total_base += base
            total_ret += res.box("RET")
    r.add("01", "Base de las retenciones del año (123 presentados o guardados)", total_base, "Resumen")
    r.add("02", "Retenciones e ingresos a cuenta", total_ret, "Resumen")
    r.tables.append({"title": "Trimestres con retenciones (modelo 123)", "columns": ["Periodo", "Base", "Retención"],
                     "keys": ["periodo", "base", "retencion"], "rows": rows})
    r.warnings.append("El 193 detalla cada socio o prestamista (NIF, clave de la renta, importe y retención): "
                      "complétalo en el formulario de la Sede con esos datos.")
    r.summary = f"Retenciones del año: {total_ret:.2f} €"
    return r


def calc_232(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    """Ayuda para el 232: terceros con más de 250.000 € en el año (revisa si son personas o entidades vinculadas)."""
    r = CalcResult("232", year, "0A", inputs=dict(inputs or {}))
    totals: dict[tuple, dict] = {}
    for direction in ("emitida", "recibida"):
        for inv in _invoices(user_id, direction, date(year, 1, 1), date(year, 12, 31)):
            key = ((inv.contact_nif or "").upper(), inv.contact_name or "")
            row = totals.setdefault(key, {"nif": key[0], "nombre": key[1], "ventas": ZERO, "compras": ZERO})
            row["ventas" if direction == "emitida" else "compras"] += Decimal(inv.base_total)
    rows = [dict(x, total=x["ventas"] + x["compras"]) for x in totals.values()
            if x["ventas"] + x["compras"] > soc.OPS_VINCULADAS]
    rows.sort(key=lambda x: -x["total"])
    r.add("N", "Terceros con más de 250.000 € de operaciones en el año", len(rows), "Revisión", kind="int")
    r.tables.append({"title": "Revisa si alguno es persona o entidad vinculada (socio ≥ 25 %, administrador, familiar, "
                              "sociedad del grupo)", "columns": ["NIF", "Nombre", "Ventas", "Compras", "Total"],
                     "keys": ["nif", "nombre", "ventas", "compras", "total"], "rows": rows})
    r.warnings.append("La app no sabe quién está vinculado contigo. Además de estos terceros, revisa operaciones sin "
                      "factura: préstamos con socios, alquileres al socio, compraventas de inmuebles o "
                      "participaciones. Operaciones específicas de más de 100.000 € también se declaran.")
    r.summary = f"{len(rows)} terceros por encima de 250.000 €"
    return r


CALCULATORS = {
    "303": calc_303, "390": calc_390, "130": calc_130, "131": calc_131, "111": calc_111, "190": calc_190,
    "115": calc_115, "180": calc_180, "349": calc_349, "347": calc_347, "100": calc_100, "036": calc_036,
    "200": calc_200, "202": calc_202, "123": calc_123, "193": calc_193, "232": calc_232,
}

from .atribucion import calc_184  # noqa: E402

CALCULATORS["184"] = calc_184


from .calc_territorial import CALCULATORS as _TERRITORIAL  # noqa: E402

CALCULATORS.update(_TERRITORIAL)


def calculate(model: str, user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    fn = CALCULATORS[model]
    return fn(user_id, year, period, inputs or {})
