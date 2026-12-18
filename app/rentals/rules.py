"""Normativa de los rendimientos del capital inmobiliario (alquileres) en el IRPF.

Fuentes: arts. 22-24 y 85 Ley 35/2006 (LIRPF), arts. 13-16 Reglamento (RD 439/2007),
Manual práctico de Renta 2025 de la AEAT (cap. 4) y Real Decreto-ley 29/2026
(nueva reducción del art. 23.2 para contratos celebrados desde el 1-12-2026,
disposición transitoria para los anteriores).

Todo lo que se muestra al usuario sobre qué gasto es deducible sale de aquí,
para que la pantalla, el manual y la herramienta MCP digan exactamente lo mismo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from ..utils import fmt_num

# Fechas de corte de la reducción por arrendamiento de vivienda
LEY_12_2023 = date(2023, 5, 26)     # entrada en vigor de la Ley 12/2023 (90/70/60/50 %)
RDL_29_2026 = date(2026, 12, 1)     # contratos celebrados desde esta fecha: nuevo art. 23.2

USES = {"vivienda": "Vivienda", "local": "Local / oficina", "garaje": "Garaje / trastero", "otro": "Otro"}
LEASE_KINDS = {
    "vivienda": "Vivienda habitual del inquilino (LAU art. 2)",
    "temporada": "Temporada (estudiantes, trabajo, < 1 año sin ser vivienda habitual)",
    "turistico": "Turístico / vacacional sin servicios de hostelería",
    "local": "Local, oficina o nave",
    "otro": "Otro uso (garaje, trastero…)",
}
INCOME_CONCEPTS = {
    "renta": "Renta del alquiler",
    "repercutidos": "Gastos repercutidos al inquilino (IBI, comunidad, suministros…)",
    "otros": "Otros cobros (cesión de muebles, indemnizaciones del inquilino…)",
}
ALLOCATIONS = {
    "anual": "Gasto anual: se deduce la parte de los días alquilados del año",
    "fecha": "Recibo de un periodo concreto: deducible si su fecha cae en un periodo alquilado",
    "integro": "Gasto hecho para el alquiler: deducible entero",
}
PRICE_LIMIT = {
    "sin_limite": "No hay límite aplicable o no lo sé",
    "debajo": "Por debajo del límite del índice de referencia",
    "igual_superior": "Igual o superior al límite",
}


@dataclass(frozen=True)
class ExpenseCategory:
    key: str
    label: str
    group: str            # limitado | general | amortizable | no_deducible
    what: str             # qué incluye
    examples: tuple[str, ...]
    allocation: str = "anual"  # reparto por defecto
    renta_field: str = ""      # apartado del formulario «datos de alquiler» de Renta WEB
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def deductible(self) -> bool:
        return self.group in {"limitado", "general"}


CATEGORIES: dict[str, ExpenseCategory] = {c.key: c for c in (
    ExpenseCategory(
        "intereses", "Intereses y gastos de financiación", "limitado",
        "Intereses del préstamo o hipoteca destinado a comprar, rehabilitar o mejorar el inmueble, y los demás "
        "gastos de esa financiación.",
        ("Intereses de la hipoteca del piso alquilado", "Comisiones y gastos de la financiación",
         "Seguro de vida exigido por el banco como condición del préstamo"),
        "anual", "Intereses de capitales ajenos",
        ("No se deduce la parte de la cuota que amortiza capital.",
         "Solo la parte proporcional a los días alquilados; los intereses anteriores al contrato no son deducibles.",
         "Junto con reparación y conservación, no puede superar los ingresos íntegros del inmueble: el exceso "
         "se deduce en los 4 años siguientes.")),
    ExpenseCategory(
        "reparacion", "Reparación y conservación", "limitado",
        "Gastos para mantener el uso normal del inmueble y sustituir elementos ya existentes.",
        ("Pintura, revocos, arreglos de fontanería o electricidad", "Sustitución de la caldera, la calefacción, "
         "el ascensor, puertas de seguridad o electrodomésticos existentes",
         "Reparaciones de la comunidad imputables al propietario"),
        "integro", "Gastos de reparación y conservación",
        ("Ampliaciones y mejoras NO son reparación: se amortizan (categoría «Mejora»).",
         "Comparte límite con los intereses: no pueden superar los ingresos íntegros del inmueble; el exceso, "
         "en los 4 años siguientes.")),
    ExpenseCategory(
        "tributos", "Tributos, recargos y tasas", "general",
        "Tributos y tasas que recaen sobre el inmueble o sobre el alquiler, siempre que no sean sanciones.",
        ("IBI", "Tasa de basuras, de alumbrado, de vado", "Recargos no sancionadores"),
        "anual", "Tributos, recargos y tasas",
        ("No son deducibles las multas ni sanciones, ni el propio IRPF.",)),
    ExpenseCategory(
        "comunidad", "Cuotas de comunidad", "general",
        "Cuotas ordinarias de la comunidad de propietarios a cargo del arrendador.",
        ("Cuota mensual o trimestral de comunidad",),
        "anual", "Gastos de comunidad",
        ("Las derramas para mejoras se amortizan; las de reparación van a «Reparación y conservación».",)),
    ExpenseCategory(
        "servicios", "Servicios personales de terceros", "general",
        "Servicios prestados por terceros relacionados con el inmueble.",
        ("Administración y gestión del alquiler (agencia o administrador de fincas)", "Vigilancia y portería",
         "Cuidado de jardines y limpieza"),
        "fecha", "Servicios personales (administración, vigilancia, portería…)",
        ("Renta WEB pide el NIF de quien presta el servicio: guárdalo en el gasto.",)),
    ExpenseCategory(
        "formalizacion", "Formalización del contrato y defensa jurídica", "general",
        "Gastos de firmar el contrato y de defender jurídicamente el arrendamiento.",
        ("Honorarios de la agencia por formalizar el contrato", "Abogado y procurador por impagos o desahucio",
         "Registro del contrato o del depósito de fianza cuando lo paga el arrendador"),
        "integro", "Gastos de formalización del arrendamiento y defensa jurídica"),
    ExpenseCategory(
        "seguros", "Primas de seguros", "general",
        "Seguros sobre el inmueble o el alquiler.",
        ("Seguro de hogar / continente (incendio, robo, rotura de cristales)", "Responsabilidad civil",
         "Seguro de impago del alquiler"),
        "anual", "Primas de contratos de seguro"),
    ExpenseCategory(
        "suministros", "Suministros", "general",
        "Suministros que paga el arrendador.",
        ("Agua, luz, gas, internet a nombre del propietario",),
        "fecha", "Suministros",
        ("Si los repercutes al inquilino, el importe cobrado es ingreso y el pagado, gasto.",)),
    ExpenseCategory(
        "dudoso", "Saldos de dudoso cobro", "general",
        "Rentas impagadas que antes declaraste como ingreso.",
        ("Rentas impagadas con el inquilino en concurso de acreedores",
         "Rentas impagadas cuando han pasado más de 6 meses desde la primera gestión de cobro sin renovar el crédito"),
        "integro", "Saldos de dudoso cobro",
        ("Si después las cobras, son ingreso del año del cobro.",)),
    ExpenseCategory(
        "otros", "Otros gastos necesarios", "general",
        "Cualquier otro gasto necesario para obtener los rendimientos y justificado.",
        ("Publicidad del anuncio del alquiler", "Certificado de eficiencia energética para poder alquilar",
         "Cerrajería o limpieza al cambiar de inquilino"),
        "integro", "Otros gastos"),
    ExpenseCategory(
        "mejora", "Mejora o ampliación (se amortiza)", "amortizable",
        "Obras que aumentan la capacidad, el rendimiento o la vida útil del inmueble.",
        ("Ampliar la superficie", "Instalar un ascensor o calefacción donde no había", "Reforma integral"),
        "integro", "Amortización (se suma al valor de adquisición)",
        ("No se deducen el año del pago: se amortizan al 3 % anual desde la fecha de la obra.",)),
    ExpenseCategory(
        "mobiliario", "Muebles y enseres (se amortizan)", "amortizable",
        "Bienes muebles que se ceden con el inmueble.",
        ("Muebles, electrodomésticos nuevos, menaje",),
        "integro", "Amortización de bienes muebles",
        ("Se amortizan al 10 % anual (máximo de la tabla de coeficientes), por los días alquilados.",)),
    ExpenseCategory(
        "no_deducible", "No deducible (solo registro)", "no_deducible",
        "Pagos relacionados con el inmueble que la ley no permite deducir.",
        ("Amortización del capital del préstamo", "Multas y sanciones", "Gastos de los días en que el inmueble "
         "estuvo vacío o lo usaste tú", "Pagos por daños que reducen tu patrimonio", "El propio IRPF"),
        "integro", ""),
)}

LIMITED = ("intereses", "reparacion")
GENERAL = tuple(k for k, c in CATEGORIES.items() if c.group == "general")

GENERAL_RULES = (
    "Solo son deducibles los gastos del periodo en que el inmueble está alquilado. Los de los días vacíos no se "
    "deducen aunque esté anunciado (Tribunal Supremo, sentencia 270/2021).",
    "Intereses + reparación y conservación no pueden superar, por cada inmueble, los ingresos íntegros del año. "
    "El exceso se deduce en los 4 años siguientes, después de los gastos del propio año.",
    "Amortización del inmueble: 3 % sobre el mayor de (coste de adquisición) o (valor catastral), sin incluir el "
    "suelo, en proporción a los días alquilados. La suma de amortizaciones no puede superar el valor amortizable.",
    "Muebles y enseres cedidos con el inmueble: hasta el 10 % anual de su coste.",
    "Todo gasto debe estar justificado (factura o recibo) y pagado por ti como propietario.",
    "Si eres copropietario, cada titular declara su porcentaje de ingresos y gastos.",
)


def category_choices() -> list[tuple[str, str]]:
    return [(k, c.label) for k, c in CATEGORIES.items()]


def guide_dict() -> dict:
    """Guía de gastos para la herramienta MCP y la plantilla."""
    def item(c: ExpenseCategory) -> dict:
        return {"categoria": c.key, "nombre": c.label, "que_incluye": c.what, "ejemplos": list(c.examples),
                "notas": list(c.notes), "reparto_por_defecto": c.allocation}
    return {
        "reglas_generales": list(GENERAL_RULES),
        "deducibles_con_limite": [item(CATEGORIES[k]) for k in LIMITED],
        "deducibles": [item(CATEGORIES[k]) for k in GENERAL],
        "amortizables": [item(c) for c in CATEGORIES.values() if c.group == "amortizable"],
        "no_deducibles": [item(c) for c in CATEGORIES.values() if c.group == "no_deducible"],
        "iva_estancias_cortas": SHORT_LET_NOTE,
        "fuente": "Arts. 23 LIRPF y 13-14 RIRPF; Manual práctico de Renta 2025 (AEAT), cap. 4.",
    }


# ---------------------------------------------------------------------------
# Reducción por arrendamiento de vivienda (art. 23.2 LIRPF)
# ---------------------------------------------------------------------------
@dataclass
class Reduction:
    pct: Decimal
    reason: str
    warnings: list[str] = field(default_factory=list)


def _d(v) -> Decimal:
    return Decimal(str(v or 0))


def rent_change(lease) -> Decimal | None:
    """Variación de la renta inicial frente a la última renta del contrato anterior (en %)."""
    prev = _d(lease.previous_rent)
    if prev <= 0:
        return None
    return ((_d(lease.monthly_rent) - prev) / prev * 100).quantize(Decimal("0.01"))


def _zone_age(lease, otherwise: int) -> tuple[int, str]:
    if lease.tense_zone and lease.young_tenant:
        return 95, "zona tensionada e inquilino de 18 a 35 años"
    if lease.tense_zone:
        return 90, "zona tensionada"
    if lease.young_tenant:
        return 85, "inquilino de 18 a 35 años"
    return otherwise, ""


def contract_reduction(lease, prop) -> Reduction:
    """Reducción aplicable por la fecha y las circunstancias del contrato (sin la prórroga tácita)."""
    if lease.reduction_override is not None:
        return Reduction(_d(lease.reduction_override), "Porcentaje fijado manualmente en el contrato.",
                         ["Has fijado el porcentaje a mano: asegúrate de que cumples los requisitos."])
    if lease.kind != "vivienda" or prop.use != "vivienda":
        return Reduction(Decimal(0), "Sin reducción: solo se aplica al alquiler de vivienda habitual del inquilino "
                                     "(no a locales, temporada ni alquiler turístico).")
    d = lease.contract_date
    if d < LEY_12_2023:
        return Reduction(Decimal(60), "Contrato anterior al 26-05-2023: reducción del 60 %.")
    warnings: list[str] = []
    change = rent_change(lease)
    if d < RDL_29_2026:
        if change is not None and change < -5 and lease.tense_zone:
            return Reduction(Decimal(90), f"Nuevo contrato en zona tensionada con la renta rebajada un {fmt_num(-change)} % "
                                          "(más del 5 %) frente al contrato anterior: 90 %.")
        if lease.first_rental and lease.tense_zone and lease.young_tenant:
            return Reduction(Decimal(70), "Primer alquiler en zona tensionada con inquilino de 18 a 35 años: 70 %.")
        if lease.social_rental:
            return Reduction(Decimal(70), "Alquiler a Administración o entidad sin ánimo de lucro (alquiler social) "
                                          "o vivienda en programa público: 70 %.")
        if lease.rehabilitated:
            return Reduction(Decimal(60), "Obras de rehabilitación terminadas en los 2 años anteriores: 60 %.")
        return Reduction(Decimal(50), "Contrato del 26-05-2023 al 30-11-2026 sin requisitos especiales: 50 %.")

    # Contratos celebrados desde el 1-12-2026 (RDL 29/2026): se aplica la mayor reducción posible.
    options: list[tuple[int, str]] = []
    if lease.social_rental:
        options.append((70, "alquiler social a Administración o entidad sin ánimo de lucro, o programa público"))
    if lease.rehabilitated:
        options.append((60, "rehabilitación en los 2 años anteriores al contrato"))
    if lease.large_holder:
        warnings.append("Como gran tenedor no aplican las reducciones por rebaja de renta, primer alquiler ni "
                        "prórroga tácita.")
    elif change is not None:
        if change < -5:
            if lease.renewal_same_tenant or lease.price_limit == "debajo":
                options.append((100, f"renta rebajada un {fmt_num(-change)} % y " + (
                    "renovación con el mismo inquilino tras el plazo mínimo o la prórroga"
                    if lease.renewal_same_tenant else "renta por debajo del límite del índice de referencia")))
            else:
                pct, why = _zone_age(lease, 70)
                options.append((pct, f"renta rebajada un {fmt_num(-change)} %" + (f", {why}" if why else "")))
        elif change <= 0:
            options.append((50, "renta inicial no superior a la del contrato anterior"))
        else:
            scale = ((5, 40), (10, 30), (15, 25), (20, 20))
            pct = next((p for lim, p in scale if change <= lim), 15)
            options.append((pct, f"renta incrementada un {fmt_num(change)} % frente al contrato anterior"))
    elif lease.first_rental:
        if lease.price_limit == "debajo":
            options.append((100, "primer alquiler con renta por debajo del límite del índice de referencia"))
        elif lease.price_limit == "igual_superior":
            # Art. 23.2.b) LIRPF (RDL 29/2026): el 95, el 90 y el 85 % se aplican «cuando no dándose el requisito»
            # de estar por debajo del límite, la vivienda está en zona tensionada o el inquilino tiene de 18 a 35
            # años; el 50 % (5.º) es el supuesto residual y, si concurren varios, se aplica el mayor.
            pct, why = _zone_age(lease, 50)
            options.append((pct, "primer alquiler con renta igual o superior al límite del índice de referencia"
                            + (f", {why}" if why else "")))
        else:
            pct, why = _zone_age(lease, 50)
            options.append((pct, "primer alquiler" + (f", {why}" if why else "")))
    else:
        warnings.append("Indica la última renta del contrato anterior (si ya alquilabas esta vivienda) o marca "
                        "«primer alquiler»: sin esos datos no se puede determinar la reducción.")
    if not options:
        return Reduction(Decimal(0), "Contrato desde el 1-12-2026 sin ningún supuesto de reducción acreditado.",
                         warnings)
    pct, why = max(options, key=lambda o: o[0])
    return Reduction(Decimal(pct), f"Contrato desde el 1-12-2026 (RDL 29/2026): {pct} % por {why}.", warnings)


def extension_reduction(lease) -> Reduction | None:
    """80 % durante la prórroga tácita (art. 10.1 LAU) que empieza después del 1-12-2026."""
    start = lease.tacit_extension_from
    if not start or lease.kind != "vivienda":
        return None
    if start < RDL_29_2026:
        return None
    if lease.large_holder:
        return Reduction(Decimal(0), "Prórroga tácita: no aplica el 80 % a grandes tenedores.")
    if lease.price_limit == "igual_superior":
        return Reduction(Decimal(0), "Prórroga tácita: no aplica el 80 % si la renta supera el límite de referencia.")
    return Reduction(Decimal(80), "Prórroga tácita (art. 10.1 LAU) desde el "
                                  f"{start.strftime('%d/%m/%Y')}: 80 % durante la prórroga.",
                     ["Verifica que la renta de la prórroga respeta el límite del índice de referencia."])


# IVA de los alquileres de corta estancia: los arrendamientos de apartamentos o viviendas amueblados cuya duración a
# favor de un mismo arrendatario no supere las 30 noches no están exentos (art. 20.Uno.23.º.e' LIVA) y tributan
# al 10 % (art. 91.Uno.2.2.º LIVA), salvo en la vivienda en la que el arrendador tiene su residencia habitual.
# Redacción dada por el Real Decreto-ley 29/2026, aplicable desde el 1 de diciembre de 2026.
SHORT_LET_VAT_FROM = date(2026, 12, 1)
SHORT_LET_MAX_NIGHTS = 30
SHORT_LET_VAT_RATE = Decimal("10")
SHORT_LET_NOTE = ("Desde el 1 de diciembre de 2026, el alquiler de una vivienda amueblada por 30 noches o menos al mismo "
                  "inquilino no está exento de IVA: lleva el 10 % (arts. 20.Uno.23.º.e' y 91.Uno.2.2.º LIVA, Real "
                  "Decreto-ley 29/2026), salvo que sea la vivienda en la que tú tienes tu residencia habitual. "
                  "Supone darse de alta en el censo (modelo 036), facturar con IVA y presentar el 303 y el 390.")


def short_let_nights(lease) -> int | None:
    """Noches de un contrato con fecha de fin (None si es indefinido o no tiene fechas)."""
    if not getattr(lease, "start_date", None) or not getattr(lease, "end_date", None):
        return None
    return (lease.end_date - lease.start_date).days


def short_let_vat_warning(lease, prop) -> str | None:
    """Aviso de IVA para un alquiler de vivienda de corta estancia registrado sin IVA (None si no procede)."""
    if getattr(prop, "use", "vivienda") != "vivienda" or lease.kind not in {"vivienda", "temporada", "turistico"}:
        return None
    nights = short_let_nights(lease)
    if nights is None or nights > SHORT_LET_MAX_NIGHTS or lease.start_date < SHORT_LET_VAT_FROM:
        return None
    if Decimal(lease.vat_rate or 0) > 0:
        return None
    return (f"El contrato con {lease.tenant_name} dura {nights} noche(s) y está registrado sin IVA. " + SHORT_LET_NOTE
            + " Si es tu caso, indica el 10 % de IVA en el contrato.")


REDUCTION_REQUIREMENTS = (
    "Solo reduce el rendimiento neto POSITIVO del alquiler de vivienda habitual del inquilino.",
    "Solo si el rendimiento se declara en una autoliquidación presentada antes de cualquier requerimiento o "
    "comprobación de Hacienda.",
    "Si el inquilino es una empresa, solo cuando la vivienda es para personas físicas concretas citadas en el "
    "contrato.",
    "Los requisitos deben cumplirse al firmar el contrato y mantenerse; no aplica si incumples el art. 17.6 LAU.",
    "La zona de mercado residencial tensionado, la edad del inquilino y el límite del índice de precios deben poder "
    "acreditarse (guarda la declaración de zona y el DNI del inquilino).",
)
