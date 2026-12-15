"""Cuadro de cuentas del Plan General de Contabilidad de pymes (RD 1515/2007) y modelos de cuentas anuales.

* ``ACCOUNTS``: grupos (1 dígito), subgrupos (2) y cuentas (3 o más) más habituales del PGC de pymes. Se puede
  apuntar en cualquier cuenta de 3 o más dígitos y en las subcuentas que cree el usuario (p. ej. 43000012 para un
  cliente concreto); los grupos y subgrupos solo agrupan.
* ``BALANCE`` y ``PYG``: partidas del balance y de la cuenta de pérdidas y ganancias de pymes con la casilla del
  modelo 200 de la AEAT y las cuentas que la forman, según el Manual práctico de Sociedades 2025 de la AEAT
  (capítulo 4, «Estados contables del modelo 200», páginas 3 a 8).
"""
from __future__ import annotations

ACCOUNTS: dict[str, str] = {
    # ------------------------------------------------------------------ Grupo 1
    "1": "Financiación básica",
    "10": "Capital",
    "100": "Capital social",
    "101": "Fondo social",
    "102": "Capital",
    "103": "Socios por desembolsos no exigidos",
    "1030": "Socios por desembolsos no exigidos, capital social",
    "1034": "Socios por desembolsos no exigidos, capital pendiente de inscripción",
    "104": "Socios por aportaciones no dinerarias pendientes",
    "1040": "Socios por aportaciones no dinerarias pendientes, capital social",
    "1044": "Socios por aportaciones no dinerarias pendientes, capital pendiente de inscripción",
    "108": "Acciones o participaciones propias en situaciones especiales",
    "109": "Acciones o participaciones propias para reducción de capital",
    "11": "Reservas y otros instrumentos de patrimonio",
    "110": "Prima de emisión o asunción",
    "111": "Otros instrumentos de patrimonio neto",
    "112": "Reserva legal",
    "113": "Reservas voluntarias",
    "114": "Reservas especiales",
    "1141": "Reservas estatutarias",
    "1142": "Reserva por capital amortizado",
    "1148": "Reserva de nivelación de bases imponibles (art. 105 LIS)",
    "1149": "Reserva de capitalización (art. 25 LIS)",
    "118": "Aportaciones de socios o propietarios",
    "119": "Diferencias por ajuste del capital a euros",
    "12": "Resultados pendientes de aplicación",
    "120": "Remanente",
    "121": "Resultados negativos de ejercicios anteriores",
    "129": "Resultado del ejercicio",
    "13": "Subvenciones, donaciones y legados",
    "130": "Subvenciones oficiales de capital",
    "131": "Donaciones y legados de capital",
    "132": "Otras subvenciones, donaciones y legados",
    "14": "Provisiones",
    "141": "Provisión para impuestos",
    "142": "Provisión para otras responsabilidades",
    "143": "Provisión por desmantelamiento, retiro o rehabilitación del inmovilizado",
    "145": "Provisión para actuaciones medioambientales",
    "15": "Deudas a largo plazo con características especiales",
    "150": "Acciones o participaciones a largo plazo consideradas como pasivos financieros",
    "16": "Deudas a largo plazo con partes vinculadas",
    "160": "Deudas a largo plazo con entidades de crédito vinculadas",
    "161": "Proveedores de inmovilizado a largo plazo, partes vinculadas",
    "162": "Acreedores por arrendamiento financiero a largo plazo, partes vinculadas",
    "163": "Otras deudas a largo plazo con partes vinculadas",
    "17": "Deudas a largo plazo por préstamos recibidos y otros conceptos",
    "170": "Deudas a largo plazo con entidades de crédito",
    "171": "Deudas a largo plazo",
    "172": "Deudas a largo plazo transformables en subvenciones, donaciones y legados",
    "173": "Proveedores de inmovilizado a largo plazo",
    "174": "Acreedores por arrendamiento financiero a largo plazo",
    "175": "Efectos a pagar a largo plazo",
    "176": "Pasivos por derivados financieros a largo plazo",
    "177": "Obligaciones y bonos",
    "179": "Deudas representadas en otros valores negociables",
    "18": "Pasivos por fianzas, garantías y otros conceptos a largo plazo",
    "180": "Fianzas recibidas a largo plazo",
    "181": "Anticipos recibidos por ventas o prestaciones de servicios a largo plazo",
    "185": "Depósitos recibidos a largo plazo",
    "189": "Garantías financieras a largo plazo",
    "19": "Situaciones transitorias de financiación",
    "190": "Acciones o participaciones emitidas",
    "192": "Suscriptores de acciones",
    "194": "Capital emitido pendiente de inscripción",
    # ------------------------------------------------------------------ Grupo 2
    "2": "Activo no corriente",
    "20": "Inmovilizaciones intangibles",
    "200": "Investigación",
    "201": "Desarrollo",
    "202": "Concesiones administrativas",
    "203": "Propiedad industrial",
    "204": "Fondo de comercio",
    "205": "Derechos de traspaso",
    "206": "Aplicaciones informáticas",
    "209": "Anticipos para inmovilizaciones intangibles",
    "21": "Inmovilizaciones materiales",
    "210": "Terrenos y bienes naturales",
    "211": "Construcciones",
    "212": "Instalaciones técnicas",
    "213": "Maquinaria",
    "214": "Utillaje",
    "215": "Otras instalaciones",
    "216": "Mobiliario",
    "217": "Equipos para procesos de información",
    "218": "Elementos de transporte",
    "219": "Otro inmovilizado material",
    "22": "Inversiones inmobiliarias",
    "220": "Inversiones en terrenos y bienes naturales",
    "221": "Inversiones en construcciones",
    "23": "Inmovilizaciones materiales en curso",
    "230": "Adaptación de terrenos y bienes naturales",
    "231": "Construcciones en curso",
    "232": "Instalaciones técnicas en montaje",
    "233": "Maquinaria en montaje",
    "237": "Equipos para procesos de información en montaje",
    "239": "Anticipos para inmovilizaciones materiales",
    "24": "Inversiones financieras a largo plazo en partes vinculadas",
    "240": "Participaciones a largo plazo en partes vinculadas",
    "241": "Valores representativos de deuda a largo plazo de partes vinculadas",
    "242": "Créditos a largo plazo a partes vinculadas",
    "249": "Desembolsos pendientes sobre participaciones a largo plazo en partes vinculadas",
    "25": "Otras inversiones financieras a largo plazo",
    "250": "Inversiones financieras a largo plazo en instrumentos de patrimonio",
    "251": "Valores representativos de deuda a largo plazo",
    "252": "Créditos a largo plazo",
    "253": "Créditos a largo plazo por enajenación de inmovilizado",
    "254": "Créditos a largo plazo al personal",
    "255": "Activos por derivados financieros a largo plazo",
    "258": "Imposiciones a largo plazo",
    "259": "Desembolsos pendientes sobre participaciones en el patrimonio neto a largo plazo",
    "26": "Fianzas y depósitos constituidos a largo plazo",
    "260": "Fianzas constituidas a largo plazo",
    "265": "Depósitos constituidos a largo plazo",
    "28": "Amortización acumulada del inmovilizado",
    "280": "Amortización acumulada del inmovilizado intangible",
    "2800": "Amortización acumulada de investigación",
    "2801": "Amortización acumulada de desarrollo",
    "2802": "Amortización acumulada de concesiones administrativas",
    "2803": "Amortización acumulada de propiedad industrial",
    "2804": "Amortización acumulada de fondo de comercio",
    "2805": "Amortización acumulada de derechos de traspaso",
    "2806": "Amortización acumulada de aplicaciones informáticas",
    "281": "Amortización acumulada del inmovilizado material",
    "2811": "Amortización acumulada de construcciones",
    "2812": "Amortización acumulada de instalaciones técnicas",
    "2813": "Amortización acumulada de maquinaria",
    "2814": "Amortización acumulada de utillaje",
    "2815": "Amortización acumulada de otras instalaciones",
    "2816": "Amortización acumulada de mobiliario",
    "2817": "Amortización acumulada de equipos para procesos de información",
    "2818": "Amortización acumulada de elementos de transporte",
    "2819": "Amortización acumulada de otro inmovilizado material",
    "282": "Amortización acumulada de las inversiones inmobiliarias",
    "29": "Deterioro de valor de activos no corrientes",
    "290": "Deterioro de valor del inmovilizado intangible",
    "291": "Deterioro de valor del inmovilizado material",
    "292": "Deterioro de valor de las inversiones inmobiliarias",
    "293": "Deterioro de valor de participaciones a largo plazo en partes vinculadas",
    "297": "Deterioro de valor de valores representativos de deuda a largo plazo",
    "298": "Deterioro de valor de créditos a largo plazo",
    # ------------------------------------------------------------------ Grupo 3
    "3": "Existencias",
    "30": "Comerciales",
    "300": "Mercaderías",
    "31": "Materias primas",
    "310": "Materias primas",
    "32": "Otros aprovisionamientos",
    "320": "Elementos y conjuntos incorporables",
    "321": "Combustibles",
    "322": "Repuestos",
    "325": "Materiales diversos",
    "326": "Embalajes",
    "327": "Envases",
    "328": "Material de oficina",
    "33": "Productos en curso",
    "330": "Productos en curso",
    "34": "Productos semiterminados",
    "340": "Productos semiterminados",
    "35": "Productos terminados",
    "350": "Productos terminados",
    "36": "Subproductos, residuos y materiales recuperados",
    "360": "Subproductos",
    "39": "Deterioro de valor de las existencias",
    "390": "Deterioro de valor de las mercaderías",
    "391": "Deterioro de valor de las materias primas",
    "392": "Deterioro de valor de otros aprovisionamientos",
    "393": "Deterioro de valor de los productos en curso",
    "395": "Deterioro de valor de los productos terminados",
    # ------------------------------------------------------------------ Grupo 4
    "4": "Acreedores y deudores por operaciones comerciales",
    "40": "Proveedores",
    "400": "Proveedores",
    "401": "Proveedores, efectos comerciales a pagar",
    "403": "Proveedores, empresas del grupo",
    "404": "Proveedores, otras partes vinculadas",
    "406": "Envases y embalajes a devolver a proveedores",
    "407": "Anticipos a proveedores",
    "41": "Acreedores varios",
    "410": "Acreedores por prestaciones de servicios",
    "411": "Acreedores, efectos comerciales a pagar",
    "419": "Acreedores por operaciones en común",
    "43": "Clientes",
    "430": "Clientes",
    "431": "Clientes, efectos comerciales a cobrar",
    "432": "Clientes, operaciones de factoring",
    "433": "Clientes, empresas del grupo",
    "434": "Clientes, otras partes vinculadas",
    "436": "Clientes de dudoso cobro",
    "437": "Envases y embalajes a devolver por clientes",
    "438": "Anticipos de clientes",
    "44": "Deudores varios",
    "440": "Deudores",
    "441": "Deudores, efectos comerciales a cobrar",
    "446": "Deudores de dudoso cobro",
    "449": "Deudores por operaciones en común",
    "46": "Personal",
    "460": "Anticipos de remuneraciones",
    "465": "Remuneraciones pendientes de pago",
    "466": "Remuneraciones mediante sistemas de aportación definida pendientes de pago",
    "47": "Administraciones públicas",
    "470": "Hacienda Pública, deudora por diversos conceptos",
    "4700": "Hacienda Pública, deudora por IVA",
    "4708": "Hacienda Pública, deudora por subvenciones concedidas",
    "4709": "Hacienda Pública, deudora por devolución de impuestos",
    "471": "Organismos de la Seguridad Social, deudores",
    "472": "Hacienda Pública, IVA soportado",
    "473": "Hacienda Pública, retenciones y pagos a cuenta",
    "474": "Activos por impuesto diferido",
    "475": "Hacienda Pública, acreedora por conceptos fiscales",
    "4750": "Hacienda Pública, acreedora por IVA",
    "4751": "Hacienda Pública, acreedora por retenciones practicadas",
    "4752": "Hacienda Pública, acreedora por impuesto sobre sociedades",
    "4758": "Hacienda Pública, acreedora por subvenciones a reintegrar",
    "476": "Organismos de la Seguridad Social, acreedores",
    "477": "Hacienda Pública, IVA repercutido",
    "479": "Pasivos por diferencias temporarias imponibles",
    "48": "Ajustes por periodificación",
    "480": "Gastos anticipados",
    "485": "Ingresos anticipados",
    "49": "Deterioro de valor de créditos comerciales y provisiones a corto plazo",
    "490": "Deterioro de valor de créditos por operaciones comerciales",
    "499": "Provisiones por operaciones comerciales",
    # ------------------------------------------------------------------ Grupo 5
    "5": "Cuentas financieras",
    "50": "Empréstitos, deudas con características especiales y otras emisiones análogas a corto plazo",
    "500": "Obligaciones y bonos a corto plazo",
    "502": "Acciones o participaciones a corto plazo consideradas como pasivos financieros",
    "505": "Deudas representadas en otros valores negociables a corto plazo",
    "506": "Intereses a corto plazo de empréstitos y otras emisiones análogas",
    "509": "Valores negociables amortizados",
    "51": "Deudas a corto plazo con partes vinculadas",
    "510": "Deudas a corto plazo con entidades de crédito vinculadas",
    "511": "Proveedores de inmovilizado a corto plazo, partes vinculadas",
    "512": "Acreedores por arrendamiento financiero a corto plazo, partes vinculadas",
    "513": "Otras deudas a corto plazo con partes vinculadas",
    "52": "Deudas a corto plazo por préstamos recibidos y otros conceptos",
    "520": "Deudas a corto plazo con entidades de crédito",
    "5200": "Préstamos a corto plazo de entidades de crédito",
    "5201": "Deudas a corto plazo por crédito dispuesto",
    "5208": "Deudas por efectos descontados",
    "521": "Deudas a corto plazo",
    "522": "Deudas a corto plazo transformables en subvenciones, donaciones y legados",
    "523": "Proveedores de inmovilizado a corto plazo",
    "524": "Acreedores por arrendamiento financiero a corto plazo",
    "525": "Efectos a pagar a corto plazo",
    "526": "Dividendo activo a pagar",
    "527": "Intereses a corto plazo de deudas con entidades de crédito",
    "528": "Intereses a corto plazo de deudas",
    "529": "Provisiones a corto plazo",
    "53": "Inversiones financieras a corto plazo en partes vinculadas",
    "530": "Participaciones a corto plazo en partes vinculadas",
    "532": "Créditos a corto plazo a partes vinculadas",
    "54": "Otras inversiones financieras a corto plazo",
    "540": "Inversiones financieras a corto plazo en instrumentos de patrimonio",
    "541": "Valores representativos de deuda a corto plazo",
    "542": "Créditos a corto plazo",
    "543": "Créditos a corto plazo por enajenación de inmovilizado",
    "544": "Créditos a corto plazo al personal",
    "545": "Dividendo a cobrar",
    "546": "Intereses a corto plazo de valores representativos de deudas",
    "547": "Intereses a corto plazo de créditos",
    "548": "Imposiciones a corto plazo",
    "55": "Otras cuentas no bancarias",
    "550": "Titular de la explotación",
    "551": "Cuenta corriente con socios y administradores",
    "552": "Cuenta corriente con otras personas y entidades vinculadas",
    "555": "Partidas pendientes de aplicación",
    "557": "Dividendo activo a cuenta",
    "558": "Socios por desembolsos exigidos",
    "5580": "Socios por desembolsos exigidos sobre acciones o participaciones ordinarias",
    "56": "Fianzas y depósitos recibidos y constituidos a corto plazo y ajustes por periodificación",
    "560": "Fianzas recibidas a corto plazo",
    "561": "Depósitos recibidos a corto plazo",
    "565": "Fianzas constituidas a corto plazo",
    "566": "Depósitos constituidos a corto plazo",
    "567": "Intereses pagados por anticipado",
    "568": "Intereses cobrados por anticipado",
    "57": "Tesorería",
    "570": "Caja, euros",
    "571": "Caja, moneda extranjera",
    "572": "Bancos e instituciones de crédito c/c vista, euros",
    "573": "Bancos e instituciones de crédito c/c vista, moneda extranjera",
    "574": "Bancos e instituciones de crédito, cuentas de ahorro, euros",
    "576": "Inversiones a corto plazo de gran liquidez",
    "59": "Deterioro del valor de inversiones financieras a corto plazo",
    "598": "Deterioro de valor de créditos a corto plazo",
    # ------------------------------------------------------------------ Grupo 6
    "6": "Compras y gastos",
    "60": "Compras",
    "600": "Compras de mercaderías",
    "601": "Compras de materias primas",
    "602": "Compras de otros aprovisionamientos",
    "606": "Descuentos sobre compras por pronto pago",
    "607": "Trabajos realizados por otras empresas",
    "608": "Devoluciones de compras y operaciones similares",
    "609": "«Rappels» por compras",
    "61": "Variación de existencias",
    "610": "Variación de existencias de mercaderías",
    "611": "Variación de existencias de materias primas",
    "612": "Variación de existencias de otros aprovisionamientos",
    "62": "Servicios exteriores",
    "620": "Gastos en investigación y desarrollo del ejercicio",
    "621": "Arrendamientos y cánones",
    "622": "Reparaciones y conservación",
    "623": "Servicios de profesionales independientes",
    "624": "Transportes",
    "625": "Primas de seguros",
    "626": "Servicios bancarios y similares",
    "627": "Publicidad, propaganda y relaciones públicas",
    "628": "Suministros",
    "629": "Otros servicios",
    "63": "Tributos",
    "630": "Impuesto sobre beneficios",
    "6300": "Impuesto corriente",
    "6301": "Impuesto diferido",
    "631": "Otros tributos",
    "633": "Ajustes negativos en la imposición sobre beneficios",
    "634": "Ajustes negativos en la imposición indirecta",
    "636": "Devolución de impuestos",
    "638": "Ajustes positivos en la imposición sobre beneficios",
    "639": "Ajustes positivos en la imposición indirecta",
    "64": "Gastos de personal",
    "640": "Sueldos y salarios",
    "641": "Indemnizaciones",
    "642": "Seguridad Social a cargo de la empresa",
    "643": "Retribuciones a largo plazo mediante sistemas de aportación definida",
    "649": "Otros gastos sociales",
    "65": "Otros gastos de gestión",
    "650": "Pérdidas de créditos comerciales incobrables",
    "651": "Resultados de operaciones en común",
    "659": "Otras pérdidas en gestión corriente",
    "66": "Gastos financieros",
    "660": "Gastos financieros por actualización de provisiones",
    "661": "Intereses de obligaciones y bonos",
    "662": "Intereses de deudas",
    "663": "Pérdidas por valoración de instrumentos financieros por su valor razonable",
    "665": "Intereses por descuento de efectos y operaciones de «factoring»",
    "666": "Pérdidas en participaciones y valores representativos de deuda",
    "667": "Pérdidas de créditos no comerciales",
    "668": "Diferencias negativas de cambio",
    "669": "Otros gastos financieros",
    "67": "Pérdidas procedentes de activos no corrientes y gastos excepcionales",
    "670": "Pérdidas procedentes del inmovilizado intangible",
    "671": "Pérdidas procedentes del inmovilizado material",
    "672": "Pérdidas procedentes de las inversiones inmobiliarias",
    "673": "Pérdidas procedentes de participaciones a largo plazo en partes vinculadas",
    "675": "Pérdidas por operaciones con obligaciones propias",
    "678": "Gastos excepcionales",
    "68": "Dotaciones para amortizaciones",
    "680": "Amortización del inmovilizado intangible",
    "681": "Amortización del inmovilizado material",
    "682": "Amortización de las inversiones inmobiliarias",
    "69": "Pérdidas por deterioro y otras dotaciones",
    "690": "Pérdidas por deterioro del inmovilizado intangible",
    "691": "Pérdidas por deterioro del inmovilizado material",
    "692": "Pérdidas por deterioro de las inversiones inmobiliarias",
    "693": "Pérdidas por deterioro de existencias",
    "694": "Pérdidas por deterioro de créditos por operaciones comerciales",
    "695": "Dotación a la provisión por operaciones comerciales",
    "696": "Pérdidas por deterioro de participaciones y valores representativos de deuda a largo plazo",
    "697": "Pérdidas por deterioro de créditos a largo plazo",
    "698": "Pérdidas por deterioro de participaciones y valores representativos de deuda a corto plazo",
    "699": "Pérdidas por deterioro de créditos a corto plazo",
    # ------------------------------------------------------------------ Grupo 7
    "7": "Ventas e ingresos",
    "70": "Ventas de mercaderías, de producción propia, de servicios, etc.",
    "700": "Ventas de mercaderías",
    "701": "Ventas de productos terminados",
    "702": "Ventas de productos semiterminados",
    "703": "Ventas de subproductos y residuos",
    "704": "Ventas de envases y embalajes",
    "705": "Prestaciones de servicios",
    "706": "Descuentos sobre ventas por pronto pago",
    "708": "Devoluciones de ventas y operaciones similares",
    "709": "«Rappels» sobre ventas",
    "71": "Variación de existencias",
    "710": "Variación de existencias de productos en curso",
    "712": "Variación de existencias de productos terminados",
    "73": "Trabajos realizados para la empresa",
    "730": "Trabajos realizados para el inmovilizado intangible",
    "731": "Trabajos realizados para el inmovilizado material",
    "74": "Subvenciones, donaciones y legados",
    "740": "Subvenciones, donaciones y legados a la explotación",
    "746": "Subvenciones, donaciones y legados de capital transferidos al resultado del ejercicio",
    "747": "Otras subvenciones, donaciones y legados transferidos al resultado del ejercicio",
    "75": "Otros ingresos de gestión",
    "751": "Resultados de operaciones en común",
    "752": "Ingresos por arrendamientos",
    "753": "Ingresos de propiedad industrial cedida en explotación",
    "754": "Ingresos por comisiones",
    "755": "Ingresos por servicios al personal",
    "759": "Ingresos por servicios diversos",
    "76": "Ingresos financieros",
    "760": "Ingresos de participaciones en instrumentos de patrimonio",
    "761": "Ingresos de valores representativos de deuda",
    "762": "Ingresos de créditos",
    "763": "Beneficios por valoración de instrumentos financieros por su valor razonable",
    "766": "Beneficios en participaciones y valores representativos de deuda",
    "768": "Diferencias positivas de cambio",
    "769": "Otros ingresos financieros",
    "77": "Beneficios procedentes de activos no corrientes e ingresos excepcionales",
    "770": "Beneficios procedentes del inmovilizado intangible",
    "771": "Beneficios procedentes del inmovilizado material",
    "772": "Beneficios procedentes de las inversiones inmobiliarias",
    "773": "Beneficios procedentes de participaciones a largo plazo en partes vinculadas",
    "775": "Beneficios por operaciones con obligaciones propias",
    "778": "Ingresos excepcionales",
    "79": "Excesos y aplicaciones de provisiones y de pérdidas por deterioro",
    "790": "Reversión del deterioro del inmovilizado intangible",
    "791": "Reversión del deterioro del inmovilizado material",
    "792": "Reversión del deterioro de las inversiones inmobiliarias",
    "793": "Reversión del deterioro de existencias",
    "794": "Reversión del deterioro de créditos por operaciones comerciales",
    "795": "Exceso de provisiones",
    "796": "Reversión del deterioro de participaciones y valores representativos de deuda a largo plazo",
    "797": "Reversión del deterioro de créditos a largo plazo",
    "798": "Reversión del deterioro de participaciones y valores representativos de deuda a corto plazo",
    "799": "Reversión del deterioro de créditos a corto plazo",
}

GROUPS = {k: v for k, v in ACCOUNTS.items() if len(k) == 1}

# Explicaciones sencillas para quien no sabe contabilidad (se muestran en el plan de cuentas y en el MCP).
GROUP_HELP = {
    "1": "De dónde sale el dinero a largo plazo: lo que ponen los socios (capital), los beneficios que se guardan "
         "(reservas) y los préstamos a más de un año.",
    "2": "Lo que la empresa tiene para usar muchos años: ordenadores, muebles, coches, programas, locales… y lo que "
         "ya se han «gastado» (amortización).",
    "3": "Lo que tienes en el almacén para vender o fabricar.",
    "4": "Lo que te deben los clientes, lo que debes a proveedores, a Hacienda y a la Seguridad Social.",
    "5": "El dinero del banco y la caja, préstamos a menos de un año y las cuentas con los socios.",
    "6": "Los gastos: compras, alquileres, sueldos, suministros, intereses, impuestos…",
    "7": "Los ingresos: ventas, servicios, subvenciones, intereses cobrados…",
}

# Naturaleza para mostrar el saldo: «D» deudor (activo y gastos) o «A» acreedor (pasivo, patrimonio e ingresos).
CREDIT_NATURE_PREFIXES = ("1", "4", "5", "7", "28", "29", "39", "49", "59")
DEBIT_EXCEPTIONS = ("108", "109", "121", "1030", "1034", "1040", "1044", "407", "43", "44", "460", "470", "471",
                    "472", "473", "474", "480", "53", "54", "550", "551", "552", "555", "557", "558", "565", "566",
                    "567", "57", "190", "192")


def normalize(code) -> str:
    return "".join(ch for ch in str(code or "") if ch.isdigit())


def is_postable(code: str) -> bool:
    return len(code) >= 3


def name_of(code: str, custom: dict[str, str] | None = None) -> str:
    code = normalize(code)
    if custom and code in custom:
        return custom[code]
    if code in ACCOUNTS:
        return ACCOUNTS[code]
    for n in range(len(code) - 1, 2, -1):  # subcuenta: nombre de la cuenta madre
        if code[:n] in ACCOUNTS:
            return ACCOUNTS[code[:n]]
    return ""


def parent_known(code: str) -> str | None:
    """Cuenta del PGC (3 dígitos o más) de la que cuelga una subcuenta."""
    for n in range(len(code), 2, -1):
        if code[:n] in ACCOUNTS and len(code[:n]) >= 3:
            return code[:n]
    return None


def credit_nature(code: str) -> bool:
    if code.startswith(DEBIT_EXCEPTIONS):
        return False
    return code.startswith(CREDIT_NATURE_PREFIXES)


def is_pyg(code: str) -> bool:
    return code[:1] in {"6", "7"}


# ---------------------------------------------------------------------------
# Cuentas anuales de pymes con casillas del modelo 200
# ---------------------------------------------------------------------------
# Cada partida: (clave, casilla del 200 o "", texto, nivel, prefijos de cuentas o fórmula).
# Para el balance, el importe de una partida de activo es el saldo deudor (D − H) de sus cuentas; el de patrimonio
# neto y pasivo, el saldo acreedor (H − D). Las cuentas correctoras (amortización, deterioro…) restan solas.
# Una cuenta se asigna a la partida con el prefijo más largo que la contenga.
DUAL = ("551", "5523", "5524", "5525", "555", "57", "550")  # van a activo o a pasivo según el signo del saldo

BALANCE_ACTIVO = [
    ("ANC", "00101", "A) ACTIVO NO CORRIENTE", 0, "sum:INT,MAT,INM,IGL,IFL,AID"),
    ("INT", "00102", "I. Inmovilizado intangible", 1, ("20", "280", "290")),
    ("MAT", "00111", "II. Inmovilizado material", 1, ("21", "281", "291", "23")),
    ("INM", "00115", "III. Inversiones inmobiliarias", 1, ("22", "282", "292")),
    ("IGL", "00118", "IV. Inversiones en empresas del grupo y asociadas a largo plazo", 1,
     ("2403", "2404", "2413", "2414", "2423", "2424", "2493", "2494", "293", "2943", "2944", "2953", "2954")),
    ("IFL", "00126", "V. Inversiones financieras a largo plazo", 1,
     ("24", "25", "26", "2935", "2936", "2945", "2955", "296", "297", "298")),
    ("AID", "00134", "VI. Activos por impuesto diferido", 1, ("474",)),
    ("AC", "00136", "B) ACTIVO CORRIENTE", 0, "sum:ANV,EXI,DEU,IGC,IFC,PEA,EFE"),
    ("ANV", "00137", "I. Activos no corrientes mantenidos para la venta", 1, ("58", "599")),
    ("EXI", "00138", "II. Existencias", 1, ("30", "31", "32", "33", "34", "35", "36", "39", "407")),
    ("DEU", "00149", "III. Deudores comerciales y otras cuentas a cobrar", 1, "sum:CLI,SDE,ODE"),
    ("CLI", "00150", "1. Clientes por ventas y prestaciones de servicios", 2,
     ("430", "431", "432", "433", "434", "435", "436", "437", "490", "4935")),
    ("SDE", "00158", "2. Accionistas (socios) por desembolsos exigidos", 2, ("5580",)),
    ("ODE", "00159", "3. Otros deudores", 2, ("44", "460", "470", "471", "472", "473", "544")),
    ("IGC", "00160", "IV. Inversiones en empresas del grupo y asociadas a corto plazo", 1,
     ("5303", "5304", "5313", "5314", "5323", "5324", "5333", "5334", "5343", "5344", "5353", "5354", "5393",
      "5394", "5523", "5524", "593", "5943", "5944", "5953", "5954")),
    ("IFC", "00168", "V. Inversiones financieras a corto plazo", 1,
     ("53", "54", "551", "5525", "559", "565", "566", "5935", "5945", "5955", "596", "597", "598", "555")),
    ("PEA", "00176", "VI. Periodificaciones a corto plazo", 1, ("480", "567")),
    ("EFE", "00177", "VII. Efectivo y otros activos líquidos equivalentes", 1, ("57",)),
    ("TA", "00180", "TOTAL ACTIVO (A + B)", 0, "sum:ANC,AC"),
]

BALANCE_PASIVO = [
    ("PN", "00185", "A) PATRIMONIO NETO", 0, "sum:FP,ACV,SUB"),
    ("FP", "00186", "A-1) Fondos propios", 1, "sum:CAP,TIT,PRI,RES,APR,REA,OAS,RDO,DAC,OIP"),
    ("CAP", "00187", "I. Capital", 2, "sum:CES,CNE"),
    ("CES", "00188", "1. Capital escriturado", 3, ("100", "101", "102")),
    ("CNE", "00189", "2. (Capital no exigido)", 3, ("1030", "1040")),
    ("TIT", "", "Titular de la explotación (empresario individual)", 2, ("550",)),
    ("PRI", "00190", "II. Prima de emisión", 2, ("110",)),
    ("RES", "00191", "III. Reservas", 2, ("112", "113", "114", "115", "119")),
    ("APR", "00194", "IV. (Acciones y participaciones en patrimonio propias)", 2, ("108", "109")),
    ("REA", "00195", "V. Resultados de ejercicios anteriores", 2, ("120", "121")),
    ("OAS", "00198", "VI. Otras aportaciones de socios", 2, ("118",)),
    ("RDO", "00199", "VII. Resultado del ejercicio", 2, ("129",)),
    ("DAC", "00200", "VIII. (Dividendo a cuenta)", 2, ("557",)),
    ("OIP", "00201", "IX. Otros instrumentos de patrimonio neto", 2, ("111",)),
    ("ACV", "00202", "A-2) Ajustes por cambios de valor", 1, ("133", "1340", "135", "136", "137")),
    ("SUB", "00209", "A-3) Subvenciones, donaciones y legados recibidos", 1, ("130", "131", "132")),
    ("PNC", "00210", "B) PASIVO NO CORRIENTE", 0, "sum:PRL,DLP,DGL,PID,PEL,DCL"),
    ("PRL", "00211", "I. Provisiones a largo plazo", 1, ("14",)),
    ("DLP", "00216", "II. Deudas a largo plazo", 1, "sum:DEL,DAL,ODL"),
    ("DEL", "00218", "1. Deudas con entidades de crédito", 2, ("1605", "170")),
    ("DAL", "00219", "2. Acreedores por arrendamiento financiero", 2, ("1625", "174")),
    ("ODL", "00222", "3. Otras deudas a largo plazo", 2,
     ("1615", "1635", "16", "171", "172", "173", "175", "176", "177", "178", "179", "18", "19")),
    ("DGL", "00223", "III. Deudas con empresas del grupo y asociadas a largo plazo", 1,
     ("1603", "1604", "1613", "1614", "1623", "1624", "1633", "1634")),
    ("PID", "00224", "IV. Pasivos por impuesto diferido", 1, ("479",)),
    ("PEL", "00225", "V. Periodificaciones a largo plazo", 1, ("181",)),
    ("DCL", "00227", "VI. Deuda con características especiales a largo plazo", 1, ("15",)),
    ("PC", "00228", "C) PASIVO CORRIENTE", 0, "sum:PVV,PRC,DCP,DGC,ACO,PEC,DCC"),
    ("PVV", "00229", "I. Pasivos vinculados con activos no corrientes mantenidos para la venta", 1, ("585", "586",
                                                                                                   "587", "588",
                                                                                                   "589")),
    ("PRC", "00230", "II. Provisiones a corto plazo", 1, ("499", "529")),
    ("DCP", "00231", "III. Deudas a corto plazo", 1, "sum:DEC,DAC2,ODC"),
    ("DEC", "00233", "1. Deudas con entidades de crédito", 2, ("5105", "520", "527")),
    ("DAC2", "00234", "2. Acreedores por arrendamiento financiero", 2, ("5125", "524")),
    ("ODC", "00237", "3. Otras deudas a corto plazo", 2,
     ("1034", "1044", "190", "192", "194", "50", "51", "521", "522", "523", "525", "526", "528", "551", "5525",
      "555", "5565", "5566", "5595", "5598", "560", "561", "569")),
    ("DGC", "00238", "IV. Deudas con empresas del grupo y asociadas a corto plazo", 1,
     ("5103", "5104", "5113", "5114", "5123", "5124", "5133", "5134", "5143", "5144", "5523", "5524", "5563",
      "5564")),
    ("ACO", "00239", "V. Acreedores comerciales y otras cuentas a pagar", 1, "sum:PRO,OAC"),
    ("PRO", "", "1. Proveedores", 2, ("400", "401", "403", "404", "405", "406")),
    ("OAC", "00249", "2. Otros acreedores", 2, ("41", "438", "465", "466", "475", "476", "477")),
    ("PEC", "00250", "VI. Periodificaciones a corto plazo", 1, ("485", "568")),
    ("DCC", "00251", "VII. Deuda con características especiales a corto plazo", 1, ("502", "507")),
    ("TPP", "00252", "TOTAL PATRIMONIO NETO Y PASIVO (A + B + C)", 0, "sum:PN,PNC,PC"),
]

PYG = [
    ("P01", "00255", "1. Importe neto de la cifra de negocios", 1,
     ("700", "701", "702", "703", "704", "705", "706", "708", "709")),
    ("P02", "00258", "2. Variación de existencias de productos terminados y en curso de fabricación", 1,
     ("6930", "71", "7930")),
    ("P03", "00259", "3. Trabajos realizados por la empresa para su activo", 1, ("73",)),
    ("P04", "00260", "4. Aprovisionamientos", 1,
     ("600", "601", "602", "606", "607", "608", "609", "61", "6931", "6932", "6933", "7931", "7932", "7933")),
    ("P05", "00265", "5. Otros ingresos de explotación", 1, ("740", "747", "75")),
    ("P06", "00270", "6. Gastos de personal", 1, ("640", "641", "642", "643", "644", "645", "649", "7950", "7957")),
    ("P07", "00279", "7. Otros gastos de explotación", 1,
     ("62", "631", "634", "636", "639", "65", "694", "695", "794", "7954")),
    ("P08", "00284", "8. Amortización del inmovilizado", 1, ("68",)),
    ("P09", "00285", "9. Imputación de subvenciones de inmovilizado no financiero y otras", 1, ("746",)),
    ("P10", "00286", "10. Excesos de provisiones", 1, ("7951", "7952", "7955", "7956", "795")),
    ("P11", "00287", "11. Deterioro y resultado por enajenaciones del inmovilizado", 1,
     ("670", "671", "672", "690", "691", "692", "770", "771", "772", "790", "791", "792")),
    ("P12", "00294", "12. Diferencia negativa de combinaciones de negocio", 1, ("774",)),
    ("P13", "00295", "13. Otros resultados", 1, ("678", "778")),
    ("REX", "00296", "A) RESULTADO DE EXPLOTACIÓN (1 a 13)", 0,
     "sum:P01,P02,P03,P04,P05,P06,P07,P08,P09,P10,P11,P12,P13"),
    ("P14", "00297", "14. Ingresos financieros", 1, ("760", "761", "762", "767", "769")),
    ("P15", "00305", "15. Gastos financieros", 1, ("660", "661", "662", "664", "665", "669")),
    ("P16", "00309", "16. Variación de valor razonable en instrumentos financieros", 1, ("663", "763")),
    ("P17", "00312", "17. Diferencias de cambio", 1, ("668", "768")),
    ("P18", "00313", "18. Deterioro y resultado por enajenaciones de instrumentos financieros", 1,
     ("666", "667", "673", "675", "696", "697", "698", "699", "766", "773", "775", "796", "797", "798", "799")),
    ("RFI", "00324", "B) RESULTADO FINANCIERO (14 a 18)", 0, "sum:P14,P15,P16,P17,P18"),
    ("RAI", "00325", "C) RESULTADO ANTES DE IMPUESTOS (A + B)", 0, "sum:REX,RFI"),
    ("P19", "00326", "19. Impuestos sobre beneficios", 1, ("630", "633", "638")),
    ("RDO", "00500", "D) RESULTADO DEL EJERCICIO (C + 19)", 0, "sum:RAI,P19"),
]


def _leaf_prefixes(lines) -> list[tuple[str, str]]:
    out = []
    for key, _box, _label, _lvl, spec in lines:
        if isinstance(spec, tuple):
            out += [(p, key) for p in spec]
    return sorted(out, key=lambda t: -len(t[0]))


_ACT_PREFIXES = _leaf_prefixes(BALANCE_ACTIVO)
_PAS_PREFIXES = _leaf_prefixes(BALANCE_PASIVO)
_PYG_PREFIXES = _leaf_prefixes(PYG)


def match(code: str, prefixes) -> str | None:
    for p, key in prefixes:
        if code.startswith(p):
            return key
    return None


def balance_slot(code: str, saldo_deudor) -> tuple[str, str] | None:
    """('A', clave) o ('P', clave) de la partida del balance en la que va una cuenta con ese saldo (D − H)."""
    if is_pyg(code):
        return None
    a = match(code, _ACT_PREFIXES)
    p = match(code, _PAS_PREFIXES)
    if a and p:  # cuenta que puede ir a uno u otro lado
        if code.startswith(DUAL):
            return ("A", a) if saldo_deudor >= 0 else ("P", p)
        # el prefijo más largo decide
        la = max((len(x) for x, k in _ACT_PREFIXES if k == a and code.startswith(x)), default=0)
        lp = max((len(x) for x, k in _PAS_PREFIXES if k == p and code.startswith(x)), default=0)
        return ("A", a) if la >= lp else ("P", p)
    if a:
        if code.startswith(DUAL) and saldo_deudor < 0:
            return ("P", "DEC" if code.startswith("57") else "ODC")
        return ("A", a)
    if p:
        if code.startswith(DUAL) and saldo_deudor > 0 and not code.startswith("550"):
            return ("A", "IFC")
        return ("P", p)
    # Sin partida: por grupo
    g = code[:1]
    if g == "2":
        return ("A", "IFL")
    if g == "3":
        return ("A", "EXI")
    if g in {"4", "5"}:
        return ("A", "ODE") if saldo_deudor >= 0 else ("P", "OAC" if g == "4" else "ODC")
    return ("P", "ODL") if saldo_deudor <= 0 else ("A", "IFL")


def pyg_slot(code: str) -> str:
    key = match(code, _PYG_PREFIXES)
    if key:
        return key
    return "P07" if code.startswith("6") else "P05"
