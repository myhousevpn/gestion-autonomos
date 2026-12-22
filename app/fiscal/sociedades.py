"""Reglas de sociedades (Impuesto sobre Sociedades y obligaciones mercantiles) y
umbrales que cambian con el tiempo.

Fuentes (comprobadas en diciembre de 2026):

* Tipos de gravamen: art. 29 LIS (Ley 27/2014) y disposición transitoria 44.ª, en la
  redacción de la Ley 7/2024 (períodos iniciados desde el 1-1-2025). AEAT, «Cuestiones a
  tener en cuenta en la liquidación del Impuesto en 2025 · Tipos de gravamen».
  - Microempresas (cifra de negocios del período anterior < 1.000.000 €): 2025 21 %/22 %,
    2026 19 %/21 %, desde 2027 17 %/20 % (primeros 50.000 € de base / resto).
  - Entidades de reducida dimensión (art. 101 LIS, < 10.000.000 €): 2025 24 %, 2026 23 %,
    2027 22 %, 2028 21 %, desde 2029 20 %.
  - Entidades de nueva creación: 15 % el primer período con base positiva y el siguiente
    (art. 29.1 LIS), salvo entidades patrimoniales.
  - Entidades patrimoniales (art. 5.2 LIS): no aplican los tipos de micro ni de ERD.
* Pagos fraccionados (art. 40 LIS; Manual de Sociedades 2025, cap. 15; instrucciones del
  modelo 202): 18 % de la cuota del último período vencido (40.2) o 5/7 del tipo,
  redondeado por defecto, sobre la base de los 3, 9 u 11 primeros meses (40.3, obligatoria
  si la cifra de negocios de los 12 meses anteriores supera 6.000.000 €; con ≥ 10.000.000 €,
  19/20 del tipo redondeado por exceso). Si hay dos tipos, cada tramo con su porcentaje.
* Plazos: 200, 25 días naturales siguientes a los 6 meses posteriores al cierre (art. 124
  LIS); 202, días 1 a 20 de abril, octubre y diciembre (art. 40.1 LIS).
* Retención a administradores: 35 %; 19 % si la cifra de negocios del último período
  cerrado fue inferior a 100.000 € (art. 101.2 LIRPF y 80.1.3.º RIRPF).
* Registro Mercantil: formulación de cuentas en 3 meses desde el cierre (art. 253 LSC),
  aprobación en junta en los 6 primeros meses (art. 164 LSC), depósito en el mes siguiente
  (art. 279 LSC) con la declaración de titularidad real; legalización telemática de libros
  en los 4 meses siguientes al cierre (art. 18 Ley 14/2013).
* Tamaño mercantil (vigente en 2026: la subida de umbrales de la Directiva Delegada (UE)
  2023/2775 decayó con la disolución de las Cortes): balance abreviado si no se superan 2 de
  4 M€ de activo, 8 M€ de cifra de negocios y 50 trabajadores (art. 257 LSC); cuenta de
  pérdidas y ganancias abreviada, 11,4 M€ / 22,8 M€ / 250 (art. 258); criterios de
  microempresas del PGC de pymes, 1 M€ / 2 M€ / 10 (art. 4 RD 1515/2007); auditoría
  obligatoria si se superan 2 de 2,85 M€ / 5,7 M€ / 50 (art. 263 LSC). Todos durante dos
  ejercicios consecutivos.
* IRPF de autónomos, Real Decreto-ley 43/2026 (BOE 25-11-2026, en vigor desde el 26-11-2026
  y pendiente de convalidación): gastos de difícil justificación del 10 % con un máximo de
  3.000 € en 2026, también en el pago fraccionado del 4.º trimestre de 2026 (DA 67.ª LIRPF);
  desde 2027, pago fraccionado del 19 % si la cifra de negocios del año anterior fue
  inferior a 250.000 € (art. 101.11 LIRPF) y sin pago fraccionado si fue inferior a
  85.000 € y la última Renta salió a devolver al menos lo pagado a cuenta (art. 109.2 RIRPF).
"""
from __future__ import annotations

import math
from decimal import Decimal

D = Decimal

MICRO_LIMIT = D("1000000")          # tipos de microempresa (art. 29.1 LIS)
ERD_LIMIT = D("10000000")           # entidad de reducida dimensión (art. 101 LIS)
PF_BASE_MANDATORY = D("6000000")    # 202 obligatorio por la modalidad de base (art. 40.3 LIS)
PF_BIG = D("10000000")              # 19/20 del tipo y pago mínimo (DA 14.ª LIS)
GRAN_EMPRESA = D("6010121.04")      # IVA y retenciones mensuales + SII (volumen de operaciones)
ADMIN_LOW_INCN = D("100000")        # retención de administradores del 19 %
IAE_EXEMPT = D("1000000")           # exención del IAE (art. 82.1.c TRLRHL)
MICRO_TRAMO = D("50000")
OPS_VINCULADAS = D("250000")        # modelo 232: misma persona o entidad vinculada
OPS_ESPECIFICAS = D("100000")       # modelo 232: operaciones específicas

FORMAS_JURIDICAS = {
    "sl": "Sociedad limitada (SL / SLU)",
    "sa": "Sociedad anónima (SA / SAU)",
    "cooperativa": "Cooperativa",
    "sociedad_civil": "Sociedad civil con objeto mercantil",
    "otra": "Otra entidad (asociación con actividad, fundación…)",
}
# Entidades en régimen de atribución de rentas (arts. 8.3 y 87 LIRPF; art. 6 LIS): no pagan Impuesto sobre Sociedades
FORMAS_ATRIBUCION = {
    "comunidad_bienes": "Comunidad de bienes (CB)",
    "sociedad_civil_simple": "Sociedad civil sin objeto mercantil (profesionales, agraria…)",
    "herencia_yacente": "Herencia yacente",
    "otra_atribucion": "Otra entidad sin personalidad jurídica (comunidad de propietarios…)",
}
FORMAS = {**FORMAS_JURIDICAS, **FORMAS_ATRIBUCION}
MODALIDADES_202 = {"cuota": "Sobre la cuota del último ejercicio (art. 40.2 LIS, 18 %)",
                   "base": "Sobre la base imponible del año en curso (art. 40.3 LIS)"}

# Tipos de microempresa: (hasta 50.000 €, resto)
_MICRO_RATES = {2025: (D("21"), D("22")), 2026: (D("19"), D("21"))}
_MICRO_FINAL = (D("17"), D("20"))
_ERD_RATES = {2025: D("24"), 2026: D("23"), 2027: D("22"), 2028: D("21")}
_ERD_FINAL = D("20")
GENERAL_RATE = D("25")
NEW_ENTITY_RATE = D("15")


def size_label(incn) -> str:
    """Categoría fiscal según la cifra de negocios del período anterior."""
    if incn is None:
        return "desconocido"
    incn = D(incn)
    if incn < MICRO_LIMIT:
        return "micro"
    if incn < ERD_LIMIT:
        return "erd"
    return "general"


def is_new_entity_period(p, year: int) -> bool:
    """Primer período con base imponible positiva y el siguiente (art. 29.1 LIS)."""
    first = getattr(p, "primer_ejercicio_positivo", None)
    return bool(first) and first <= year <= first + 1 and not getattr(p, "entidad_patrimonial", False)


def is_rates(p, year: int) -> tuple[list[tuple[Decimal | None, Decimal]], str]:
    """Tramos [(límite superior o None, tipo %)] y descripción, según tamaño y ejercicio."""
    incn = getattr(p, "cifra_negocios_anterior", None)
    patrimonial = bool(getattr(p, "entidad_patrimonial", False))
    if is_new_entity_period(p, year):
        return [(None, NEW_ENTITY_RATE)], "Entidad de nueva creación: 15 % (primer ejercicio con base positiva y el siguiente)"
    if patrimonial:
        return [(None, GENERAL_RATE)], "Entidad patrimonial: tipo general del 25 % (sin tipos reducidos)"
    size = size_label(incn)
    if size == "micro":
        if year >= 2025:
            low, high = _MICRO_RATES.get(year, _MICRO_FINAL if year > 2026 else _MICRO_RATES[2025])
            return [(MICRO_TRAMO, low), (None, high)], \
                f"Microempresa (cifra de negocios < 1 M€): {low:g} % hasta 50.000 € y {high:g} % el resto"
        if year >= 2023:
            return [(None, D("23"))], "Cifra de negocios < 1 M€: 23 %"
    if size in {"micro", "erd"} and year >= 2025:
        rate = _ERD_RATES.get(year, _ERD_FINAL)
        return [(None, rate)], f"Entidad de reducida dimensión (cifra de negocios < 10 M€): {rate:g} %"
    if size == "desconocido":
        return [(None, GENERAL_RATE)], ("Tipo general del 25 %: indica la cifra de negocios del año anterior en Mi perfil "
                                       "para aplicar los tipos de microempresa o de reducida dimensión")
    return [(None, GENERAL_RATE)], "Tipo general del 25 %"


def apply_rates(base: Decimal, tramos) -> tuple[Decimal, list[tuple[Decimal, Decimal, Decimal]]]:
    """Cuota por tramos. Devuelve (cuota, [(base del tramo, tipo, cuota del tramo)])."""
    remaining = max(D(base), D(0))
    lower = D(0)
    detail, total = [], D(0)
    for limit, rate in tramos:
        span = remaining if limit is None else min(remaining, limit - lower)
        if span > 0:
            q = span * rate / 100
            detail.append((span, rate, q))
            total += q
            remaining -= span
        if limit is not None:
            lower = limit
    return total, detail


def pf_percentage(rate: Decimal, incn) -> Decimal:
    """Porcentaje del 202 por la modalidad de base (art. 40.3 LIS)."""
    if incn is not None and D(incn) >= PF_BIG:
        return D(math.ceil(rate * 19 / 20))
    return D(math.floor(rate * 5 / 7))


def admin_withholding(incn) -> Decimal:
    if incn is not None and D(incn) < ADMIN_LOW_INCN:
        return D("19")
    return D("35")


def mercantile_size(activo, incn, plantilla) -> dict:
    """Qué cuentas puede formular y si debe auditarse (último cierre; la ley pide dos consecutivos)."""
    def under(limits):
        values = [activo, incn, plantilla]
        if any(v is None for v in values):
            return None
        return sum(1 for v, lim in zip(values, limits) if D(v) <= lim) >= 2

    return {
        "micro_pgc": under((D("1000000"), D("2000000"), D("10"))),
        "balance_abreviado": under((D("4000000"), D("8000000"), D("50"))),
        "pyg_abreviada": under((D("11400000"), D("22800000"), D("250"))),
        "auditoria": None if under((D("2850000"), D("5700000"), D("50"))) is None
        else not under((D("2850000"), D("5700000"), D("50"))),
    }


# ---------------------------------------------------------------------------
# IRPF de autónomos (RDL 43/2026)
# ---------------------------------------------------------------------------
RDL_43_2026_NOTE = ("Real Decreto-ley 43/2026 (BOE de 25-11-2026), en vigor y pendiente de convalidación por el "
                    "Congreso: si se derogara, vuelven las reglas anteriores.")


def dificil_justificacion(year: int, quarter: int | None = None, default_pct=5, default_max=2000,
                          ceuta: bool = False) -> tuple[Decimal, Decimal]:
    """(porcentaje, máximo anual) de provisiones y gastos de difícil justificación (estimación directa simplificada).

    2026: 10 % y 3.000 € (DA 67.ª LIRPF, RDL 43/2026), también en el pago fraccionado del 4.º trimestre. Los
    trimestres 1.º a 3.º de 2026 ya vencidos se calcularon con las reglas anteriores (5 %, 2.000 €).
    Actividades desarrolladas en Ceuta, 2026: 15 % (el 10 % de la DA 64.ª LIRPF más los 5 puntos de la DA 67.ª),
    con el mismo máximo de 3.000 €.
    """
    if year == 2026 and (quarter is None or quarter == 4):
        return (D("15") if ceuta else D("10")), D("3000")
    return D(default_pct), D(default_max)


def pf_reference_year(year: int) -> int:
    """Ejercicio de referencia para el 19 % y la exención del 130: el último cuyo plazo de declaración de la Renta
    terminó antes del 1 de abril del año del pago fraccionado (para 2027, el ejercicio 2025)."""
    return year - 2


def irpf_pf_rate(year: int, incn_prev, started=None) -> Decimal:
    """Porcentaje del modelo 130: 20 %; desde 2027, 19 % si la cifra de negocios del ejercicio de referencia fue
    inferior a 250.000 € o si en ese ejercicio todavía no se ejercía la actividad (art. 101.11.a LIRPF)."""
    if year >= 2027:
        if started is not None and started.year > pf_reference_year(year):
            return D("19")  # actividad iniciada después del ejercicio de referencia
        if incn_prev is not None:
            incn = D(incn_prev)
            if started is not None and started.year == pf_reference_year(year):
                # actividad iniciada durante el ejercicio de referencia: la cifra de negocios se eleva al año
                from datetime import date as _date

                days = (_date(started.year, 12, 31) - started).days + 1
                incn = incn * D(366 if started.year % 4 == 0 else 365) / D(days)
            if incn < D("250000"):
                return D("19")
    return D("20")


def irpf_pf_exempt(year: int, incn_prev, renta_devolvio: bool) -> bool:
    """Desde 2027: sin 130 si la cifra de negocios anterior < 85.000 € y la última Renta salió a devolver ≥ pagos."""
    return year >= 2027 and incn_prev is not None and D(incn_prev) < D("85000") and bool(renta_devolvio)
