"""Liquidación (finiquito) e indemnización al terminar un contrato.

* Vacaciones devengadas y no disfrutadas (art. 38 ET): se pagan con el salario diario y cotizan.
* Partes proporcionales de las pagas extra no prorrateadas (art. 31 ET): ya cotizaron con la prorrata mensual.
* Indemnización (art. 49, 53 y 56 ET): fin de contrato temporal 12 días/año; despido objetivo 20 días/año con un
  máximo de 12 mensualidades; despido improcedente 33 días/año con un máximo de 24 mensualidades. Los periodos
  inferiores al año se prorratean por meses y la fracción de mes cuenta como mes completo.
  Exenta de IRPF en la cuantía obligatoria del ET, con el límite de 180.000 € (art. 7.e LIRPF), y no cotiza
  (art. 147.2.c LGSS).
* Falta de preaviso: el salario de los días no preavisados (art. 49.1.c y 53.1.c ET).

Los contratos anteriores al 12/02/2012 tienen un régimen transitorio de 45 días/año (DT 11.ª ET): la app lo avisa y
calcula con el régimen actual; en esos casos revisa el importe con el convenio o un graduado social.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal as D

from .payroll import TEMPORAL, _extra_months, dec, es, extra_amount, extras_per_year, r2

CAUSES = {
    "fin_contrato": ("Fin de contrato temporal", 12, None),
    "despido_objetivo": ("Despido objetivo (causas económicas, técnicas, organizativas o de producción)", 20, 12),
    "despido_improcedente": ("Despido improcedente (reconocido o declarado)", 33, 24),
    "despido_disciplinario": ("Despido disciplinario procedente", 0, None),
    "dimision": ("Baja voluntaria del trabajador (dimisión)", 0, None),
    "periodo_prueba": ("No superación del periodo de prueba", 0, None),
    "mutuo_acuerdo": ("Mutuo acuerdo", 0, None),
    "jubilacion": ("Jubilación del trabajador", 0, None),
}
PREAVISO = {"fin_contrato": 15, "despido_objetivo": 15, "dimision": 0}
EXENCION_MAX = D("180000")


def _months_between(start: date, end: date) -> int:
    """Meses de servicio, contando la fracción de mes como mes completo."""
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day >= start.day - 1 or months == 0:
        months += 1
    return max(months, 1)


def daily_salary(contract) -> D:
    anual = dec(contract.salario_bruto_anual) + dec(contract.complementos_mes) * 12
    return (anual / D(365)).quantize(D("0.0001"))


def vacation_days_pending(contract, end: date, enjoyed: D) -> D:
    start = max(contract.start_date, date(end.year, 1, 1))
    year_days = 366 if (end.year % 4 == 0 and (end.year % 100 != 0 or end.year % 400 == 0)) else 365
    devengadas = D(contract.vacaciones_dias or 30) * D((end - start).days + 1) / D(year_days)
    return max((devengadas - dec(enjoyed)).quantize(D("0.01")), D("0"))


def compute(contract, end: date, cause: str, vacaciones_disfrutadas=0, preaviso_no_dado_dias=None) -> dict:
    if cause not in CAUSES:
        raise ValueError(f"Causa desconocida: {cause}. Usa una de: {', '.join(CAUSES)}")
    if end < contract.start_date:
        raise ValueError("La fecha de baja es anterior al inicio del contrato.")
    label, dias_ano, tope_meses = CAUSES[cause]
    diario = daily_salary(contract)
    lineas, avisos = [], []

    vac = vacation_days_pending(contract, end, dec(vacaciones_disfrutadas))
    if vac:
        lineas.append({"concepto": f"Vacaciones no disfrutadas ({es(vac)} días)", "importe": r2(diario * vac),
                       "cotiza": True, "tributa": True,
                       "nota": f"{contract.vacaciones_dias or 30} días/año devengados hasta la baja, menos los disfrutados; "
                               f"salario diario {es(diario)} €"})

    if extras_per_year(contract) and not contract.pagas_prorrateadas:
        paid_months = _extra_months(contract)
        for m in paid_months:
            if m == end.month and m in (6, 12):
                continue  # la paga de este mes ya va en la nómina mensual
            if m == 6:
                a = date(end.year, 1, 1) if end.month <= 6 else None
            elif m == 12:
                a = date(end.year, 7, 1) if end.month >= 7 else None
            else:
                a = date(end.year, 1, 1)
            if a is None:
                continue
            a = max(a, contract.start_date)
            if end < a:
                continue
            period_days = 181 if m == 6 else (184 if m == 12 else 365)
            frac = min(D((end - a).days + 1) / D(period_days), D(1))
            imp = r2(extra_amount(contract) * frac)
            if imp:
                nombre = {6: "verano", 12: "Navidad"}.get(m, "beneficios")
                lineas.append({"concepto": f"Parte proporcional de la paga extra de {nombre}", "importe": imp,
                               "cotiza": False, "tributa": True,
                               "nota": f"{es(frac * 100)} % de la paga. Ya cotizó con la prorrata mensual."})

    pre = int(preaviso_no_dado_dias or 0)
    if pre:
        lineas.append({"concepto": f"Falta de preaviso ({pre} días)", "importe": r2(diario * pre), "cotiza": True,
                       "tributa": True, "salarial": False,
                       "nota": "Indemnización por los días no preavisados (arts. 49.1.c y 53.1.c ET)"})
    obligatorio = PREAVISO.get(cause, 0)
    if cause == "fin_contrato" and (end - contract.start_date).days < 365:
        obligatorio = 0

    indem = exenta = D("0")
    meses = _months_between(contract.start_date, end)
    if dias_ano:
        if cause == "fin_contrato" and contract.tipo not in TEMPORAL:
            avisos.append("El contrato no es temporal: un «fin de contrato» de un indefinido no existe; usa la causa "
                          "correcta (despido, dimisión…).")
        if cause == "fin_contrato" and contract.tipo in {"sustitucion", "formacion_alternancia"}:
            dias_ano = 0
            avisos.append("Los contratos de sustitución y de formación en alternancia no tienen indemnización al "
                          "terminar (art. 49.1.c ET).")
        bruto = diario * D(dias_ano) * D(meses) / D(12)
        if tope_meses:
            tope = diario * D(365) / D(12) * D(tope_meses)
            if bruto > tope:
                avisos.append(f"Indemnización limitada a {tope_meses} mensualidades.")
                bruto = tope
        indem = r2(bruto)
        exenta = min(indem, EXENCION_MAX)
        if indem:
            lineas.append({"concepto": f"Indemnización: {label.lower()} ({dias_ano} días/año, {meses} meses)",
                           "importe": exenta, "cotiza": False, "tributa": False, "indemnizacion": True,
                           "nota": "Exenta de IRPF (art. 7.e LIRPF) y de cotización (art. 147.2 LGSS)"})
            if indem > exenta:
                lineas.append({"concepto": "Indemnización: exceso sobre el límite exento", "importe": r2(indem - exenta),
                               "cotiza": False, "tributa": True, "indemnizacion": True})
        if contract.start_date < date(2012, 2, 12) and cause == "despido_improcedente":
            avisos.append("Contrato anterior al 12/02/2012: el tramo previo se indemniza a 45 días/año (DT 11.ª ET). "
                          "Recalcula ese tramo antes de pagar.")
    if cause == "despido_improcedente":
        avisos.append("La exención del despido improcedente exige reconocerlo en conciliación (SMAC) o sentencia.")
    corto = contract.tipo in TEMPORAL and (end - contract.start_date).days + 1 <= 30
    return {"causa": cause, "causa_texto": label, "fecha_baja": end.isoformat(), "salario_diario": float(r2(diario)),
            "vacaciones_pendientes": float(vac), "meses_servicio": meses, "preaviso_obligatorio_dias": obligatorio, "indemnizacion": float(indem),
            "indemnizacion_exenta": float(exenta), "contrato_corto": corto,
            "lineas": [{**ln, "importe": float(ln["importe"])} for ln in lineas], "avisos": avisos,
            "fuentes": ["estatuto-trabajadores", "ley-irpf", "lgss"]}
