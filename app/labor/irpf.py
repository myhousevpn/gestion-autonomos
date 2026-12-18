"""Tipo de retención del IRPF sobre rendimientos del trabajo: procedimiento general (art. 80-89 RIRPF).

Reproduce paso a paso el «Algoritmo de cálculo del tipo de retención» publicado por la AEAT
(2026, versión 10/09/2026; 2027, versión 18/11/2026 con la reducción REDUSMI del RDL 38/2026).
Fuentes: ``algoritmo-retenciones-2026``, ``algoritmo-retenciones-2027``, ``reglamento-irpf``, ``ley-irpf``.

Cada paso se devuelve en ``pasos`` para que el usuario vea de dónde sale su tipo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal as D

ZERO = D("0")
C2 = D("0.01")

# Tabla 2: escala de retenciones (base hasta, cuota acumulada, tipo del tramo)
ESCALA = ((D("12450.00"), D("0.00"), D("19")), (D("20200.00"), D("2365.50"), D("24")),
          (D("35200.00"), D("4225.50"), D("30")), (D("60000.00"), D("8725.50"), D("37")),
          (D("300000.00"), D("17901.50"), D("45")), (None, D("125901.50"), D("47")))

# Tabla 1 (art. 81 RIRPF): límites excluyentes de la obligación de retener por situación y nº de descendientes
LIMITES = {1: {1: D("17644"), 2: D("18694")}, 2: {0: D("17197"), 1: D("18130"), 2: D("19262")},
           3: {0: D("15876"), 1: D("16342"), 2: D("16867")}}

SITUACIONES = {
    1: "Soltero/a, viudo/a, divorciado/a o separado/a con hijos a cargo (familia monoparental)",
    2: "Casado/a y no separado/a, con cónyuge con rentas anuales que no superan 1.500 €",
    3: "Otras situaciones (incluye no querer comunicar la situación familiar)",
}


def r2(x: D) -> D:
    return D(x).quantize(C2, rounding=ROUND_HALF_UP)


def trunc2(x: D) -> D:
    return D(x).quantize(C2, rounding=ROUND_DOWN)


def escala(base: D) -> D:
    base = max(D(base), ZERO)
    prev = ZERO
    for hasta, acumulada, tipo in ESCALA:
        if hasta is None or base <= hasta:
            return r2(acumulada + (base - prev) * tipo / 100)
        prev = hasta
    return ZERO  # pragma: no cover


@dataclass
class Perceptor:
    """Datos del modelo 145 (art. 88 RIRPF)."""
    anio_nacimiento: int | None = None
    situacion: int = 3
    descendientes: list = field(default_factory=list)  # [{"anio": 2020, "entero": True, "discapacidad": ""}]
    ascendientes: list = field(default_factory=list)  # [{"anio": 1950, "convivencia": 1, "discapacidad": ""}]
    discapacidad: str = ""  # "" | "33" | "33mov" | "65"
    movilidad_geografica: bool = False
    prestamo_vivienda: bool = False
    pension_compensatoria: D = ZERO
    anualidades_alimentos: D = ZERO
    pensionista: bool = False
    desempleado: bool = False
    ceuta_melilla: bool = False


@dataclass
class ResultadoRetencion:
    tipo: D
    importe_anual: D
    retrib: D
    cotizaciones: D
    base: D
    cuota: D
    minimo: D
    pasos: list
    excluido: bool = False
    regularizado: bool = False

    def as_dict(self) -> dict:
        return {"tipo": float(self.tipo), "importe_anual": float(self.importe_anual), "retribucion_anual": float(self.retrib),
                "cotizaciones": float(self.cotizaciones), "base_retencion": float(self.base),
                "cuota_retencion": float(self.cuota), "minimo_personal_familiar": float(self.minimo),
                "excluido_de_retencion": self.excluido, "regularizado": self.regularizado,
                "pasos": [{"paso": a, "valor": b} for a, b in self.pasos]}


def _num_des(p: Perceptor, year: int) -> int:
    return sum(1 for d in p.descendientes if not d.get("anio") or year - int(d["anio"]) < 25 or d.get("discapacidad"))


def _minimos(p: Perceptor, year: int, pasos: list) -> D:
    m = D("5550.00")
    if p.anio_nacimiento:
        edad = year - int(p.anio_nacimiento)
        if edad > 64:
            m += D("1150.00")
        if edad > 74:
            m += D("1400.00")
    pasos.append(("Mínimo del contribuyente (5.550 €; +1.150 € desde 65 años; +1.400 € desde 75)", m))
    des = [d for d in p.descendientes if not d.get("anio") or year - int(d["anio"]) < 25 or d.get("discapacidad")]
    md = ZERO
    importes = (D("2400.00"), D("2700.00"), D("4000.00"), D("4500.00"))
    for i, d in enumerate(des):
        k = D("1") if d.get("entero", True) else D("0.5")
        md += importes[min(i, 3)] * k
        if d.get("anio") and year - int(d["anio"]) < 3:
            md += D("2800.00") * k
        if d.get("discapacidad") in ("33", "33mov"):
            md += D("3000.00") * k + (D("3000.00") * k if d.get("discapacidad") == "33mov" else ZERO)
        elif d.get("discapacidad") == "65":
            md += (D("9000.00") + D("3000.00")) * k
    if des:
        pasos.append((f"Mínimo por {len(des)} descendiente(s) (2.400/2.700/4.000/4.500 €; +2.800 € menores de 3 años)", md))
    ma = ZERO
    for a in p.ascendientes:
        conv = D(max(int(a.get("convivencia") or 1), 1))
        if a.get("anio"):
            edad = year - int(a["anio"])
            if edad >= 65 or a.get("discapacidad"):
                ma += D("1150.00") / conv
            if edad > 74:
                ma += D("1400.00") / conv
        if a.get("discapacidad") in ("33", "33mov"):
            ma += (D("3000.00") + (D("3000.00") if a.get("discapacidad") == "33mov" else ZERO)) / conv
        elif a.get("discapacidad") == "65":
            ma += (D("9000.00") + D("3000.00")) / conv
    if ma:
        pasos.append(("Mínimo por ascendientes (1.150 € desde 65 años; +1.400 € desde 75)", r2(ma)))
    mdis = ZERO
    if p.discapacidad in ("33", "33mov"):
        mdis = D("3000.00") + (D("3000.00") if p.discapacidad == "33mov" else ZERO)
    elif p.discapacidad == "65":
        mdis = D("12000.00")
    if mdis:
        pasos.append(("Mínimo por discapacidad del trabajador", mdis))
    total = r2(m + md + ma + mdis)
    pasos.append(("Mínimo personal y familiar total", total))
    return total


def calcular(year: int, retrib: D, cotizaciones: D, p: Perceptor, contrato_inferior_anio: bool = False,
             especial_15: bool = False, percibido: D = ZERO, retenido: D = ZERO) -> ResultadoRetencion:
    """Tipo de retención anual. Si hay ``percibido``/``retenido`` del año, aplica la regularización (art. 87.5)."""
    retrib, cotizaciones = r2(retrib), r2(cotizaciones)
    pasos: list = [("Retribuciones íntegras previstas en el año (RETRIB)", retrib),
                   ("Cotizaciones a la Seguridad Social del trabajador (gastos deducibles)", cotizaciones)]
    nd = _num_des(p, year)
    pension = D("600.00") if p.pensionista else ZERO
    desem = D("1200.00") if p.desempleado else ZERO
    sit = p.situacion if p.situacion in (1, 2, 3) else 3
    if sit == 1 and nd == 0:
        sit = 3
    limite = LIMITES[sit].get(min(nd, 2) if sit != 1 else max(min(nd, 2), 1))
    minimo = _minimos(p, year, pasos)

    def result(**kw):
        return ResultadoRetencion(retrib=retrib, cotizaciones=cotizaciones, minimo=minimo, pasos=pasos, **kw)

    # Tipos mínimos del art. 86.2 RIRPF: 2 % y 15 %; 0,8 % y 6 % en Ceuta y Melilla (deducción del art. 68.4 LIRPF)
    min_temporal = D("0.80") if p.ceuta_melilla else D("2.00")
    min_especial = D("6.00") if p.ceuta_melilla else D("15.00")

    if retrib <= limite + pension + desem:
        pasos.append((f"No se retiene: la retribución no supera el límite excluyente de la situación {sit} "
                      f"con {nd} descendiente(s) (art. 81 RIRPF)", limite))
        # Los límites excluyentes no se aplican cuando corresponde un tipo mínimo del art. 86.2 (art. 81.3 RIRPF):
        # contratos de duración inferior al año y relaciones laborales especiales retienen siempre ese mínimo.
        tipo = ZERO
        if especial_15:
            tipo = min_especial
            pasos.append((f"Tipo mínimo del {min_especial.normalize():f} % (relaciones especiales)", tipo))
        elif contrato_inferior_anio:
            tipo = min_temporal
            pasos.append((f"Tipo mínimo del {min_temporal.normalize():f} % (contrato de duración inferior al año, "
                          "arts. 81.3 y 86.2 RIRPF)", tipo))
        return result(tipo=tipo, importe_anual=r2(retrib * tipo / 100), base=ZERO, cuota=ZERO, excluido=not tipo)

    otros = D("2000.00") + (D("2000.00") if p.movilidad_geografica else ZERO)
    if p.discapacidad == "65" or p.discapacidad == "33mov":
        otros += D("7750.00")
    elif p.discapacidad == "33":
        otros += D("3500.00")
    otros = min(otros, max(retrib - cotizaciones, ZERO))
    rnt = max(retrib - cotizaciones, ZERO)
    pasos.append(("Rendimiento neto del trabajo (RETRIB − cotizaciones)", rnt))
    pasos.append(("Otros gastos deducibles (2.000 € generales; +2.000 € por movilidad; discapacidad)", otros))
    if rnt <= D("14852.00"):
        red20 = D("7302.00")
    elif rnt <= D("17673.52"):
        red20 = r2(D("7302.00") - D("1.75") * (rnt - D("14852.00")))
    elif rnt < D("19747.50"):
        red20 = r2(D("2364.34") - D("1.14") * (rnt - D("17673.52")))
    else:
        red20 = ZERO
    pasos.append(("Reducción por obtención de rendimientos del trabajo (art. 20 LIRPF)", red20))
    rntredu = max(rnt - otros - red20, ZERO)
    hijos = D("600.00") if nd > 2 else ZERO
    conyuge = r2(D(p.pension_compensatoria or 0))
    base = max(rntredu - (pension + hijos + desem + conyuge), ZERO)
    pasos.append(("Base para calcular el tipo de retención", base))
    if D(p.anualidades_alimentos or 0) > 0 and D(p.anualidades_alimentos) < base:
        anual = D(p.anualidades_alimentos)
        cuota1 = escala(base - anual) + escala(anual)
        cuota2 = escala(minimo + D("1980.00"))
    else:
        cuota1, cuota2 = escala(base), escala(minimo)
    pasos.append(("Escala aplicada a la base", cuota1))
    pasos.append(("Escala aplicada al mínimo personal y familiar", cuota2))
    cuota = max(cuota1 - cuota2, ZERO)
    if year >= 2027 and retrib < D("23171.89") and not p.pensionista:
        redusmi = D("1033.58") if retrib <= D("18004.00") else r2(D("1033.58") - D("0.20") * (retrib - D("18004.00")))
        redusmi = max(redusmi, ZERO)
        pasos.append(("Reducción por perceptores del SMI (REDUSMI, RDL 38/2026)", redusmi))
        cuota = max(cuota - redusmi, ZERO)
    if retrib <= D("35200.00"):
        lim43 = r2((retrib - (limite + pension + desem)) * D("0.43"))
        if cuota > lim43:
            pasos.append(("Límite del 43 % (art. 85.3 RIRPF)", lim43))
            cuota = max(lim43, ZERO)
    pasos.append(("Cuota de retención", cuota))
    minopago = ZERO
    if p.prestamo_vivienda and retrib < D("33007.20"):
        minopago = trunc2(retrib * D("0.02"))
        pasos.append(("Minoración por préstamo de vivienda anterior a 2013 (2 %)", minopago))
    dif = cuota * (D("0.40") if p.ceuta_melilla else D("1")) - minopago
    dif = max(dif, ZERO)
    tipo = trunc2(dif / retrib * 100) if retrib else ZERO
    regularizado = False
    if percibido > 0 and retrib > percibido:
        tipo_reg = max((dif - retenido) / (retrib - percibido) * 100, ZERO)
        tipo_reg = trunc2(tipo_reg)
        pasos.append((f"Regularización (art. 87.5): ({dif} − {retenido} ya retenidos) / ({retrib} − {percibido} ya pagados)",
                      tipo_reg))
        tipo, regularizado = tipo_reg, True
    if especial_15 and tipo < min_especial:
        tipo = min_especial
        pasos.append((f"Tipo mínimo del {min_especial.normalize():f} % (relaciones especiales)", tipo))
    if contrato_inferior_anio and tipo < min_temporal:
        tipo = min_temporal
        pasos.append((f"Tipo mínimo del {min_temporal.normalize():f} % (contrato de duración inferior al año, "
                      "art. 86.2 RIRPF)", tipo))
    pasos.append(("Tipo de retención", tipo))
    return result(tipo=tipo, importe_anual=r2(retrib * tipo / 100), base=base, cuota=cuota,
                  regularizado=regularizado)
