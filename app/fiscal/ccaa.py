"""Comunidades autónomas y sus particularidades fiscales para autónomos.

Las particularidades se muestran en Ayuda y en el Calendario cuando el usuario
filtra por su comunidad. El caso más importante son los territorios con
régimen fiscal propio (País Vasco, Navarra) y los que no aplican IVA
(Canarias → IGIC; Ceuta y Melilla → IPSI).
"""

CCAA = {
    "AN": "Andalucía",
    "AR": "Aragón",
    "AS": "Principado de Asturias",
    "IB": "Illes Balears",
    "CN": "Canarias",
    "CB": "Cantabria",
    "CL": "Castilla y León",
    "CM": "Castilla-La Mancha",
    "CT": "Cataluña",
    "VC": "Comunitat Valenciana",
    "EX": "Extremadura",
    "GA": "Galicia",
    "MD": "Comunidad de Madrid",
    "MC": "Región de Murcia",
    "NC": "Comunidad Foral de Navarra",
    "PV": "País Vasco",
    "RI": "La Rioja",
    "CE": "Ceuta",
    "ML": "Melilla",
}

# Territorios donde el IVA estatal NO se aplica (los modelos 303/390 no proceden).
NO_IVA = {"CN", "CE", "ML"}
# Territorios forales: IRPF e IVA se presentan ante la Hacienda Foral, no la AEAT.
FORAL = {"PV", "NC"}

_COMMON_RENTA = (
    "En la declaración de la Renta (modelo 100) cada comunidad aplica su propio tramo autonómico "
    "del IRPF y sus deducciones autonómicas (alquiler de vivienda, nacimiento de hijos, gastos "
    "educativos, etc.). Revísalas en el programa Renta WEB antes de presentar."
)

PARTICULARITIES = {
    "CN": [
        ("No hay IVA: se aplica el IGIC",
         "En Canarias no se presenta el 303 ni el 390. Tus facturas llevan IGIC (7 % general; también hay tipo cero, "
         "1 %, 3 % superreducido, 5 % reducido, 9,5 % y 15 % incrementados y 20 % especial) y lo declaras ante la "
         "Agencia Tributaria Canaria: modelo 420 cada trimestre y resumen anual 425 en enero. La app los calcula. "
         "(Texto refundido del IGIC, Decreto Legislativo 1/2025)."),
        ("Lo que sí se presenta ante la AEAT",
         "El IRPF (modelos 130/131, 111, 115, 190, 180 y Renta), la declaración de operaciones con "
         "terceros (347) y el censal (036) siguen presentándose ante la AEAT."),
        ("Pequeño empresario o profesional (REPEP)",
         "Si eres persona física y tu volumen de operaciones del año anterior no superó 50.000 € (límite desde 2026), "
         "puedes acogerte con el modelo 400: facturas sin IGIC con la mención «Exención franquicia fiscal», no "
         "presentas el 420 y en enero informas tu volumen en el 425. Indícalo en Mi perfil."),
    ],
    "CE": [
        ("No hay IVA: se aplica el IPSI",
         "En Ceuta no se aplica el IVA sino el IPSI (Impuesto sobre la Producción, los Servicios y la Importación), "
         "que gestionan los Servicios Tributarios de Ceuta: autoliquidación trimestral (modelo 001), 4 % general en "
         "servicios. El IPSI de tus gastos por servicios no se deduce. No presentarás 303 ni 390."),
        ("Bonificación en el IRPF",
         "Los rendimientos obtenidos en Ceuta tienen una deducción del 60 % de la cuota íntegra en el IRPF si "
         "cumples los requisitos (art. 68.4 LIRPF). Por eso tu pago fraccionado del 130 baja al 8 % y la retención de "
         "tus facturas al 6 % (2,8 % si eres nuevo autónomo)."),
    ],
    "ML": [
        ("No hay IVA: se aplica el IPSI",
         "En Melilla no se aplica el IVA sino el IPSI, que gestiona la Ciudad Autónoma: autoliquidación trimestral de "
         "operaciones interiores, 4 % general en servicios. El IPSI de tus gastos por servicios no se deduce. No "
         "presentarás 303 ni 390."),
        ("Bonificación en el IRPF",
         "Los rendimientos obtenidos en Melilla tienen una deducción del 60 % de la cuota íntegra en el IRPF si "
         "cumples los requisitos (art. 68.4 LIRPF). Por eso tu pago fraccionado del 130 baja al 8 % y la retención de "
         "tus facturas al 6 % (2,8 % si eres nuevo autónomo)."),
    ],
    "PV": [
        ("Hacienda Foral",
         "Si tu domicilio fiscal está en Álava, Bizkaia o Gipuzkoa, el IRPF y, en general, el IVA se "
         "presentan ante tu Diputación Foral, con sus propios modelos, plazos y programas "
         "(p. ej. Bizkaia usa el sistema BATUZ / TicketBAI en lugar de Verifactu)."),
        ("TicketBAI",
         "En el País Vasco la obligación antifraude equivalente a Verifactu es TicketBAI (y BATUZ en "
         "Bizkaia). Verifactu no aplica a los contribuyentes forales."),
        ("Usa la app como borrador",
         "Los cálculos de IVA e IRPF de esta app te sirven de referencia, pero confirma casillas y "
         "plazos en la sede electrónica de tu Diputación Foral."),
    ],
    "NC": [
        ("Hacienda Foral de Navarra",
         "Si tu domicilio fiscal está en Navarra, IRPF e IVA se presentan ante la Hacienda Foral de "
         "Navarra con sus propios modelos (p. ej. F-69 para el IVA trimestral) y plazos."),
        ("Usa la app como borrador",
         "Los cálculos te sirven de referencia; confirma casillas y plazos en la sede de Hacienda Navarra."),
    ],
    "CT": [
        ("Impuestos autonómicos",
         "Cataluña tiene tributos propios (p. ej. sobre estancias turísticas) gestionados por la "
         "Agència Tributària de Catalunya. Si desarrollas actividades turísticas, revísalo."),
    ],
    "IB": [
        ("Impuesto de turismo sostenible",
         "Si tu actividad es de alojamiento turístico, debes recaudar y declarar el impuesto sobre "
         "estancias turísticas ante la Agència Tributària de les Illes Balears."),
    ],
    "MD": [
        ("Deducciones autonómicas generosas",
         "La Comunidad de Madrid tiene un tramo autonómico de IRPF reducido y deducciones propias "
         "(p. ej. por inversión en empresas de nueva creación o por alquiler de vivienda de jóvenes)."),
    ],
    "AN": [
        ("Ayudas a autónomos",
         "Andalucía ha venido complementando la tarifa plana estatal durante más meses "
         "(«cuota cero»). Consulta las convocatorias vigentes de la Junta."),
    ],
    "MC": [
        ("Cuota cero",
         "La Región de Murcia ha ofrecido programas de «cuota cero» que complementan la tarifa plana. "
         "Consulta la convocatoria vigente."),
    ],
}


def particularities_for(code: str) -> list[tuple[str, str]]:
    items = list(PARTICULARITIES.get(code, []))
    items.append(("Tramo autonómico de la Renta", _COMMON_RENTA))
    return items


def uses_iva(code: str | None) -> bool:
    return (code or "MD") not in NO_IVA


def is_foral(code: str | None) -> bool:
    return (code or "MD") in FORAL
