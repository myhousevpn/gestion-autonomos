"""Modelos fuera de la AEAT o del IVA peninsular: IGIC (420 y 425), IPSI de Ceuta y Melilla, ventanilla única (369)
y declaraciones informativas de bienes (720) y monedas virtuales (721) en el extranjero.

Los formularios del IGIC, del IPSI y del 369 se rellenan en el programa de ayuda o en la sede de cada administración
(no hay fichero de importación que la app pueda generar), así que las «referencias» de cada importe no son números de
casilla oficiales: llevan el nombre del apartado del formulario (``CalcResult.official_codes = False``).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from ..models import Invoice, TaxFiling, money
from ..utils import period_range
from . import indirectos as ind
from .calculators import ZERO, CalcResult, _d, _invoices, _profile

D = Decimal


def _fmt_rate(rate: Decimal) -> str:
    return f"{D(rate).normalize():f}".replace(".", ",")


def _key(rate: Decimal) -> str:
    return f"{D(rate).normalize():f}"


# ---------------------------------------------------------------------------
# IGIC
# ---------------------------------------------------------------------------
def _igic_breakdown(user_id: int, start: date, end: date) -> dict:
    agg: dict[str, Decimal] = defaultdict(lambda: ZERO)

    def add(k, v):
        agg[k] += D(v)

    for inv in _invoices(user_id, "emitida", start, end):
        if (inv.tax_kind or "IVA") != "IGIC":
            continue
        kind = inv.operation_kind
        add("volumen", inv.base_total)
        if kind == "nacional":
            rect = inv.invoice_type.startswith("R")
            for g in inv.vat_breakdown():
                if rect:
                    add("mod_base", g["base"]); add("mod_cuota", g["vat"])
                else:
                    add(f"dev_base_{_key(g['rate'])}", g["base"]); add(f"dev_cuota_{_key(g['rate'])}", g["vat"])
        elif kind == "exenta":
            add("exentas", inv.base_total)
        elif kind == "exportacion":
            add("exportaciones", inv.base_total)
        elif kind == "no_sujeta":
            add("no_sujetas", inv.base_total)
        elif kind == "isp":
            add("isp_emitidas", inv.base_total)
    for inv in _invoices(user_id, "recibida", start, end):
        if (inv.tax_kind or "IVA") != "IGIC":
            continue
        pct = D(inv.deductible_pct) / 100 if inv.deductible else ZERO
        sub = "inv" if inv.is_investment_good else "corr"
        if inv.operation_kind == "isp":
            add("isp_base", inv.base_total); add("isp_cuota", inv.vat_total)
            add(f"ded_int_{sub}_base", D(inv.base_total) * pct); add(f"ded_int_{sub}_cuota", D(inv.vat_total) * pct)
        elif inv.operation_kind == "exportacion":
            if inv.is_dua:  # importación: el IGIC liquidado en la aduana se deduce con el DUA
                add(f"ded_imp_{sub}_base", D(inv.base_total) * pct); add(f"ded_imp_{sub}_cuota", D(inv.vat_total) * pct)
            else:
                add("imp_sin_dua", inv.vat_total)
        elif inv.operation_kind == "nacional":
            add(f"ded_int_{sub}_base", D(inv.base_total) * pct); add(f"ded_int_{sub}_cuota", D(inv.vat_total) * pct)
    return {k: money(v) for k, v in agg.items()}


def _igic_previous_to_compensate(user_id: int, year: int, period: str) -> Decimal:
    """Cuotas negativas pendientes de los trimestres anteriores del mismo año (presentados o calculados)."""
    q = int(period[0])
    if q == 1:
        f = TaxFiling.query.filter_by(user_id=user_id, model="420", year=year - 1, period="4T").first()
        if f and f.status == "presentado" and f.result_type == "compensar":
            return abs(D(f.result_amount or 0))
        return ZERO
    f = TaxFiling.query.filter_by(user_id=user_id, model="420", year=year, period=f"{q - 1}T").first()
    if f and f.status == "presentado":
        return abs(D(f.result_amount or 0)) if f.result_type == "compensar" else ZERO
    prev = calc_420(user_id, year, f"{q - 1}T", {})
    return abs(prev.result) if prev.result_type == "compensar" else ZERO


def calc_420(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    inputs = inputs or {}
    start, end = period_range(year, period)
    profile = _profile(user_id)
    r = CalcResult("420", year, period, inputs=dict(inputs))
    r.official_codes = False
    S1, S2, S3, S4 = "IGIC devengado", "IGIC deducible", "Resultado", "Información adicional"
    a = _igic_breakdown(user_id, start, end)
    get = lambda k: a.get(k, ZERO)  # noqa: E731

    dev = ZERO
    rates = sorted({D(k.split("_")[-1]) for k in a if k.startswith("dev_base_")} | {ind.IGIC_GENERAL})
    for rate in rates:
        k = _key(rate)
        r.add(f"BI {_fmt_rate(rate)} %", f"Régimen general al {_fmt_rate(rate)} % — base imponible", get(f"dev_base_{k}"), S1)
        dev += r.add(f"CU {_fmt_rate(rate)} %", f"Régimen general al {_fmt_rate(rate)} % — cuota", get(f"dev_cuota_{k}"), S1)
    if get("isp_base"):
        r.add("BI ISP", "Inversión del sujeto pasivo — base", get("isp_base"), S1)
        dev += r.add("CU ISP", "Inversión del sujeto pasivo — cuota", get("isp_cuota"), S1)
    if get("mod_base") or get("mod_cuota"):
        r.add("BI MOD", "Modificación de bases y cuotas (facturas rectificativas) — base", get("mod_base"), S1)
        dev += r.add("CU MOD", "Modificación de bases y cuotas — cuota", get("mod_cuota"), S1)
    r.add("TOTAL DEV", "Total cuotas devengadas", dev, S1)

    ded = ZERO
    r.add("BI INT C", "Operaciones interiores, bienes y servicios corrientes — base", get("ded_int_corr_base"), S2)
    ded += r.add("CU INT C", "Operaciones interiores, bienes y servicios corrientes — cuota", get("ded_int_corr_cuota"), S2)
    r.add("BI INT I", "Operaciones interiores, bienes de inversión — base", get("ded_int_inv_base"), S2)
    ded += r.add("CU INT I", "Operaciones interiores, bienes de inversión — cuota", get("ded_int_inv_cuota"), S2)
    r.add("BI IMP C", "Importaciones de bienes corrientes — base", get("ded_imp_corr_base"), S2)
    ded += r.add("CU IMP C", "Importaciones de bienes corrientes — cuota", get("ded_imp_corr_cuota"), S2)
    r.add("BI IMP I", "Importaciones de bienes de inversión — base", get("ded_imp_inv_base"), S2)
    ded += r.add("CU IMP I", "Importaciones de bienes de inversión — cuota", get("ded_imp_inv_cuota"), S2)
    r.add("TOTAL DED", "Total cuotas a deducir", ded, S2)
    if get("imp_sin_dua"):
        r.warnings.append("Hay compras fuera de Canarias sin DUA: el IGIC de la importación solo se deduce con el DUA. "
                          "Regístralo como factura recibida (número de 18 caracteres).")

    diff = r.add("DIF", "Diferencia (devengado − deducible)", dev - ded, S3)
    pending = _d(inputs, "compensar_anteriores", _igic_previous_to_compensate(user_id, year, period))
    r.inputs["compensar_anteriores"] = pending
    applied = min(pending, max(diff, ZERO))
    r.add("COMP", "Cuotas a compensar de periodos anteriores aplicadas", applied, S3)
    r.add("COMP PEND", "Cuotas pendientes de compensar en periodos posteriores", pending - applied, S3)
    prev = _d(inputs, "complementaria", ZERO)
    if prev:
        r.add("ANT", "A deducir: resultado de la autoliquidación anterior (complementaria)", prev, S3)
    result = r.add("RES", "Resultado de la autoliquidación", diff - applied - prev, S3)

    for code, label, key in (("EXENTAS", "Operaciones exentas", "exentas"),
                             ("EXPORT", "Exportaciones y envíos fuera de Canarias", "exportaciones"),
                             ("NO SUJ", "Operaciones no sujetas", "no_sujetas"),
                             ("ISP EMIT", "Operaciones con inversión del sujeto pasivo (emitidas)", "isp_emitidas")):
        if get(key):
            r.add(code, label, get(key), S4)
    r.result = money(result)
    last = period == "4T"
    r.result_type = "ingresar" if result > 0 else "cero" if result == 0 else ("devolver" if last else "compensar")
    if ind.is_repep(profile):
        r.warnings.append("Estás en el régimen especial del pequeño empresario o profesional (REPEP): no presentas el "
                          "420 (salvo que renuncies). En enero presentas el resumen anual 425 con tu volumen de "
                          "operaciones.")
    if profile is not None and profile.comunidad_autonoma != "CN":
        r.warnings.append("Tu domicilio fiscal no está en Canarias: el 420 solo lo presentan los sujetos pasivos del "
                          "IGIC. Revisa tu comunidad autónoma en Mi perfil.")
    if last and result < 0:
        r.warnings.append("4.º trimestre con resultado negativo: puedes pedir la devolución o compensarlo en el "
                          "primer trimestre del año siguiente.")
    r.warnings.append("El 420 se presenta en la sede de la Agencia Tributaria Canaria con su programa de ayuda (no en "
                      "la AEAT). Las referencias de cada importe corresponden a los apartados del formulario.")
    r.summary = f"IGIC devengado {dev:.2f} € − deducible {ded:.2f} €"
    return r


def calc_425(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    """Declaración-resumen anual del IGIC (régimen general y REPEP)."""
    profile = _profile(user_id)
    r = CalcResult("425", year, "0A", inputs=dict(inputs or {}))
    r.official_codes = False
    a = _igic_breakdown(user_id, date(year, 1, 1), date(year, 12, 31))
    get = lambda k: a.get(k, ZERO)  # noqa: E731
    repep = ind.is_repep(profile)
    S1, S2, S3 = "Operaciones del año", "IGIC deducible", "Volumen de operaciones"
    if not repep:
        dev = ZERO
        for k in sorted((k for k in a if k.startswith("dev_base_")), key=lambda x: D(x.split("_")[-1])):
            rate = D(k.split("_")[-1])
            r.add(f"BI {_fmt_rate(rate)} %", f"Base imponible al {_fmt_rate(rate)} %", a[k], S1)
            dev += r.add(f"CU {_fmt_rate(rate)} %", f"Cuota al {_fmt_rate(rate)} %", get(f"dev_cuota_{_key(rate)}"), S1)
        if get("mod_base"):
            r.add("BI MOD", "Modificación de bases (rectificativas)", get("mod_base"), S1)
            dev += r.add("CU MOD", "Modificación de cuotas", get("mod_cuota"), S1)
        if get("isp_base"):
            r.add("BI ISP", "Inversión del sujeto pasivo — base", get("isp_base"), S1)
            dev += r.add("CU ISP", "Inversión del sujeto pasivo — cuota", get("isp_cuota"), S1)
        r.add("TOTAL DEV", "Total cuotas devengadas", dev, S1)
        ded = sum((v for k, v in a.items() if k.startswith("ded_") and k.endswith("_cuota")), ZERO)
        r.add("TOTAL DED", "Total cuotas deducibles", ded, S2)
        q = [calc_420(user_id, year, f"{i}T", {}) for i in range(1, 5)]
        r.tables.append({"title": "Autoliquidaciones trimestrales (420)", "columns": ["Trimestre", "Resultado"],
                         "keys": ["periodo", "resultado"],
                         "rows": [{"periodo": f"{i + 1}T", "resultado": x.result} for i, x in enumerate(q)]})
    r.add("VOLUMEN", "Volumen total de operaciones (sin IGIC)", get("volumen"), S3)
    r.add("EXENTAS", "Operaciones exentas" + (" (franquicia del pequeño empresario)" if repep else ""), get("exentas"), S3)
    if get("exportaciones"):
        r.add("EXPORT", "Exportaciones y envíos fuera de Canarias", get("exportaciones"), S3)
    r.result_type = "informativa"
    if repep:
        r.warnings.append(f"Pequeño empresario o profesional: el 425 informa de tu volumen de operaciones. Si en {year} "
                          f"superaste {ind.REPEP_LIMIT:,.0f} €, desde enero quedas excluido del régimen y repercutes "
                          "IGIC (presenta el modelo 400 de modificación).".replace(",", "."))
        if get("volumen") > ind.REPEP_LIMIT:
            r.warnings.append(f"Tu volumen de operaciones de {year} supera {ind.REPEP_LIMIT:,.0f} €: el año que viene "
                              "no puedes seguir en el REPEP.".replace(",", "."))
    r.warnings.append("El 425 se presenta en enero en la sede de la Agencia Tributaria Canaria, junto con el último "
                      "420 del año.")
    r.summary = f"Volumen de operaciones {get('volumen'):.2f} €"
    return r


# ---------------------------------------------------------------------------
# IPSI (Ceuta y Melilla)
# ---------------------------------------------------------------------------
def calc_ipsi(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    inputs = inputs or {}
    start, end = period_range(year, period)
    profile = _profile(user_id)
    ccaa = getattr(profile, "comunidad_autonoma", None)
    city = ind.CITIES.get(ccaa)
    r = CalcResult("IPSI", year, period, inputs=dict(inputs))
    r.official_codes = False
    S1, S2, S3 = "IPSI devengado (operaciones interiores)", "Resultado", "Información adicional"
    agg: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for inv in _invoices(user_id, "emitida", start, end):
        if (inv.tax_kind or "IVA") != "IPSI":
            continue
        if inv.operation_kind == "nacional":
            for g in inv.vat_breakdown():
                pre = "mod" if inv.invoice_type.startswith("R") else f"dev_{_key(g['rate'])}"
                agg[f"{pre}_base"] += D(g["base"]); agg[f"{pre}_cuota"] += D(g["vat"])
        else:
            agg["otras"] += D(inv.base_total)
    soportado = sum((D(i.vat_total) for i in _invoices(user_id, "recibida", start, end)
                     if (i.tax_kind or "IVA") == "IPSI"), ZERO)
    dev = ZERO
    rates = sorted({D(k.split("_")[1]) for k in agg if k.startswith("dev_")} |
                   ({city["tipo_servicios"]} if city else set()))
    for rate in rates:
        k = _key(rate)
        r.add(f"BI {_fmt_rate(rate)} %", f"Base imponible al {_fmt_rate(rate)} %", agg.get(f"dev_{k}_base", ZERO), S1)
        dev += r.add(f"CU {_fmt_rate(rate)} %", f"Cuota al {_fmt_rate(rate)} %", agg.get(f"dev_{k}_cuota", ZERO), S1)
    if agg.get("mod_base"):
        r.add("BI MOD", "Modificación de bases (rectificativas)", agg["mod_base"], S1)
        dev += r.add("CU MOD", "Modificación de cuotas", agg["mod_cuota"], S1)
    r.add("TOTAL DEV", "Total cuota devengada", dev, S1)
    ded = _d(inputs, "cuotas_deducibles", ZERO)
    r.inputs["cuotas_deducibles"] = ded
    if ded:
        r.add("DED", "Cuotas deducibles (producción o importación de bienes, según tu ordenanza)", ded, S2)
    prev = _d(inputs, "complementaria", ZERO)
    if prev:
        r.add("ANT", "A deducir: resultado de la autoliquidación anterior (complementaria)", prev, S2)
    result = r.add("RES", "Resultado a ingresar", dev - ded - prev, S2)
    if agg.get("otras"):
        r.add("OTRAS", "Operaciones exentas, no sujetas o exportaciones", agg["otras"], S3)
    if soportado:
        r.add("SOPORT", "IPSI soportado en tus gastos (no deducible: es más gasto en el IRPF)", soportado, S3)
    r.result = money(result)
    r.result_type = "ingresar" if result > 0 else "cero" if result == 0 else "negativa"
    if city is None:
        r.warnings.append("El IPSI solo se aplica en Ceuta y Melilla: indica tu comunidad autónoma en Mi perfil.")
    else:
        r.warnings.append(f"Se presenta ante {city['gestor']}"
                          + (f" (modelo {city['modelo']})" if city["modelo"] else "")
                          + f": 1.º, 2.º y 3.er trimestre en los 20 primeros días del mes siguiente; 4.º trimestre hasta el "
                            f"{city['jan_end']} de enero.")
    r.warnings.append("Las cuotas de IPSI que pagas por servicios, inmuebles o electricidad no se deducen (art. 20.3 "
                      "Ley 8/1991): la app las suma como gasto de tu actividad. Los tipos los fija cada año la "
                      "ordenanza fiscal de tu ciudad: el general de servicios es el 4 %.")
    r.summary = f"IPSI devengado {dev:.2f} €"
    return r


# ---------------------------------------------------------------------------
# 369 — Ventanilla única, régimen de la Unión
# ---------------------------------------------------------------------------
def _oss_invoices(user_id: int, start: date, end: date) -> list[Invoice]:
    return [i for i in _invoices(user_id, "emitida", start, end) if i.operation_kind == "oss"]


def calc_369(user_id: int, year: int, period: str, inputs: dict | None = None) -> CalcResult:
    inputs = inputs or {}
    start, end = period_range(year, period)
    profile = _profile(user_id)
    r = CalcResult("369", year, period, inputs=dict(inputs))
    r.official_codes = False
    S1, S2 = "Régimen de la Unión — IVA por Estado miembro de consumo", "Resultado"
    groups: dict[tuple[str, Decimal], list] = defaultdict(lambda: [ZERO, ZERO])
    corrections: dict[tuple[str, str], Decimal] = defaultdict(lambda: ZERO)
    for inv in _oss_invoices(user_id, start, end):
        country = ind.eu_code(inv.oss_country or inv.contact_country)
        orig = inv.rectified_invoice if inv.invoice_type.startswith("R") else None
        orig_date = (orig.operation_date or orig.issue_date) if orig is not None else None
        if orig_date is not None and orig_date < start:
            q = (orig_date.month - 1) // 3 + 1
            corrections[(country, f"{q}T {orig_date.year}")] += D(inv.vat_total)
            continue
        for g in inv.vat_breakdown():
            groups[(country, D(g["rate"]).normalize())][0] += D(g["base"])
            groups[(country, D(g["rate"]).normalize())][1] += D(g["vat"])
    total = ZERO
    rows = []
    for (country, rate), (base, cuota) in sorted(groups.items()):
        std = ind.EU_STANDARD_RATES.get(country)
        kind = "general" if std is not None and rate == std else "reducido"
        name = ind.country_name(country)
        r.add(f"{country} BI {_fmt_rate(rate)} %", f"{name} · tipo {kind} {_fmt_rate(rate)} % — base imponible", base, S1)
        total += r.add(f"{country} CU {_fmt_rate(rate)} %", f"{name} · tipo {kind} {_fmt_rate(rate)} % — cuota", cuota, S1)
        rows.append({"pais": f"{name} ({'EL' if country == 'GR' else country})", "tipo": f"{_fmt_rate(rate)} % ({kind})",
                     "base": money(base), "cuota": money(cuota)})
    r.tables.append({"title": "Detalle por Estado miembro de consumo", "columns": ["País", "Tipo", "Base", "Cuota"],
                     "keys": ["pais", "tipo", "base", "cuota"], "rows": rows})
    corr_total = ZERO
    if corrections:
        crow = []
        for (country, per), amount in sorted(corrections.items()):
            corr_total += amount
            crow.append({"pais": ind.country_name(country), "periodo": per, "cuota": money(amount)})
        r.tables.append({"title": "Correcciones de periodos anteriores (rectificativas)",
                         "columns": ["País", "Periodo corregido", "Cuota"], "keys": ["pais", "periodo", "cuota"],
                         "rows": crow})
        r.add("CORR", "Correcciones de declaraciones anteriores", corr_total, S2)
    r.add("TOTAL", "Total IVA devengado en otros Estados miembros", total, S2)
    result = r.add("RES", "Importe a ingresar", total + corr_total, S2)
    r.result = money(result)
    r.result_type = "ingresar" if result > 0 else "cero" if result == 0 else "negativa"
    st = ind.oss_status(user_id, year)
    r.tables.append({"title": "Umbral de 10.000 € (ventas a distancia y servicios electrónicos a particulares de la UE)",
                     "columns": ["Concepto", "Importe"], "keys": ["concepto", "importe"],
                     "rows": [{"concepto": f"Año {year - 1}", "importe": st["ventas_anio_anterior"]},
                              {"concepto": f"Año {year}", "importe": st["ventas_anio_en_curso"]}]})
    if not (profile and profile.oss_registrado):
        r.warnings.append("No consta tu alta en la ventanilla única: el 369 solo lo presentan quienes se han dado de "
                          "alta con el formulario 035. Si superas 10.000 €, date de alta y márcalo en Mi perfil.")
    r.warnings.append("En el 369 no se deduce IVA soportado: el IVA de tus gastos se sigue deduciendo en el 303. Los "
                      "importes se declaran en euros y se ingresa el total; la AEAT reparte el IVA a cada país.")
    r.warnings.append("Plazo: hasta el último día del mes siguiente al trimestre (30 de abril, 31 de julio, 31 de "
                      "octubre y 31 de enero). Hay que presentarlo aunque no haya operaciones (declaración a cero).")
    r.summary = f"IVA de otros Estados miembros {total:.2f} €"
    return r


# ---------------------------------------------------------------------------
# 720 y 721 — bienes y monedas virtuales en el extranjero
# ---------------------------------------------------------------------------
def calc_720(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    from . import extranjero

    return extranjero.calc(user_id, year, "720", inputs)


def calc_721(user_id: int, year: int, period: str = "0A", inputs: dict | None = None) -> CalcResult:
    from . import extranjero

    return extranjero.calc(user_id, year, "721", inputs)


CALCULATORS = {"420": calc_420, "425": calc_425, "IPSI": calc_ipsi, "369": calc_369, "720": calc_720,
               "721": calc_721}
