"""Catálogo de modelos de la AEAT que gestiona la app.

Cada entrada incluye:
* ``url``: página oficial de la Sede electrónica de la AEAT (procedimiento) donde
  se descarga/presenta el modelo. Verificadas en
  https://sede.agenciatributaria.gob.es/Sede/presentar-consultar-declaraciones-modelo.html
* textos pedagógicos: qué es, quién lo presenta, cuándo, cómo se calcula y consejos.
* ``periodicity``: trimestral | anual | censal.
"""
from __future__ import annotations

from dataclasses import dataclass, field

SEDE = "https://sede.agenciatributaria.gob.es/Sede/procedimientoini/"


@dataclass(frozen=True)
class TaxModel:
    code: str
    name: str
    short: str
    tax: str  # IVA | IRPF | Informativa | Censal
    periodicity: str
    url: str
    what: str
    who: str
    when: str
    how: str
    tips: list[str] = field(default_factory=list)
    autoliquidacion: bool = True  # False → declaración informativa
    icon: str = "file-earmark-text"


MODELS: dict[str, TaxModel] = {
    "303": TaxModel(
        code="303", name="Modelo 303 — IVA. Autoliquidación trimestral", short="IVA trimestral",
        tax="IVA", periodicity="trimestral", url=SEDE + "G414.shtml", icon="percent",
        what=("Es la declaración en la que liquidas el IVA de cada trimestre: sumas el IVA que has "
              "cobrado en tus facturas emitidas (IVA repercutido o devengado) y le restas el IVA que "
              "has pagado en tus facturas de gastos deducibles (IVA soportado). La diferencia es lo "
              "que ingresas a Hacienda o, si es negativa, lo que compensas en trimestres siguientes "
              "(o pides que te devuelvan en el 4.º trimestre)."),
        who=("Todos los autónomos que realizan actividades sujetas y no exentas de IVA en territorio "
             "común (península y Baleares). No lo presentan: actividades exentas (médicos, "
             "formación reglada, seguros…), comerciantes minoristas en recargo de equivalencia, "
             "y quienes tributan en Canarias, Ceuta, Melilla o territorios forales."),
        when=("1T: del 1 al 20 de abril · 2T: del 1 al 20 de julio · 3T: del 1 al 20 de octubre · "
              "4T: del 1 al 30 de enero del año siguiente. Si domicilias el pago, el plazo acaba 5 días antes."),
        how=("Casillas principales: bases e IVA devengado por tipo (21 %, 10 %, 4 %), IVA deducible de "
             "operaciones interiores (28-29) y de bienes de inversión (30-31), adquisiciones "
             "intracomunitarias (10-11 y 36-37). Resultado = total devengado (27) − total a deducir (45)."),
        tips=[
            "Solo puedes deducir el IVA de facturas completas a tu nombre y relacionadas con la actividad.",
            "Si el resultado sale a devolver en los tres primeros trimestres, se compensa: anótalo en la casilla de cuotas a compensar del siguiente.",
            "Aunque no hayas facturado nada, el 303 hay que presentarlo (con resultado cero).",
            "Las facturas de proveedores de otro país de la UE (p. ej. publicidad en Google o Meta) llevan inversión del sujeto pasivo: el IVA se declara como devengado y deducible a la vez.",
        ],
    ),
    "390": TaxModel(
        code="390", name="Modelo 390 — IVA. Declaración-resumen anual", short="Resumen anual IVA",
        tax="IVA", periodicity="anual", url=SEDE + "G412.shtml", autoliquidacion=False, icon="calendar3",
        what=("Resumen informativo de todos los modelos 303 presentados durante el año. No se paga nada: "
              "sirve para que Hacienda cuadre el IVA anual (volumen de operaciones, bases por tipo, etc.)."),
        who=("Todos los obligados a presentar el 303, salvo quienes estén exonerados: desde 2018, los "
             "que solo tributan en régimen simplificado o arrendamientos y presentan el 4T con los datos "
             "anuales, y quienes llevan los libros de IVA en la Sede electrónica (SII o llevanza voluntaria)."),
        when="Del 1 al 30 de enero del año siguiente (junto con el 303 del 4.º trimestre).",
        how=("Se suman las bases y cuotas de los cuatro trimestres. Es importante el «volumen de "
             "operaciones» (casilla 108), que determina si superas límites como los del 347 o los de módulos."),
        tips=["Las cifras deben cuadrar exactamente con la suma de tus cuatro 303.",
              "Si presentas el 390 fuera de plazo hay sanción aunque no salga nada a pagar."],
    ),
    "130": TaxModel(
        code="130", name="Modelo 130 — IRPF. Pago fraccionado (estimación directa)",
        short="IRPF trimestral (directa)", tax="IRPF", periodicity="trimestral", url=SEDE + "G601.shtml",
        icon="graph-up-arrow",
        what=("Es un adelanto trimestral de tu IRPF. Pagas el 20 % del beneficio acumulado del año "
              "(ingresos − gastos deducibles desde el 1 de enero), menos lo ya pagado en trimestres "
              "anteriores y menos las retenciones que te han practicado tus clientes."),
        who=("Autónomos en estimación directa (normal o simplificada). NO están obligados los "
             "profesionales a los que, en el año anterior, al menos el 70 % de sus ingresos tuvieron "
             "retención de IRPF (porque ya pagan vía retenciones)."),
        when=("1T: 1-20 de abril · 2T: 1-20 de julio · 3T: 1-20 de octubre · 4T: 1-30 de enero del año siguiente."),
        how=("Casilla 01 ingresos acumulados · 02 gastos acumulados · 03 rendimiento neto · 04 = 20 % de 03 · "
             "05 pagos fraccionados anteriores · 06 retenciones acumuladas · 07 = 04 − 05 − 06. En "
             "estimación directa simplificada se suma a los gastos un 5 % de difícil justificación "
             "(máx. 2.000 €/año). Si tu rendimiento neto del año anterior fue ≤ 12.000 € puedes "
             "aplicar una minoración (casilla 13)."),
        tips=["Es acumulativo: el 3T incluye enero-septiembre y descuenta lo pagado en 1T y 2T.",
              "Un resultado negativo no se devuelve, pero se descuenta en los siguientes trimestres del mismo año.",
              "La cuota de autónomos (RETA) es gasto deducible."],
    ),
    "131": TaxModel(
        code="131", name="Modelo 131 — IRPF. Pago fraccionado (estimación objetiva / módulos)",
        short="IRPF trimestral (módulos)", tax="IRPF", periodicity="trimestral", url=SEDE + "G602.shtml",
        icon="grid-3x3",
        what=("Adelanto trimestral del IRPF para quienes tributan por módulos. No depende de lo que "
              "ganes realmente, sino de los «signos, índices o módulos» de tu actividad (metros del local, "
              "personal, potencia eléctrica…), según la Orden de módulos de cada año."),
        who="Autónomos acogidos al régimen de estimación objetiva (módulos).",
        when="1T: 1-20 de abril · 2T: 1-20 de julio · 3T: 1-20 de octubre · 4T: 1-30 de enero.",
        how=("Se aplica un porcentaje sobre el rendimiento neto previo calculado con los módulos: 4 % con "
             "carácter general, 3 % si tienes un asalariado y 2 % si no tienes ninguno (2 % en "
             "actividades agrícolas y ganaderas). Se restan las retenciones soportadas."),
        tips=["Si superas 250.000 € de ingresos (o 125.000 € facturados a empresarios) quedas excluido de módulos.",
              "Necesitamos los datos de tus módulos para calcularlo exactamente: introdúcelos en el formulario."],
    ),
    "100": TaxModel(
        code="100", name="Modelo 100 — Declaración de la Renta (IRPF anual)", short="Renta anual",
        tax="IRPF", periodicity="anual", url=SEDE + "G229.shtml", icon="house-check",
        what=("Es la declaración anual del IRPF. Incluye tu rendimiento de actividad económica (ingresos − "
              "gastos), y el resto de tus rentas (trabajo, alquileres, ahorro…). Se descuentan los pagos "
              "fraccionados (130/131) y las retenciones del año."),
        who="Todos los autónomos están obligados a presentarla, aunque el resultado sea a devolver.",
        when=("Campaña de Renta: normalmente desde principios de abril hasta el 30 de junio del año "
              "siguiente. Si sale a pagar y domicilias, hasta unos días antes del 30 de junio."),
        how=("Se presenta en Renta WEB. La app te da el resumen de la actividad y, sobre todo, los libros "
             "registro en el formato de la AEAT: en el apartado de actividades en estimación directa pulsa "
             "«Importar Libros Registro» y se rellenan los ingresos, los gastos por concepto y las "
             "retenciones. Después completa el resto de tus rentas y deducciones."),
        tips=["Puedes fraccionar el pago en dos plazos (60 % en junio, 40 % en noviembre) sin intereses.",
              "Antes de importar los libros, revisa el «Concepto AEAT» de tus gastos: decide la casilla de la Renta.",
              "Revisa las deducciones autonómicas de tu comunidad.",
              "Si alquilas un piso o local, calcula el rendimiento en «Inmuebles en alquiler»: la app te da la "
              "ficha con los datos que pide Renta WEB y la reducción por alquiler de vivienda."],
    ),
    "111": TaxModel(
        code="111", name="Modelo 111 — Retenciones de trabajo y actividades profesionales",
        short="Retenciones IRPF", tax="IRPF", periodicity="trimestral", url=SEDE + "GH01.shtml",
        icon="people",
        what=("Si pagas nóminas a empleados o facturas de otros profesionales que llevan retención de "
              "IRPF (p. ej. tu gestoría, un abogado, un diseñador autónomo), tú retienes ese importe y "
              "debes ingresarlo en Hacienda mediante este modelo."),
        who="Autónomos con trabajadores o que reciben facturas de profesionales con retención.",
        when="1T: 1-20 de abril · 2T: 1-20 de julio · 3T: 1-20 de octubre · 4T: 1-20 de enero.",
        how=("Se declaran el número de perceptores, la base de las retenciones y el importe retenido, "
             "separando rendimientos del trabajo (nóminas) y de actividades económicas (facturas de "
             "profesionales). La app suma automáticamente las facturas recibidas con IRPF que no son de alquiler."),
        tips=["Si un trimestre no tienes retenciones, no es obligatorio presentarlo.",
              "Al final del año tendrás que presentar el resumen anual (modelo 190)."],
    ),
    "190": TaxModel(
        code="190", name="Modelo 190 — Resumen anual de retenciones (111)", short="Resumen anual 111",
        tax="Informativa", periodicity="anual", url=SEDE + "GI10.shtml", autoliquidacion=False,
        icon="list-check",
        what=("Resumen anual informativo de todas las retenciones declaradas en los 111. Identifica a cada "
              "perceptor (NIF, nombre) con su base y retención, para que Hacienda pueda cruzar los datos."),
        who="Quien haya presentado algún modelo 111 durante el año.",
        when="Del 1 al 31 de enero del año siguiente.",
        how=("Una línea por perceptor y clave de percepción: «A» empleados, «G» actividades "
             "profesionales. Los totales deben coincidir con la suma de los 111."),
        tips=["Comprueba que los NIF de tus proveedores son correctos; si no, Hacienda te requerirá."],
    ),
    "115": TaxModel(
        code="115", name="Modelo 115 — Retenciones por alquiler de inmuebles urbanos",
        short="Retenciones alquiler", tax="IRPF", periodicity="trimestral", url=SEDE + "GH02.shtml",
        icon="building",
        what=("Si alquilas un local u oficina para tu actividad, debes retener (19 %) sobre la renta del "
              "alquiler y entregar esa retención a Hacienda trimestralmente con este modelo."),
        who=("Autónomos que pagan alquiler de un inmueble urbano afecto a la actividad, salvo excepciones "
             "(p. ej. si el arrendador está exonerado o la renta anual no supera 900 €)."),
        when="1T: 1-20 de abril · 2T: 1-20 de julio · 3T: 1-20 de octubre · 4T: 1-20 de enero.",
        how=("Número de arrendadores, base (renta sin IVA) y retención. La app lo calcula con las facturas "
             "recibidas de categoría «Alquiler» que llevan retención."),
        tips=["Si alquilas una vivienda y trabajas desde casa, normalmente no hay retención (no es inmueble urbano afecto en exclusiva)."],
    ),
    "180": TaxModel(
        code="180", name="Modelo 180 — Resumen anual de retenciones por alquileres (115)",
        short="Resumen anual 115", tax="Informativa", periodicity="anual", url=SEDE + "GI00.shtml",
        autoliquidacion=False, icon="buildings",
        what="Resumen anual informativo de los 115, con los datos de cada arrendador y del inmueble.",
        who="Quien haya presentado algún modelo 115 durante el año.",
        when="Del 1 al 31 de enero del año siguiente.",
        how=("Por cada arrendador: NIF, nombre, referencia catastral y dirección del inmueble, base y "
             "retención anual. Añade la referencia catastral en la ficha del proveedor."),
        tips=["La referencia catastral está en el recibo del IBI o en la Sede del Catastro."],
    ),
    "349": TaxModel(
        code="349", name="Modelo 349 — Operaciones intracomunitarias", short="Intracomunitarias",
        tax="Informativa", periodicity="trimestral", url=SEDE + "GI28.shtml", autoliquidacion=False,
        icon="globe-europe-africa",
        what=("Declaración informativa de las compras y ventas de bienes y servicios con empresas o "
              "autónomos de otros países de la UE (con NIF-IVA válido en VIES)."),
        who=("Autónomos dados de alta en el Registro de Operadores Intracomunitarios (ROI) que hayan "
             "realizado alguna operación intracomunitaria en el periodo (p. ej. publicidad en Meta o "
             "Google Ireland, ventas a clientes de la UE)."),
        when=("Trimestral: 1T 1-20 de abril · 2T 1-20 de julio · 3T 1-20 de octubre · 4T 1-30 de enero. "
              "Mensual si las entregas de bienes superan 50.000 € en el trimestre."),
        how=("Una línea por operador y clave: E (entregas de bienes), A (adquisiciones de bienes), "
             "S (servicios prestados), I (servicios adquiridos)."),
        tips=["Solo se presenta en los periodos en los que hayas tenido operaciones intracomunitarias.",
              "Comprueba el NIF-IVA de tus clientes en VIES antes de facturar sin IVA."],
    ),
    "347": TaxModel(
        code="347", name="Modelo 347 — Operaciones con terceras personas", short="Operaciones > 3.005,06 €",
        tax="Informativa", periodicity="anual", url=SEDE + "GI27.shtml", autoliquidacion=False,
        icon="people-fill",
        what=("Declaración informativa anual de los clientes y proveedores con los que, en conjunto, "
              "hayas operado por más de 3.005,06 € (IVA incluido) en el año."),
        who=("Autónomos y empresas con operaciones que superen ese importe. No están obligados quienes "
             "llevan los libros en el SII ni quienes solo tienen operaciones ya declaradas en otros "
             "modelos (p. ej. las facturas con retención del 190/180, o las intracomunitarias del 349). "
             "Los autónomos en módulos solo declaran las adquisiciones con factura."),
        when="Del 1 al 28 (o 29) de febrero del año siguiente.",
        how=("Por cada tercero: NIF, nombre, importe anual y desglose por trimestres, con clave "
             "A (compras) o B (ventas). La app detecta automáticamente qué terceros superan el umbral."),
        tips=["Si no tienes ningún tercero por encima del umbral, no presentas nada.",
              "Los importes se declaran con IVA incluido."],
    ),
    "036": TaxModel(
        code="036", name="Modelo 036 — Declaración censal", short="Alta, modificación y baja",
        tax="Censal", periodicity="censal", url=SEDE + "G322.shtml", autoliquidacion=False,
        icon="person-vcard",
        what=("Es el formulario con el que te das de alta como autónomo en Hacienda, comunicas cambios "
              "(domicilio, actividad, regímenes de IVA/IRPF, alta en el ROI para operaciones "
              "intracomunitarias…) y te das de baja. Desde 2023 sustituye también al antiguo modelo 037."),
        who="Todo autónomo, en el momento del alta, de cualquier cambio relevante y de la baja.",
        when=("Alta: antes de empezar la actividad. Modificaciones: en el plazo de un mes desde el cambio. "
              "Baja: en el plazo de un mes desde el cese."),
        how=("No se calcula nada: la app te muestra un resumen de tus datos censales para que compruebes "
             "que lo que figura en Hacienda coincide con tu realidad (epígrafe IAE, regímenes, obligaciones)."),
        tips=["Tras el 036, recuerda darte de alta en la Seguridad Social (RETA) antes de iniciar la actividad.",
              "Cambiar de estimación directa a módulos (o al revés) se comunica en diciembre para el año siguiente."],
    ),
}

QUARTERLY_MODELS = [c for c, m in MODELS.items() if m.periodicity == "trimestral"]
ANNUAL_MODELS = [c for c, m in MODELS.items() if m.periodicity == "anual"]


def get_model(code: str) -> TaxModel | None:
    return MODELS.get(code)
