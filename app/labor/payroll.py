"""Cálculo de la nómina mensual (recibo de salarios de la Orden ESS/2098/2014).

* Bases de cotización: remuneración del mes + prorrata de pagas extra no prorrateadas (art. 23 RD 2064/1995),
  topes por grupo de cotización y base máxima (Orden PJC/297/2026); las horas extra solo entran en la base de
  contingencias profesionales.
* Cuotas del trabajador y de la empresa con los tipos de la orden de cotización, MEI y solidaridad.
* Retención del IRPF con el procedimiento general (``irpf.py``), salvo que el trabajador tenga un tipo forzado
  (tipo superior pedido por escrito o tablas forales del País Vasco y Navarra, que no son las estatales).

Todo importe se redondea a céntimos. El resultado guarda cada línea con su explicación y su fuente.
"""
from __future__ import annotations

import calendar
import json
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal as D

from . import irpf
from .params import DAILY_GROUPS, Params, params_for

ZERO = D("0")


def r2(x) -> D:
    return D(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def es(x, places: int = 2) -> str:
    """Número con formato español: 1.234,56 (sin ceros sobrantes en porcentajes)."""
    v = D(str(x)).quantize(D(1).scaleb(-places), rounding=ROUND_HALF_UP)
    txt = f"{v:,.{places}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return txt


def dec(x, default=ZERO) -> D:
    try:
        return D(str(x)) if x not in (None, "") else default
    except Exception:  # noqa: BLE001
        return default


@dataclass
class Linea:
    concepto: str
    importe: D
    tipo: str  # devengo | deduccion | empresa | base | info
    cotiza: bool = True
    tributa: bool = True
    nota: str = ""
    salarial: bool = True  # recibo de salarios: percepción salarial o no salarial (Orden ESS/2098/2014)

    def as_dict(self):
        return {"concepto": self.concepto, "importe": float(self.importe), "tipo": self.tipo, "cotiza": self.cotiza,
                "tributa": self.tributa, "nota": self.nota, "salarial": self.salarial}


@dataclass
class Nomina:
    year: int
    month: int
    days: int
    lineas: list = field(default_factory=list)
    bccc: D = ZERO
    bccp: D = ZERO
    base_irpf: D = ZERO
    devengado: D = ZERO
    deducciones: D = ZERO
    liquido: D = ZERO
    ss_trabajador: D = ZERO
    ss_empresa: D = ZERO
    irpf_pct: D = ZERO
    irpf_importe: D = ZERO
    indemnizacion: D = ZERO
    pago_delegado: D = ZERO  # prestación de IT que adelanta la empresa y descuenta de los seguros sociales
    coste_empresa: D = ZERO
    retencion: dict = field(default_factory=dict)
    avisos: list = field(default_factory=list)
    fuentes: list = field(default_factory=list)

    def add(self, *a, **kw) -> Linea:
        ln = Linea(*a, **kw)
        self.lineas.append(ln)
        return ln

    def as_dict(self) -> dict:
        return {"year": self.year, "month": self.month, "dias": self.days,
                "lineas": [ln.as_dict() for ln in self.lineas],
                "bases": {"contingencias_comunes": float(self.bccc), "contingencias_profesionales": float(self.bccp),
                          "irpf": float(self.base_irpf)},
                "totales": {"devengado": float(self.devengado), "deducciones": float(self.deducciones),
                            "liquido": float(self.liquido), "ss_trabajador": float(self.ss_trabajador),
                            "ss_empresa": float(self.ss_empresa), "irpf_pct": float(self.irpf_pct),
                            "irpf": float(self.irpf_importe), "indemnizacion": float(self.indemnizacion),
                            "pago_delegado": float(self.pago_delegado),
                            "coste_empresa": float(self.coste_empresa)},
                "retencion": self.retencion, "avisos": self.avisos, "fuentes": self.fuentes}


# Contratos de duración determinada (indemnización de fin de contrato, tipo mínimo de IRPF…)
TEMPORAL = {"temporal_produccion", "sustitucion", "formacion_alternancia", "practica_profesional"}
# De ellos, solo el temporal por circunstancias de la producción cotiza por desempleo al tipo de duración
# determinada (6,70 % + 1,60 %). Los formativos, los de sustitución y relevo y los celebrados con personas con
# discapacidad (≥ 33 %) cotizan al tipo general de los indefinidos (5,50 % + 1,55 %): orden anual de cotización.
DESEMPLEO_DURACION_DETERMINADA = {"temporal_produccion"}


def unemployment_is_temporary(contract, employee=None) -> bool:
    if contract.tipo not in DESEMPLEO_DURACION_DETERMINADA:
        return False
    return not (employee is not None and (getattr(employee, "discapacidad", "") or "") in {"33", "33mov", "65"})


def month_bounds(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def days_worked(contract, year: int, month: int) -> int:
    """Días de alta en el mes, en base 30 para salarios mensuales (meses completos = 30)."""
    start, end = month_bounds(year, month)
    a = max(start, contract.start_date)
    b = min(end, contract.extinction_date or contract.end_date or end)
    if b < a:
        return 0
    if a == start and b == end:
        return 30
    days = (b - a).days + 1
    return min(days, 30)


def monthly_salary(contract) -> D:
    pagas = int(contract.num_pagas or 12)
    return r2(dec(contract.salario_bruto_anual) / pagas)


def extra_amount(contract) -> D:
    """Importe de cada paga extra (igual a una mensualidad de salario base)."""
    return monthly_salary(contract)


def extras_per_year(contract) -> int:
    return max(int(contract.num_pagas or 12) - 12, 0)


def annual_gross(contract, year: int) -> D:
    """Retribución íntegra prevista en el año natural (RETRIB del algoritmo), proporcional a la duración."""
    start = max(contract.start_date, date(year, 1, 1))
    end = min(contract.extinction_date or contract.end_date or date(year, 12, 31), date(year, 12, 31))
    if end < start:
        return ZERO
    days = (end - start).days + 1
    full = dec(contract.salario_bruto_anual) + dec(contract.complementos_mes) * 12
    total_days = 366 if calendar.isleap(year) else 365
    return r2(full * D(days) / D(total_days))


def _extra_months(contract) -> list[int]:
    n = extras_per_year(contract)
    if n <= 0 or contract.pagas_prorrateadas:
        return []
    return [6, 12, 3][:n] if n <= 3 else [6, 12, 3]


def _semester_fraction(contract, year: int, month: int) -> D:
    """Parte devengada de la paga extra que se cobra en ``month`` (devengo semestral)."""
    if month == 6:
        a, b = date(year, 1, 1), date(year, 6, 30)
    elif month == 12:
        a, b = date(year, 7, 1), date(year, 12, 31)
    else:  # tercera paga (p. ej. de beneficios): se devenga el año anterior
        a, b = date(year - 1, 1, 1), date(year - 1, 12, 31)
    s = max(a, contract.start_date)
    e = min(b, contract.extinction_date or contract.end_date or b)
    if e < s:
        return ZERO
    return (D((e - s).days + 1) / D((b - a).days + 1)).quantize(D("0.0001"))


IT_TIPOS = {"comun": "enfermedad común o accidente no laboral", "profesional": "accidente de trabajo o enfermedad profesional"}


def it_days(v: dict, contract, year: int, month: int) -> dict | None:
    """Días de incapacidad temporal del mes y quién los paga (art. 169-176 LGSS, RD 1300/1995 y Orden 25/11/1966).

    Contingencias comunes: días 1-3 sin prestación (salvo convenio), 4-15 a cargo de la empresa al 60 %, 16-20 al
    60 % y desde el 21 al 75 % en pago delegado (la empresa lo adelanta y lo descuenta de los seguros sociales).
    Contingencias profesionales: el día de la baja lo paga la empresa como salario; desde el siguiente, 75 % en pago
    delegado."""
    from datetime import timedelta

    start_raw = v.get("it_inicio")
    if not start_raw:
        return None
    from datetime import datetime as _dt

    start = start_raw if isinstance(start_raw, date) else _dt.strptime(str(start_raw)[:10], "%Y-%m-%d").date()
    end_raw = v.get("it_fin")
    end = (end_raw if isinstance(end_raw, date) else _dt.strptime(str(end_raw)[:10], "%Y-%m-%d").date()) \
        if end_raw else None
    kind = v.get("it_tipo") or "comun"
    if kind not in IT_TIPOS:
        raise ValueError("Tipo de IT: comun o profesional.")
    a, b = month_bounds(year, month)
    last = min(b, end or b, contract.extinction_date or contract.end_date or b)
    first = max(a, start)
    out = {"tipo": kind, "sin": 0, "empresa60": 0, "delegado60": 0, "delegado75": 0, "dias": 0}
    d = first
    while d <= last:
        n = (d - start).days + 1
        if kind == "profesional":
            if n >= 2:
                out["delegado75"] += 1
                out["dias"] += 1
        else:
            out["dias"] += 1
            if n <= 3:
                out["sin"] += 1
            elif n <= 15:
                out["empresa60"] += 1
            elif n <= 20:
                out["delegado60"] += 1
            else:
                out["delegado75"] += 1
        d += timedelta(days=1)
    full_month = first == a and last == b and out["dias"] == (b - a).days + 1
    out["dias30"] = 30 if full_month else out["dias"]
    return out if out["dias"] else None


def perceptor_from(employee) -> irpf.Perceptor:
    def js(v):
        try:
            return json.loads(v) if isinstance(v, str) and v else (v or [])
        except ValueError:
            return []
    return irpf.Perceptor(
        anio_nacimiento=employee.birth_date.year if employee.birth_date else None,
        situacion=int(employee.situacion_familiar or 3),
        descendientes=js(employee.descendientes), ascendientes=js(employee.ascendientes),
        discapacidad=employee.discapacidad or "", movilidad_geografica=bool(employee.movilidad_geografica),
        prestamo_vivienda=bool(employee.prestamo_vivienda),
        pension_compensatoria=dec(employee.pension_compensatoria), anualidades_alimentos=dec(employee.anualidades_alimentos))


def worker_ss_rate(p: Params, temporal: bool) -> D:
    des = p.desempleo_temporal if temporal else p.desempleo_indefinido
    return p.cc[1] + des[1] + p.fp[1] + p.mei[1]


def compute(contract, employee, year: int, month: int, variables: dict | None = None, foral: bool = False,
            previous: dict | None = None, finiquito: dict | None = None) -> Nomina:
    """Calcula la nómina de ``month``/``year``.

    ``variables``: horas_extra, horas_extra_fm, incentivos, otros_devengos (lista), otras_deducciones (lista),
    dias (para sobrescribir los días de alta), anticipo.
    ``previous``: {"percibido": D, "retenido": D} del año (regularización del tipo de IRPF).
    ``finiquito``: líneas de liquidación (vacaciones, extras pendientes, indemnización exenta).
    """
    v = variables or {}
    p = params_for(year)
    solo_liquidacion = finiquito is not None  # recibo de liquidación: solo los conceptos del finiquito
    days = 0 if solo_liquidacion else (int(v["dias"]) if str(v.get("dias", "")).strip() else
                                       days_worked(contract, year, month))
    n = Nomina(year=year, month=month, days=days)
    n.fuentes = list(p.fuentes) + ["estatuto-trabajadores", "recibo-salarios", "reglamento-irpf"]
    n.avisos.extend(p.avisos)
    temporal = contract.tipo in TEMPORAL
    desempleo_temporal = unemployment_is_temporary(contract, employee)
    group = int(contract.grupo_cotizacion or 7)
    dim = calendar.monthrange(year, month)[1]
    frac = D(n.days) / D(30)

    # ---------------------------------------------------------------- devengos
    if solo_liquidacion:
        frac = D(0)
    base_mes = monthly_salary(contract)
    if contract.pagas_prorrateadas and extras_per_year(contract):
        base_mes = r2(dec(contract.salario_bruto_anual) / 12)
    it = None if solo_liquidacion else it_days(v, contract, year, month)
    it30 = min(D(it["dias30"]), D(n.days)) if it else ZERO
    frac_alta = frac
    if it:
        frac = max(frac - it30 / D(30), ZERO)  # el salario solo se paga por los días trabajados
    salario = r2(base_mes * frac)
    if salario:
        n.add("Salario base", salario, "devengo",
              nota=f"{es(base_mes)} €/mes × {es(frac * 30, 0)}/30 días" if frac != 1 else f"{int(contract.num_pagas or 12)} pagas al año"
              + (" (pagas extra prorrateadas)" if contract.pagas_prorrateadas and extras_per_year(contract) else ""))
    comp = r2(dec(contract.complementos_mes) * frac)
    if comp:
        n.add("Complementos salariales", comp, "devengo")
    if it:
        prorr_full = extra_amount(contract) * extras_per_year(contract) / 12 \
            if extras_per_year(contract) and not contract.pagas_prorrateadas else ZERO
        br = dec(v.get("it_base_reguladora_diaria"), None) or \
            ((base_mes + dec(contract.complementos_mes) + prorr_full) / D(30)).quantize(D("0.01"))
        txt = IT_TIPOS[it["tipo"]]
        if it["empresa60"]:
            n.add(f"Incapacidad temporal a cargo de la empresa ({it['empresa60']} días al 60 %)",
                  r2(br * D("0.60") * it["empresa60"]), "devengo", cotiza=False, salarial=False,
                  nota=f"Días 4 a 15 de la baja por {txt}; base reguladora {es(br)} €/día")
        pd = r2(br * D("0.60") * it["delegado60"] + br * D("0.75") * it["delegado75"])
        if pd:
            n.add(f"Prestación de IT en pago delegado ({it['delegado60']} días al 60 % y {it['delegado75']} al 75 %)",
                  pd, "devengo", cotiza=False, salarial=False,
                  nota="La adelanta la empresa y la descuenta de los seguros sociales (la paga el INSS o la mutua)")
            n.pago_delegado = pd
        mejora = dec(v.get("it_complemento_pct"), ZERO)
        if mejora:
            prest = sum((ln.importe for ln in n.lineas if ln.concepto.startswith(("Incapacidad temporal", "Prestación de IT"))), ZERO)
            comp_it = r2(max(br * mejora / 100 * it["dias"] - prest, ZERO))
            if comp_it:
                n.add(f"Complemento de IT del convenio (hasta el {es(mejora, 0)} %)", comp_it, "devengo", cotiza=False, salarial=False,
                      nota="Mejora voluntaria de la prestación (percepción no salarial)")
        if it["sin"]:
            n.avisos.append(f"Baja por {txt}: los {it['sin']} primeros días no tienen prestación salvo que el convenio "
                            "los complemente (campo «complemento de IT»).")
        n.avisos.append("Comunica la baja y el alta: los partes médicos llegan a la Seguridad Social por vía "
                        "electrónica, pero la empresa debe enviar los datos adicionales (FDI) por el Sistema RED.")
        n.fuentes.append("lgss")
    for item in v.get("otros_devengos") or []:
        imp = r2(dec(item.get("importe")))
        if imp:
            n.add(item.get("concepto") or "Otro devengo", imp, "devengo", cotiza=bool(item.get("cotiza", True)),
                  tributa=bool(item.get("tributa", True)), salarial=bool(item.get("salarial", True)))
    incent = r2(dec(v.get("incentivos")))
    if incent:
        n.add("Incentivos / comisiones", incent, "devengo")
    he = r2(dec(v.get("horas_extra")))
    hefm = r2(dec(v.get("horas_extra_fm")))
    if he:
        n.add("Horas extraordinarias", he, "devengo", nota="Cotizan aparte (no entran en la base de contingencias comunes)")
    if hefm:
        n.add("Horas extraordinarias por fuerza mayor", hefm, "devengo")
    extra_paid = ZERO
    if month in _extra_months(contract) and not solo_liquidacion:
        fr = _semester_fraction(contract, year, month)
        extra_paid = r2(extra_amount(contract) * fr)
        if extra_paid:
            n.add("Paga extraordinaria", extra_paid, "devengo",
                  nota="Semestre completo" if fr == 1 else f"Parte devengada: {es(fr * 100)} %")
    ns = r2(dec(contract.plus_no_salarial_mes) * frac)
    if ns:
        n.add("Percepciones no salariales (dietas y gastos de locomoción exentos)", ns, "devengo", cotiza=False,
              tributa=False, salarial=False, nota="Exentas dentro de los límites del art. 9 RIRPF; si los superan, pásalas a «otros devengos»")
    if finiquito:
        for item in finiquito.get("lineas", []):
            n.add(item["concepto"], r2(dec(item["importe"])), "devengo", cotiza=item.get("cotiza", True),
                  tributa=item.get("tributa", True), nota=item.get("nota", ""),
                  salarial=item.get("salarial", not item.get("indemnizacion")))
            if item.get("indemnizacion"):
                n.indemnizacion += r2(dec(item["importe"]))

    devengos = [ln for ln in n.lineas if ln.tipo == "devengo"]
    n.devengado = r2(sum((ln.importe for ln in devengos), ZERO))

    # ---------------------------------------------------------------- bases de cotización
    cotizable = sum((ln.importe for ln in devengos if ln.cotiza), ZERO) - extra_paid - he - hefm
    if it:  # durante la IT se cotiza por la base del mes anterior: se mantiene la retribución ordinaria
        cotizable += r2((base_mes + dec(contract.complementos_mes)) * it30 / D(30))
        frac = frac_alta
    prorrata = ZERO
    if extras_per_year(contract) and not contract.pagas_prorrateadas and not solo_liquidacion:
        prorrata = r2(extra_amount(contract) * extras_per_year(contract) / 12 * frac)
    rem = r2(cotizable + prorrata)
    if contract.jornada == "parcial":
        horas_mes = dec(contract.horas_semana, D("20")) * D(dim) / D(7) * frac
        bmin = r2(p.bases_min_hora.get(group, p.bases_min_hora[7]) * horas_mes)
    else:
        bmin = r2(p.base_min_month(group, dim if group in DAILY_GROUPS else 30) * (frac if group not in DAILY_GROUPS else D(n.days) / D(30)))
    bmax = r2(p.base_max_mes * frac)
    if solo_liquidacion:  # vacaciones retribuidas y no disfrutadas y preaviso: cotizan por su importe
        bmin, bmax = ZERO, p.base_max_mes
    n.bccc = min(max(rem, bmin), bmax) if (n.days or solo_liquidacion) else ZERO
    if rem < bmin and n.days and not solo_liquidacion:
        n.avisos.append(f"La remuneración ({es(rem)} €) está por debajo de la base mínima del grupo {group} ({es(bmin)} €): "
                        "se cotiza por la mínima. Revisa que el salario cumple el convenio y el SMI.")
    # Tope mínimo de contingencias profesionales: a tiempo parcial es el de las horas trabajadas (base mínima por
    # hora), no el mensual de la jornada completa.
    min_atep = bmin if contract.jornada == "parcial" else min(p.tope_min_atep * frac, bmax)
    n.bccp = (min(max(rem + he + hefm, min_atep), bmax)
              if (n.days or solo_liquidacion) else ZERO)
    n.add("Remuneración mensual", r2(cotizable), "base", nota="Devengos que cotizan, sin horas extra ni pagas extra")
    if prorrata:
        n.add("Prorrata de pagas extraordinarias", prorrata, "base")
    n.add("Base de contingencias comunes", n.bccc, "base", nota=f"Mínima {es(bmin)} € · máxima {es(bmax)} € (grupo {group})")
    n.add("Base de contingencias profesionales (AT/EP, desempleo, FP, FOGASA)", n.bccp, "base")

    # ---------------------------------------------------------------- cuotas
    des = p.desempleo_temporal if desempleo_temporal else p.desempleo_indefinido
    w = [("Contingencias comunes", p.cc[1], n.bccc), ("MEI (mecanismo de equidad intergeneracional)", p.mei[1], n.bccc),
         ("Desempleo", des[1], n.bccp), ("Formación profesional", p.fp[1], n.bccp)]
    for concepto, pct, base in w:
        imp = r2(base * pct / 100)
        n.add(f"{concepto} ({es(pct)} %)", imp, "deduccion")
        n.ss_trabajador += imp
    if he:
        imp = r2(he * p.horas_extra[1] / 100)
        n.add(f"Horas extraordinarias ({es(p.horas_extra[1])} %)", imp, "deduccion")
        n.ss_trabajador += imp
    if hefm:
        imp = r2(hefm * p.horas_extra_fm[1] / 100)
        n.add(f"Horas extraordinarias por fuerza mayor ({es(p.horas_extra_fm[1])} %)", imp, "deduccion")
        n.ss_trabajador += imp
    exceso = ZERO if solo_liquidacion else max(rem + he + hefm - p.base_max_mes * frac, ZERO)
    sol_w = sol_e = ZERO
    for desde, hasta, pe, pw in p.solidaridad:
        tramo = max(min(exceso, hasta * frac if hasta is not None else exceso) - desde * frac, ZERO)
        sol_w += tramo * pw / 100
        sol_e += tramo * pe / 100
    if exceso:
        n.add("Cotización adicional de solidaridad", r2(sol_w), "deduccion",
              nota=f"Sobre {es(exceso)} € que superan la base máxima")
        n.ss_trabajador += r2(sol_w)

    atep = dec(contract.atep_pct, p.atep_oficina)
    e = [("Contingencias comunes", p.cc[0], n.bccc), ("MEI", p.mei[0], n.bccc),
         ("Accidentes de trabajo y enfermedades profesionales", atep, n.bccp), ("Desempleo", des[0], n.bccp),
         ("FOGASA", p.fogasa, n.bccp), ("Formación profesional", p.fp[0], n.bccp)]
    for concepto, pct, base in e:
        imp = r2(base * pct / 100)
        n.add(f"{concepto} ({es(pct)} %)", imp, "empresa")
        n.ss_empresa += imp
    if he:
        imp = r2(he * p.horas_extra[0] / 100)
        n.add(f"Horas extraordinarias ({es(p.horas_extra[0])} %)", imp, "empresa")
        n.ss_empresa += imp
    if hefm:
        imp = r2(hefm * p.horas_extra_fm[0] / 100)
        n.add(f"Horas extraordinarias por fuerza mayor ({es(p.horas_extra_fm[0])} %)", imp, "empresa")
        n.ss_empresa += imp
    if sol_e:
        n.add("Cotización adicional de solidaridad", r2(sol_e), "empresa")
        n.ss_empresa += r2(sol_e)
    if finiquito and finiquito.get("contrato_corto"):
        n.add("Cotización adicional por contrato de 30 días o menos", p.contrato_corto, "empresa",
              nota="Art. 28 de la orden de cotización")
        n.ss_empresa += p.contrato_corto
    n.ss_trabajador, n.ss_empresa = r2(n.ss_trabajador), r2(n.ss_empresa)

    # ---------------------------------------------------------------- IRPF
    n.base_irpf = r2(sum((ln.importe for ln in devengos if ln.tributa), ZERO))
    forced = dec(getattr(employee, "irpf_manual_pct", None), None)
    if forced is not None:
        n.irpf_pct = r2(forced)
        n.retencion = {"tipo": float(forced), "pasos": [{"paso": "Tipo fijado en la ficha del trabajador", "valor": float(forced)}]}
        if foral:
            n.avisos.append("Territorio foral: el tipo de IRPF sale de las tablas de tu Hacienda Foral (no del algoritmo "
                            "estatal). Revísalo cada enero.")
    elif foral:
        n.irpf_pct = ZERO
        n.avisos.append("Empresa en territorio foral: las retenciones del trabajo usan las tablas de la Hacienda Foral, "
                        "no el algoritmo estatal. Escribe el tipo en la ficha del trabajador (campo «tipo de IRPF "
                        "fijo»). Hasta entonces no se retiene nada.")
    else:
        retrib = annual_gross(contract, year)
        cot = r2(min(retrib, p.base_max_mes * 12) * worker_ss_rate(p, desempleo_temporal) / 100)
        # «Duración inferior al año» es la del contrato entero, no la parte que cae en este año natural
        fin = contract.end_date or contract.extinction_date
        inferior = temporal and fin is not None and (fin - contract.start_date).days + 1 < 365
        prev = previous or {}
        res = irpf.calcular(year, retrib, cot, perceptor_from(employee), contrato_inferior_anio=inferior,
                            percibido=dec(prev.get("percibido")), retenido=dec(prev.get("retenido")))
        n.irpf_pct = res.tipo
        n.retencion = res.as_dict()
    n.irpf_importe = r2(n.base_irpf * n.irpf_pct / 100)
    n.add(f"Retención IRPF ({es(n.irpf_pct)} %)", n.irpf_importe, "deduccion")
    for item in v.get("otras_deducciones") or []:
        imp = r2(dec(item.get("importe")))
        if imp:
            n.add(item.get("concepto") or "Otra deducción", imp, "deduccion", cotiza=False, tributa=False)
    anticipo = r2(dec(v.get("anticipo")))
    if anticipo:
        n.add("Anticipos", anticipo, "deduccion", cotiza=False, tributa=False)

    n.deducciones = r2(sum((ln.importe for ln in n.lineas if ln.tipo == "deduccion"), ZERO))
    n.liquido = r2(n.devengado - n.deducciones)
    n.coste_empresa = r2(n.devengado + n.ss_empresa)
    if not solo_liquidacion and contract.jornada != "parcial" and \
            dec(contract.salario_bruto_anual) + dec(contract.complementos_mes) * 12 < p.smi_anual:
        n.avisos.append(f"El salario anual es inferior al SMI de {year} ({es(p.smi_anual)} €): no es legal a jornada completa.")
    return n
