"""Clasificación fiscal de los gastos de un autónomo (IRPF, estimación directa).

Este módulo es la «fuente de verdad» que usan la pantalla, la sugerencia automática y
las herramientas MCP: así Claude, Grok o el propio usuario aplican los mismos criterios.

Fuentes: arts. 28-30 Ley 35/2006 (LIRPF) y art. 9 y 30 de su Reglamento (RD 439/2007);
art. 15 Ley 27/2014 (gastos no deducibles); arts. 95-96 Ley 37/1992 (IVA); art. 23 LIRPF
(inmuebles alquilados); Ley 49/2002 (donativos); Manual práctico de Renta de la AEAT.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

FISCAL_STATUSES = {
    "pendiente": ("Sin clasificar", "secondary", "question-circle"),
    "actividad": ("Deducible · actividad", "success", "briefcase"),
    "alquiler": ("Deducible · alquiler", "info", "buildings"),
    "renta": ("Deducción en la Renta", "primary", "file-earmark-check"),
    "no_deducible": ("No deducible", "danger", "x-circle"),
}

PAYMENT_METHODS = {
    "tarjeta": "Tarjeta", "transferencia": "Transferencia", "domiciliacion": "Domiciliación",
    "bizum": "Bizum", "efectivo": "Efectivo", "otro": "Otro",
}


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    icon: str
    default_status: str            # sugerencia por defecto
    default_pct: int = 0
    business_category: str = ""    # categoría de gasto de la actividad (factura recibida) si aplica
    hint: str = ""


CATEGORIES: dict[str, Category] = {c.key: c for c in (
    Category("vivienda", "Vivienda (alquiler, hipoteca)", "house", "no_deducible",
             hint="Gasto personal. Solo si trabajas en casa se deduce una parte de los suministros, no la cuota."),
    Category("suministros_hogar", "Luz, agua, gas e internet de casa", "lightning", "pendiente", 0, "suministros",
             "Si trabajas en casa: 30 % de la parte proporcional a los metros afectos a la actividad."),
    Category("alimentacion", "Supermercado y alimentación", "basket", "no_deducible"),
    Category("restauracion", "Restaurantes y cafeterías", "cup-hot", "pendiente", 0, "dietas",
             "Solo dietas de trabajo fuera de tu municipio, pagadas con tarjeta y con límites diarios."),
    Category("transporte", "Transporte (bus, tren, taxi, avión)", "train-front", "pendiente", 0, "dietas",
             "Deducible si es un desplazamiento de trabajo justificado."),
    Category("vehiculo", "Coche y moto (combustible, taller, seguro)", "car-front", "pendiente", 0, "vehiculo",
             "En IRPF solo si el vehículo está afecto en exclusiva a la actividad (salvo transportistas, comerciales…)."),
    Category("salud", "Salud y farmacia", "heart-pulse", "no_deducible",
             hint="El seguro médico privado del autónomo sí es deducible (hasta 500 € por persona)."),
    Category("seguros", "Seguros", "shield-check", "pendiente", 0, "seguros",
             "Deducibles los de la actividad y el de salud del autónomo, cónyuge e hijos menores de 25 (500 €/persona)."),
    Category("educacion", "Educación y formación", "mortarboard", "pendiente", 0, "formacion",
             "Deducible la formación relacionada con tu actividad; la de los hijos no."),
    Category("ocio", "Ocio y cultura", "controller", "no_deducible"),
    Category("viajes", "Viajes y vacaciones", "airplane", "no_deducible",
             hint="Los viajes de trabajo justificados se clasifican como transporte o dietas."),
    Category("ropa", "Ropa y calzado", "bag", "no_deducible",
             hint="Solo la ropa de trabajo específica (uniformes, EPI) es deducible."),
    Category("tecnologia", "Tecnología y equipos", "laptop", "pendiente", 0, "inversion",
             "Si lo usas para trabajar es deducible (más de 300 € se amortiza)."),
    Category("suscripciones", "Suscripciones y software", "cloud", "pendiente", 0, "software",
             "Deducibles las herramientas de trabajo; las de ocio no."),
    Category("telefono", "Teléfono móvil", "phone", "pendiente", 0, "suministros",
             "Deducible la parte de uso profesional."),
    Category("hijos", "Hijos y cuidado", "people", "no_deducible",
             hint="Puede dar derecho a deducciones en la Renta (maternidad, guardería, familia numerosa)."),
    Category("mascotas", "Mascotas", "heart", "no_deducible"),
    Category("donativos", "Donativos y cuotas a ONG", "gift", "renta", 100,
             hint="Deducción en la Renta: 80 % de los primeros 250 € y 40 % (45 % si es recurrente) del resto."),
    Category("pension", "Plan de pensiones", "piggy-bank", "renta", 100,
             hint="Reduce la base imponible de la Renta (límites anuales)."),
    Category("impuestos", "Impuestos y tasas personales", "bank", "no_deducible",
             hint="IBI de tu vivienda, IRPF, multas: no deducibles. El IBI de un piso alquilado va a «Inmuebles»."),
    Category("banco", "Comisiones bancarias", "credit-card", "pendiente", 0, "bancarios",
             "Deducibles las de la cuenta que usas para la actividad."),
    Category("cuota_autonomos", "Cuota de autónomos (Seguridad Social)", "shield-plus", "actividad", 100,
             "seguridad_social", "Deducible al 100 % en la actividad."),
    Category("trabajo", "Gasto de la actividad", "briefcase", "actividad", 100, "otros",
             "Material, servicios, publicidad, gestoría… Pide factura completa a tu nombre."),
    Category("inmueble_alquilado", "Gasto de un inmueble alquilado", "buildings", "alquiler", 100,
             hint="IBI, comunidad, reparaciones, seguro… del piso o local que alquilas."),
    Category("otros", "Otros", "three-dots", "pendiente"),
)}


@dataclass(frozen=True)
class Rule:
    topic: str
    text: str
    examples: tuple[str, ...] = field(default_factory=tuple)


REQUIREMENTS = (
    "Que esté vinculado a la actividad y sea necesario para obtener ingresos (correlación con los ingresos).",
    "Que esté justificado con factura completa a tu nombre y NIF (un ticket no permite deducir el IVA).",
    "Que esté registrado en el libro de gastos (en la app: como factura recibida).",
    "Que se impute al año en que se devenga, aunque se pague en otro.",
)

RULES = (
    Rule("Suministros de la vivienda donde trabajas",
         "Agua, luz, gas, telefonía e internet: deducible el 30 % de la parte proporcional a los metros cuadrados "
         "de la vivienda afectos a la actividad (art. 30.2.5.ª.b LIRPF). Ejemplo: 20 % de la casa afecta → "
         "30 % × 20 % = 6 % de cada factura.", ("Factura de luz de casa de 100 € con 20 % afecto → 6 € deducibles",)),
    Rule("Manutención (dietas)",
         "Comidas en restaurantes en el desarrollo de la actividad, pagadas por medios electrónicos y con factura: "
         "hasta 26,67 €/día en España y 48,08 € en el extranjero; con pernocta, 53,34 € y 91,35 € "
         "(art. 30.2.5.ª.c LIRPF y art. 9 RIRPF). Las comidas en tu municipio habitual o de ocio no son deducibles."),
    Rule("Vehículo",
         "IRPF: solo si está afecto exclusivamente a la actividad (taxistas, transportistas, comerciales, autoescuelas, "
         "vigilancia…). IVA: se presume deducible el 50 % si lo usas también para la actividad (art. 95 LIVA)."),
    Rule("Cuota de autónomos y seguros",
         "La cuota del RETA es deducible al 100 %. El seguro de enfermedad del autónomo, su cónyuge e hijos menores de "
         "25 que convivan: hasta 500 € por persona y año (1.500 € con discapacidad). Seguros de la actividad "
         "(responsabilidad civil, local): 100 %."),
    Rule("Bienes de uso mixto",
         "Móvil, ordenador, software: deducible la parte de uso profesional que puedas justificar. Los bienes de más de "
         "300 € se amortizan (régimen de bienes de escaso valor hasta 300 €)."),
    Rule("Atenciones a clientes",
         "Regalos y comidas con clientes: deducibles hasta el 1 % del importe neto de tu cifra de negocios del año "
         "(art. 15.e Ley 27/2014)."),
    Rule("Nunca deducibles",
         "Gastos personales y familiares (supermercado, ocio, ropa de calle, vacaciones), multas y sanciones, recargos "
         "de apremio, el propio IRPF, donativos (van como deducción en la Renta) y gastos sin justificante.",
         ("Compra del supermercado", "Multa de tráfico", "Cena de cumpleaños")),
    Rule("Gastos de un inmueble que alquilas",
         "No son de la actividad: se deducen del rendimiento del alquiler (intereses, reparaciones, IBI, comunidad, "
         "seguros, suministros que pagas, amortización…). Clasifícalos como «alquiler» e indica el inmueble."),
    Rule("Deducciones de la Renta (no son gastos)",
         "Donativos a entidades de la Ley 49/2002 (80 % hasta 250 €, 40 % el resto; 45 % si donas 3 años seguidos), "
         "aportaciones a planes de pensiones (reducen la base), deducciones por maternidad, familia numerosa, "
         "inversión en vivienda habitual adquirida antes de 2013 y las autonómicas de tu comunidad."),
)


def suggest(category: str) -> tuple[str, int, str]:
    """Sugerencia por categoría: (estado, % deducible, explicación)."""
    c = CATEGORIES.get(category) or CATEGORIES["otros"]
    pct = c.default_pct if c.default_status in {"actividad", "alquiler", "renta"} else 0
    return c.default_status, pct, c.hint


def guide_dict() -> dict:
    return {
        "estados": {k: v[0] for k, v in FISCAL_STATUSES.items()},
        "como_clasificar": (
            "Elige 'actividad' si el gasto es necesario para tu actividad económica y tienes (o pedirás) factura a tu "
            "nombre; indica el porcentaje deducible (100 o la parte profesional). Elige 'alquiler' si es de un inmueble "
            "que alquilas. Elige 'renta' si no es gasto pero da derecho a deducción o reducción en la declaración "
            "(donativos, plan de pensiones). Elige 'no_deducible' para gastos personales. Usa 'pendiente' si te falta "
            "información y pregúntasela al usuario. Explica siempre el motivo en una frase."),
        "requisitos_gasto_actividad": list(REQUIREMENTS),
        "reglas": [{"tema": r.topic, "regla": r.text, "ejemplos": list(r.examples)} for r in RULES],
        "categorias": {k: {"nombre": c.label, "sugerencia": c.default_status, "pct": c.default_pct,
                           "nota": c.hint, "categoria_actividad": c.business_category} for k, c in CATEGORIES.items()},
        "aviso": "Orientación general para estimación directa. En caso de duda, el usuario debe consultar a su asesor.",
    }


def valid_pct(status: str, pct) -> Decimal:
    pct = Decimal(str(pct if pct not in (None, "") else 0))
    if status in {"pendiente", "no_deducible"}:
        return Decimal("0")
    return min(max(pct, Decimal("0")), Decimal("100"))
