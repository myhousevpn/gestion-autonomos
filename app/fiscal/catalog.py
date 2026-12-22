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
    org: str = "AEAT"  # AEAT | ATC (Agencia Tributaria Canaria) | CIUDAD (Ceuta o Melilla)
    steps: tuple[str, ...] = ()  # pasos de presentación propios (fuera de la AEAT o por formulario web)

    @property
    def org_name(self) -> str:
        return {"AEAT": "la Agencia Tributaria (AEAT)", "ATC": "la Agencia Tributaria Canaria",
                "CIUDAD": "tu Ciudad Autónoma (Ceuta o Melilla)"}[self.org]

    @property
    def org_button(self) -> str:
        return {"AEAT": "Abrir en la AEAT", "ATC": "Abrir en la ATC", "CIUDAD": "Abrir la web de mi ciudad"}[self.org]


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
    # ---------------------------------------------------------------- Sociedades
    "200": TaxModel(
        code="200", name="Modelo 200 — Impuesto sobre Sociedades. Declaración anual", short="Impuesto sobre Sociedades",
        tax="IS", periodicity="anual", url=SEDE + "GE04.shtml", icon="building",
        what=("Es la declaración anual con la que una sociedad (SL, SA, cooperativa, sociedad civil con objeto "
              "mercantil…) liquida el impuesto sobre su beneficio. Se parte del resultado contable, se hacen los "
              "ajustes fiscales (gastos no deducibles, etc.), se compensan pérdidas de años anteriores y a la base "
              "imponible se le aplica el tipo que corresponda a la sociedad. De la cuota se restan las deducciones, "
              "las retenciones soportadas y los pagos fraccionados (202) del año."),
        who=("Todas las sociedades y demás entidades sujetas al Impuesto sobre Sociedades con domicilio fiscal en "
             "territorio común, aunque no hayan tenido actividad ni ingresos en el año."),
        when=("En los 25 días naturales siguientes a los 6 meses posteriores al cierre del ejercicio: si coincide "
              "con el año natural, del 1 al 25 de julio del año siguiente (si domicilias, 5 días antes)."),
        how=("Tipos en 2026: general 25 %; entidades de reducida dimensión (cifra de negocios < 10 M€) 23 %; "
             "microempresas (< 1 M€) 19 % hasta 50.000 € de base y 21 % el resto; entidades de nueva creación 15 % "
             "el primer año con beneficio y el siguiente. La app calcula una estimación con tus facturas y los "
             "datos que añadas (nóminas, amortizaciones, ajustes…); el 200 se confecciona en Sociedades WEB, que "
             "pide el balance y la cuenta de pérdidas y ganancias de tu contabilidad."),
        tips=[
            "El resultado contable debe salir de la contabilidad oficial (libro diario): la app no la lleva por ti.",
            "Los tipos de microempresa y de reducida dimensión dependen de la cifra de negocios del ejercicio anterior.",
            "Gastos que no se deducen: el propio Impuesto sobre Sociedades, multas y sanciones, donativos, "
            "liberalidades y gastos no justificados con factura.",
            "Las pérdidas (bases imponibles negativas) se compensan en los años siguientes sin límite temporal.",
            "La AEAT ofrece «datos fiscales» de Sociedades desde junio: compáralos con tus cifras.",
        ],
    ),
    "202": TaxModel(
        code="202", name="Modelo 202 — Impuesto sobre Sociedades. Pagos fraccionados", short="Pagos a cuenta de Sociedades",
        tax="IS", periodicity="fraccionado", url=SEDE + "GE00.shtml", icon="cash-coin",
        what=("Son los tres pagos a cuenta del Impuesto sobre Sociedades del año en curso. Hay dos modalidades: "
              "sobre la cuota del último Impuesto sobre Sociedades vencido (18 %, art. 40.2 LIS) o sobre la base "
              "imponible acumulada del año (5/7 del tipo de gravamen, redondeado por defecto, art. 40.3 LIS)."),
        who=("Las sociedades cuyo último 200 vencido tuvo cuota positiva (modalidad de cuota), las que han optado por "
             "la modalidad de base y, siempre, las que superaron 6 M€ de cifra de negocios en los 12 meses anteriores "
             "(obligadas a la modalidad de base y a presentarlo aunque salga cero). Las demás no lo presentan si no "
             "hay nada que ingresar."),
        when=("Del 1 al 20 de abril, octubre y diciembre (si domicilias, hasta el 15). El de abril se calcula con el "
              "200 de hace dos años (el del año anterior aún no ha vencido) y los de octubre y diciembre con el 200 "
              "presentado en julio."),
        how=("Modalidad de cuota: 18 % × (cuota íntegra − deducciones − bonificaciones − retenciones del último 200). "
             "Modalidad de base: base imponible de enero a marzo, a septiembre o a noviembre × porcentaje (2026: "
             "17 % con el 25 %; 16 % con el 23 %; microempresas 13 % hasta 50.000 € y 15 % el resto) − retenciones del "
             "periodo − pagos anteriores del año."),
        tips=[
            "La modalidad de base se elige con el 036 en febrero y obliga ese año y los siguientes hasta que renuncies.",
            "Si prevés pérdidas este año, la modalidad de base evita adelantar impuesto por el beneficio pasado.",
            "Una sociedad nueva no hace pagos fraccionados hasta tener un 200 con cuota (salvo que elija la base).",
        ],
    ),
    "123": TaxModel(
        code="123", name="Modelo 123 — Retenciones sobre dividendos e intereses", short="Retenciones de capital",
        tax="IRPF", periodicity="trimestral", url=SEDE + "GH04.shtml", icon="piggy-bank",
        what=("Autoliquidación en la que ingresas las retenciones (19 %) que practicas al repartir dividendos a tus "
              "socios o al pagar intereses (por ejemplo, de un préstamo de un socio a la sociedad)."),
        who="Sociedades y autónomos que pagan dividendos, participaciones en beneficios o intereses sujetos a retención.",
        when=("Del 1 al 20 de abril, julio y octubre, y del 1 al 20 de enero (4.º trimestre), solo en los trimestres "
              "en que hayas pagado esas rentas. Grandes empresas: mensual."),
        how="Base (importe íntegro pagado) × 19 % = retención a ingresar. Se presenta en el formulario de la Sede.",
        tips=["El dividendo se retiene cuando se paga, no cuando se acuerda en la junta.",
              "Los dividendos a otra sociedad pueden no llevar retención si aplica la exención por participación "
              "(art. 21 LIS y art. 61 RIS): revísalo."],
    ),
    "193": TaxModel(
        code="193", name="Modelo 193 — Resumen anual de retenciones sobre capital mobiliario", short="Resumen anual del 123",
        tax="Informativa", periodicity="anual", url=SEDE + "GI12.shtml", autoliquidacion=False, icon="list-ol",
        what="Resumen anual de los 123 del año con el detalle de cada socio o prestamista que cobró dividendos o intereses.",
        who="Quien haya presentado algún 123 en el año.",
        when="Del 1 al 31 de enero del año siguiente.",
        how="Por perceptor: NIF, nombre, clave de la renta, importe íntegro y retención. Se presenta por fichero o formulario.",
        tips=["La suma de las retenciones del 193 debe coincidir con lo ingresado en los 123 del año."],
    ),
    "232": TaxModel(
        code="232", name="Modelo 232 — Operaciones vinculadas", short="Operaciones vinculadas",
        tax="Informativa", periodicity="anual", url=SEDE + "GI43.shtml", autoliquidacion=False, icon="diagram-3",
        what=("Declaración informativa de las operaciones con personas o entidades vinculadas (socios con al menos el "
              "25 %, administradores, sus familiares, sociedades del grupo) y con paraísos fiscales."),
        who=("Sociedades con operaciones con una misma persona o entidad vinculada de más de 250.000 € en el año "
             "(a valor de mercado), o con operaciones específicas de más de 100.000 €, o con jurisdicciones no "
             "cooperativas sea cual sea el importe."),
        when="En el mes siguiente a los 10 meses posteriores al cierre: si es el año natural, del 1 al 30 de noviembre.",
        how=("Por cada persona o entidad vinculada: tipo de operación, importe y método de valoración. La retribución "
             "del administrador por su cargo no se declara (art. 18.2 LIS)."),
        tips=["Las operaciones vinculadas deben hacerse a valor de mercado y conviene documentarlo (contrato, "
              "cálculo del precio).",
              "Un préstamo de la sociedad al socio (o al revés) es operación vinculada: fija un interés de mercado."],
    ),
    # ------------------------------------------------------------------ atribución de rentas
    "184": TaxModel(
        code="184", name="Modelo 184 — Declaración informativa anual de entidades en régimen de atribución de rentas",
        short="Atribución de rentas", tax="Informativa", periodicity="anual", autoliquidacion=False, icon="people",
        url="https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GI04.shtml",
        what=("Comunidades de bienes, sociedades civiles sin objeto mercantil y herencias yacentes informan de la renta "
              "que han obtenido y de la parte que corresponde a cada comunero o partícipe. No se paga nada."),
        who=("Las entidades en atribución de rentas que ejercen una actividad económica o cuyas rentas superan "
             "3.000 € al año. No la presentan las que no tienen actividad y no pasan de 3.000 €."),
        when="Del 1 al 31 de enero del año siguiente.",
        how=("Ingresos y gastos de cada fuente de renta (actividad, alquileres…), retenciones soportadas y, por cada "
             "miembro, NIF, domicilio, porcentaje y renta atribuida, con los cambios de composición del año."),
        tips=["La entidad no paga IRPF: cada comunero lleva su parte a su Renta y a su modelo 130.",
              "La reducción por alquiler de vivienda la aplica cada comunero en su Renta, no la entidad.",
              "Un mes después del plazo hay que entregar a cada miembro un escrito con su renta y sus retenciones."],
        steps=("Abre la página del modelo 184 en la Sede de la AEAT y entra en la presentación por formulario.",
               "Identifícate con Cl@ve, certificado o DNIe del representante de la entidad.",
               "Rellena los datos de la entidad y su representante, y las rentas por cada fuente con los importes de "
               "esta página (actividad económica, capital inmobiliario).",
               "Añade cada comunero o partícipe con su NIF, domicilio, porcentaje, renta atribuida y retenciones.",
               "Valida, firma y envía. Guarda el justificante y márcalo aquí como presentado."),
    ),
    # ------------------------------------------------------------------ IGIC (Agencia Tributaria Canaria)
    "420": TaxModel(
        code="420", name="Modelo 420 — IGIC. Régimen general. Autoliquidación trimestral", short="IGIC trimestral",
        tax="IGIC", periodicity="trimestral", org="ATC", icon="percent",
        url="https://www3.gobiernodecanarias.org/tributos/atc/w/modelo-420",
        what=("Es el «303» de Canarias: cada trimestre declaras el IGIC que has cobrado en tus facturas (devengado) y "
              "le restas el IGIC deducible de tus gastos. La diferencia se ingresa o, si es negativa, se compensa en "
              "los trimestres siguientes (o se pide la devolución en el último)."),
        who=("Empresarios y profesionales con domicilio en Canarias en el régimen general del IGIC. No lo presentan "
             "quienes están en el régimen especial del pequeño empresario o profesional (REPEP) ni los inscritos en el "
             "SII del IGIC."),
        when=("1T: del 1 al 20 de abril · 2T: del 1 al 20 de julio · 3T: del 1 al 20 de octubre · 4T: del 1 al 31 de "
              "enero. Con domiciliación, los 15 primeros días del mes (20 en enero)."),
        how=("IGIC devengado por tipo (7 % general, 3 % superreducido, 5 % reducido, 9,5 % y 15 % incrementados, "
             "20 % especial y tipo cero) menos el IGIC deducible de operaciones interiores e importaciones. Se rellena "
             "en el programa de ayuda de la Agencia Tributaria Canaria y se presenta en su sede."),
        tips=["El IGIC de tus compras a proveedores de la península no existe: esas compras llegan sin IVA y, si son "
              "bienes, se liquida el IGIC de importación en la aduana (deducible con el DUA).",
              "Si un trimestre sale negativo, se compensa en los siguientes; en el 4.º puedes pedir la devolución.",
              "El IRPF (130, 111, 115, Renta) sigue presentándose en la AEAT."],
        steps=("Descarga el programa de ayuda del modelo 420 desde la página de la ATC (botón «Abrir en la ATC»).",
               "Crea la autoliquidación del ejercicio y del trimestre con tu NIF y copia los importes de esta página "
               "en los apartados del mismo nombre (devengado por tipo, deducible, compensación).",
               "Valida la declaración en el programa y genera el fichero o el PDF.",
               "Preséntalo en la sede electrónica del Gobierno de Canarias con tu certificado, DNIe o Cl@ve (es "
               "obligatorio por internet) y paga por domiciliación o con el documento de ingreso.",
               "Guarda el justificante y márcalo aquí como presentado."),
    ),
    "425": TaxModel(
        code="425", name="Modelo 425 — IGIC. Declaración-resumen anual", short="Resumen anual IGIC",
        tax="IGIC", periodicity="anual", org="ATC", autoliquidacion=False, icon="calendar3",
        url="https://www3.gobiernodecanarias.org/tributos/atc/w/modelo-425",
        what=("Resumen informativo del IGIC del año: operaciones por tipo, cuotas deducibles y volumen de operaciones. "
              "No se paga nada."),
        who=("Sujetos pasivos del IGIC en régimen general y los incluidos en el régimen especial del pequeño "
             "empresario o profesional (que así informan de su volumen de operaciones)."),
        when="Durante el mes de enero del año siguiente, junto con el último 420 del año.",
        how=("Se suman los cuatro trimestres. En el pequeño empresario se informa el volumen de operaciones, que "
             "decide si sigue en el régimen (límite de 50.000 € desde 2026)."),
        tips=["Las cifras deben cuadrar con tus cuatro 420.",
              "Si eres pequeño empresario y superas 50.000 €, quedas fuera del régimen al año siguiente: actualiza tu "
              "censo con el modelo 400."],
        steps=("Descarga el programa de ayuda del modelo 425 desde la página de la ATC.",
               "Copia los totales del año de esta página en el programa y valida.",
               "Preséntalo en la sede del Gobierno de Canarias con tu certificado, DNIe o Cl@ve.",
               "Guarda el justificante y márcalo aquí como presentado."),
    ),
    # ------------------------------------------------------------------ IPSI (Ceuta y Melilla)
    "IPSI": TaxModel(
        code="IPSI", name="IPSI — Autoliquidación trimestral de operaciones interiores (Ceuta y Melilla)",
        short="IPSI trimestral", tax="IPSI", periodicity="trimestral", org="CIUDAD", icon="percent",
        url="https://oac.tributosceuta.org/3webc/fichaAsunto.do?simular=1&op=26&asunto_ide=1043",
        what=("En Ceuta y Melilla no hay IVA: los servicios que prestas llevan el IPSI, un impuesto de cada Ciudad "
              "Autónoma. Cada trimestre ingresas el IPSI que has repercutido en tus facturas."),
        who=("Empresarios y profesionales que prestan servicios, producen bienes o entregan inmuebles en Ceuta o "
             "Melilla."),
        when=("1T, 2T y 3T: los 20 primeros días de abril, julio y octubre. 4T: hasta el 30 de enero en Ceuta y el 31 "
              "de enero en Melilla."),
        how=("Base imponible por tipo × tipo de la ordenanza de tu ciudad (servicios: 4 % general). El IPSI que te "
             "cobran tus proveedores por servicios, inmuebles o electricidad no se deduce (art. 20.3 Ley 8/1991): "
             "es más gasto de tu actividad."),
        tips=["Ceuta: autoliquidación con el modelo 001 ante los Servicios Tributarios de Ceuta.",
              "Melilla: autoliquidación trimestral ante la Ciudad Autónoma (Servicio del IPSI Operaciones interiores).",
              "En el IRPF, si tus rendimientos tienen derecho a la deducción de Ceuta y Melilla, el pago fraccionado "
              "(130) y la retención de tus facturas se reducen un 60 %."],
        steps=("Abre la web de los Servicios Tributarios de tu ciudad (Ceuta) o la sede de la Ciudad Autónoma de "
               "Melilla.",
               "Rellena la autoliquidación trimestral del IPSI con la base y la cuota de cada tipo de esta página.",
               "Preséntala y paga (positivas: en la caja de servicios tributarios o en una entidad colaboradora).",
               "Guarda el justificante y márcalo aquí como presentado."),
    ),
    # ------------------------------------------------------------------ ventanilla única
    "369": TaxModel(
        code="369", name="Modelo 369 — IVA. Ventanilla única (régimen de la Unión)", short="IVA ventanilla única",
        tax="IVA", periodicity="trimestral", icon="globe-europe-africa",
        url="https://sede.agenciatributaria.gob.es/Sede/iva/iva-comercio-electronico/presentacion-autoliquidaciones-"
            "periodicas-modelo-369.html",
        what=("Declaras en España el IVA de otros países de la UE que has cobrado a particulares de esos países: "
              "ventas a distancia de bienes y servicios de telecomunicaciones, radiodifusión o electrónicos (y otros "
              "servicios que tributan en el país del cliente). La AEAT reparte lo ingresado a cada país."),
        who=("Quien se ha dado de alta en la ventanilla única (formulario 035). El alta es obligatoria cuando las "
             "ventas a particulares de otros países de la UE superan 10.000 € al año (o el año anterior), salvo que "
             "prefieras registrarte en cada país; también puedes optar por ella sin llegar al umbral."),
        when=("Trimestral: hasta el último día del mes siguiente (30 de abril, 31 de julio, 31 de octubre y 31 de "
              "enero). Si un trimestre no hay operaciones, se presenta a cero."),
        how=("Por cada Estado miembro de consumo: base imponible y cuota a cada tipo (general o reducido) de ese "
             "país. No se deduce IVA soportado (eso va en el 303) y las correcciones de periodos anteriores se "
             "declaran aparte."),
        tips=["Mientras no superes 10.000 € (sumando todos los países), esas ventas llevan IVA español y van al 303.",
              "La opción por la ventanilla única sin llegar al umbral te vincula al menos dos años.",
              "Las ventas a empresas de la UE con NIF-IVA no van aquí: son intracomunitarias (349)."],
        steps=("Abre la página del modelo 369 en la Sede de la AEAT y entra en la presentación del periodo.",
               "Identifícate con Cl@ve, certificado o DNIe.",
               "En «Régimen de la Unión», añade cada Estado miembro de consumo con su tipo, base y cuota (los de esta "
               "página). Si hay rectificativas de periodos anteriores, decláralas en el apartado de correcciones.",
               "Valida, firma y envía. Paga con una de las formas que ofrece la Sede (pregunta antes de elegir).",
               "Guarda el justificante y márcalo aquí como presentado."),
    ),
    # ------------------------------------------------------------------ bienes en el extranjero
    "720": TaxModel(
        code="720", name="Modelo 720 — Declaración informativa de bienes y derechos en el extranjero",
        short="Bienes en el extranjero", tax="Informativa", periodicity="anual", autoliquidacion=False,
        icon="globe2", url="https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GI34.shtml",
        what=("Informas a Hacienda de tus cuentas, valores, fondos, seguros e inmuebles fuera de España cuando "
              "alguno de los tres bloques supera 50.000 €. No se paga nada."),
        who=("Residentes fiscales en España titulares, autorizados, beneficiarios o titulares reales de bienes en el "
             "extranjero: cuentas (saldo a 31 de diciembre o medio del último trimestre), valores-fondos-seguros-rentas "
             "o inmuebles, por encima de 50.000 € en cada bloque."),
        when="Del 1 de enero al 31 de marzo del año siguiente.",
        how=("Cada bloque se mira por separado. Después del primer año solo vuelves a presentarlo si el bloque crece "
             "más de 20.000 € respecto de la última declaración, y siempre por los bienes que dejas de tener."),
        tips=["Las criptomonedas no van aquí: van en el modelo 721.",
              "Si presentas tarde sin requerimiento, la sanción se reduce a la mitad (art. 198 LGT)."],
        steps=("Abre la página del modelo 720 en la Sede de la AEAT y entra en «Presentación mediante formulario».",
               "Identifícate con Cl@ve, certificado o DNIe.",
               "Añade un registro por cada bien de la tabla «Se declara: Sí», con su clave, subclave, condición, país, "
               "entidad, identificación, fechas, origen (A, M o C) y valoraciones.",
               "Valida, firma y envía. Guarda el justificante y márcalo aquí como presentado."),
    ),
    "721": TaxModel(
        code="721", name="Modelo 721 — Declaración informativa de monedas virtuales en el extranjero",
        short="Criptomonedas en el extranjero", tax="Informativa", periodicity="anual", autoliquidacion=False,
        icon="currency-bitcoin", url="https://sede.agenciatributaria.gob.es/Sede/procedimientoini/GI55.shtml",
        what=("Informas del saldo de tus criptomonedas guardadas por exchanges o custodios extranjeros cuando, todas "
              "juntas, valen más de 50.000 € a 31 de diciembre. No se paga nada."),
        who=("Residentes en España titulares, autorizados, beneficiarios, con poder de disposición o titulares reales "
             "de monedas virtuales custodiadas por entidades extranjeras. La autocustodia no se declara."),
        when="Del 1 de enero al 31 de marzo del año siguiente.",
        how=("Por cada moneda: custodio (nombre, país, NIF si lo tiene), denominación y siglas, número de unidades a 31 "
             "de diciembre, valor unitario en euros y fuente de la cotización. Los años siguientes, solo si el saldo "
             "crece más de 20.000 € o si dejas de tener alguna."),
        tips=["Los saldos en exchanges españoles no van al 721 (los declara el propio exchange en el modelo 172).",
              "Guarda la captura de la cotización del 31 de diciembre que uses."],
        steps=("Abre la página del modelo 721 en la Sede de la AEAT (formulario web).",
               "Identifícate con Cl@ve, certificado o DNIe.",
               "Añade un registro por cada moneda de la tabla con «Se declara: Sí»: custodio, moneda, unidades, valor "
               "unitario, fuente de la cotización y origen (A, M o C).",
               "Valida, firma y envía. Guarda el justificante y márcalo aquí como presentado."),
    ),
}

QUARTERLY_MODELS = [c for c, m in MODELS.items() if m.periodicity == "trimestral"]
ANNUAL_MODELS = [c for c, m in MODELS.items() if m.periodicity == "anual"]


def get_model(code: str) -> TaxModel | None:
    return MODELS.get(code)
