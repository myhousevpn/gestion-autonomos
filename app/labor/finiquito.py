"""Liquidación (finiquito) e indemnización al terminar un contrato.

* Vacaciones devengadas y no disfrutadas (art. 38 ET): se pagan con el salario diario y cotizan.
* Partes proporcionales de las pagas extra no prorrateadas (art. 31 ET): ya cotizaron con la prorrata mensual.
* Indemnización (art. 49, 53 y 56 ET): fin de contrato temporal 12 días/año; despido objetivo 20 días/año con un
  máximo de 12 mensualidades; despido improcedente 33 días/año con un máximo de 24 mensualidades. Los periodos
  inferiores al año se prorratean por meses y la fracción de mes cuenta como mes completo.
  Las de despido están exentas de IRPF en la cuantía obligatoria del ET, con el límite de 180.000 € (art. 7.e
  LIRPF). La de fin de contrato temporal NO lo está (no es un despido): tributa y lleva retención. Ninguna cotiza
  (art. 147.2.c LGSS).
* Falta de preaviso: el salario de los días no preavisados (art. 49.1.c y 53.1.c ET).

Despido improcedente de contratos anteriores al 12/02/2012 (DT 11.ª ET): 45 días por año por el tiempo anterior a
esa fecha y 33 por el posterior, con un máximo de 720 días de salario; si el primer tramo ya supera los 720 días,
ese importe es el máximo, sin pasar de 42 mensualidades.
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


def _add_months(d: date, months: int) -> date:
    import calendar

    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _months_between(start: date, end: date) -> int:
    """Meses de servicio entre dos fechas (ambas incluidas), contando la fracción de mes como mes completo.

    Del 15-3-2020 al 14-3-2026 son exactamente 72 meses; un día más, 73."""
    stop = date.fromordinal(end.toordinal() + 1)  # primer día que ya no se trabaja
    months = (stop.year - start.year) * 12 + (stop.month - start.month)
    if stop.day < start.day:
        months -= 1
    if _add_months(start, months) < stop:
        months += 1
    return max(months, 1)


REFORMA_2012 = date(2012, 2, 12)  # entrada en vigor del RDL 3/2012 (DT 11.ª ET)


def _improcedente_days(start: date, end: date) -> tuple[D, str]:
    """Días de salario de la indemnización por despido improcedente y cómo se han calculado."""
    if start >= REFORMA_2012:
        meses = _months_between(start, end)
        dias = D(33) * D(meses) / D(12)
        return min(dias, D(720)), f"33 días/año, {meses} meses"
    m1 = _months_between(start, date(2012, 2, 11))
    m2 = _months_between(REFORMA_2012, end) if end >= REFORMA_2012 else 0
    d1, d2 = D(45) * D(m1) / D(12), D(33) * D(m2) / D(12)
    if d1 > 720:
        dias = min(d1, D(42 * 30))
    else:
        dias = min(d1 + d2, D(720))
    return dias, f"45 días/año hasta el 11/02/2012 ({m1} meses) y 33 después ({m2} meses), DT 11.ª ET"


def daily_salary(contract) -> D:
    """Salario diario con toda la precisión (se redondea el importe final, no el salario)."""
    anual = dec(contract.salario_bruto_anual) + dec(contract.complementos_mes) * 12
    return anual / D(365)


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
        detalle = f"{dias_ano} días/año, {meses} meses"
        if cause == "despido_improcedente":
            dias, detalle = _improcedente_days(contract.start_date, end)
            bruto = diario * dias
            if dias in (D(720), D(42 * 30)):
                avisos.append("Indemnización limitada al máximo legal (720 días de salario; 42 mensualidades si el "
                              "tramo anterior a 2012 ya lo superaba).")
        else:
            bruto = diario * D(dias_ano) * D(meses) / D(12)
            if tope_meses:
                tope = diario * D(365) / D(12) * D(tope_meses)
                if bruto > tope:
                    avisos.append(f"Indemnización limitada a {tope_meses} mensualidades.")
                    bruto = tope
        indem = r2(bruto)
        if cause == "fin_contrato":
            # No es un despido: la exención del art. 7.e LIRPF no se aplica. Tributa como rendimiento del trabajo.
            exenta = D("0")
            if indem:
                lineas.append({"concepto": f"Indemnización: {label.lower()} ({detalle})",
                               "importe": indem, "cotiza": False, "tributa": True, "indemnizacion": True,
                               "nota": "Sujeta a IRPF y a retención (no es un despido: el art. 7.e LIRPF no se "
                                       "aplica); no cotiza (art. 147.2.c LGSS)"})
        else:
            exenta = min(indem, EXENCION_MAX)
            if indem:
                lineas.append({"concepto": f"Indemnización: {label.lower()} ({detalle})",
                               "importe": exenta, "cotiza": False, "tributa": False, "indemnizacion": True,
                               "nota": "Exenta de IRPF (art. 7.e LIRPF) y de cotización (art. 147.2 LGSS)"})
                if indem > exenta:
                    lineas.append({"concepto": "Indemnización: exceso sobre el límite exento",
                                   "importe": r2(indem - exenta), "cotiza": False, "tributa": True,
                                   "indemnizacion": True})
    if cause == "despido_improcedente":
        avisos.append("La exención del despido improcedente exige reconocerlo en conciliación (SMAC) o sentencia.")
    corto = contract.tipo in TEMPORAL and (end - contract.start_date).days + 1 <= 30
    return {"causa": cause, "causa_texto": label, "fecha_baja": end.isoformat(), "salario_diario": float(r2(diario)),
            "vacaciones_pendientes": float(vac), "meses_servicio": meses, "preaviso_obligatorio_dias": obligatorio, "indemnizacion": float(indem),
            "indemnizacion_exenta": float(exenta), "contrato_corto": corto,
            "lineas": [{**ln, "importe": float(ln["importe"])} for ln in lineas], "avisos": avisos,
            "fuentes": ["estatuto-trabajadores", "ley-irpf", "lgss"]}
