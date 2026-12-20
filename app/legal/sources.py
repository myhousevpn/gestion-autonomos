"""Repositorio de fuentes oficiales: de dónde sale cada regla, importe, tipo o formato que usa la aplicación.

Cada fuente lleva:

* ``id``: clave estable que el código cita (p. ej. ``"orden-cotizacion-2026"``). Las pantallas muestran
  «Base legal» con las fuentes de su área y los cálculos citan las suyas.
* ``url``: enlace a la publicación oficial (BOE, boletines forales, Sede de la AEAT, Seguridad Social,
  SEPE, Haciendas Forales). Para las normas del BOE se usa el enlace ELI al **texto consolidado**.
* ``usos``: qué toma la aplicación de esa fuente, en palabras sencillas.
* ``consultada``: fecha en que se leyó la fuente para programar o actualizar la regla (``None`` si solo se enlaza).

Si cambia una norma, se actualiza aquí la fuente y la regla que la usa; ``tests/test_fuentes.py`` comprueba que
todas las referencias del código existen en este catálogo.
"""
from __future__ import annotations

from dataclasses import dataclass, field

BOE = "https://www.boe.es/eli/es/"
BOE_ACT = "https://www.boe.es/buscar/act.php?id="
AEAT = "https://sede.agenciatributaria.gob.es/"
AEAT_DEV = "Agencia Tributaria · Portal de desarrolladores"
AEAT_DEV_VF = "https://www.agenciatributaria.es/AEAT.desarrolladores/Desarrolladores/_menu_/Documentacion/Sistemas_Informaticos_de_Facturacion_y_Sistemas_VERI_FACTU/"
AEAT_DEV_VF_FILES = "https://www.agenciatributaria.es/static_files/AEAT_Desarrolladores/EEDD/IVA/VERI-FACTU/"


@dataclass(frozen=True)
class Source:
    id: str
    titulo: str
    organismo: str
    url: str
    usos: str
    areas: tuple[str, ...]
    ambito: str = "Estatal"
    tipo: str = "Norma"  # Norma | Especificación técnica | Manual oficial | Portal oficial | Calendario oficial
    fecha: str = ""  # fecha de la norma o del documento
    consultada: str | None = None
    notas: str = ""
    relacionadas: tuple[str, ...] = field(default_factory=tuple)


AREAS = {
    "facturacion": ("Facturación", "receipt"),
    "verifactu": ("Verifactu (territorio común)", "shield-check"),
    "ticketbai": ("TicketBAI y Batuz (País Vasco)", "qr-code"),
    "navarra": ("Navarra (Hacienda Foral)", "bank"),
    "iva": ("IVA", "percent"),
    "irpf": ("IRPF de la actividad", "person-badge"),
    "retenciones": ("Retenciones e ingresos a cuenta", "scissors"),
    "sociedades": ("Impuesto sobre Sociedades", "building"),
    "contabilidad": ("Contabilidad y libros", "journal-bookmark"),
    "mercantil": ("Registro Mercantil", "bank2"),
    "seguridad_social": ("Seguridad Social (autónomos)", "shield-plus"),
    "laboral": ("Contratos y obligaciones laborales", "person-workspace"),
    "nominas": ("Nóminas y cotización de trabajadores", "cash-stack"),
    "alquileres": ("Alquileres", "buildings"),
    "privacidad": ("Protección de datos", "lock"),
    "efactura": ("Factura electrónica", "envelope-paper"),
    "tramites": ("Trámites y sedes electrónicas", "list-check"),
    "igic": ("IGIC (Canarias)", "brightness-high"),
    "ipsi": ("IPSI (Ceuta y Melilla)", "building"),
    "oss": ("Ventanilla única de la UE (OSS)", "globe-europe-africa"),
    "extranjero": ("Bienes y criptomonedas en el extranjero (720 y 721)", "globe2"),
}

_S = [
    # ------------------------------------------------------------------ facturación e IVA
    Source("ley-iva", "Ley 37/1992, del Impuesto sobre el Valor Añadido", "BOE · Jefatura del Estado",
           BOE + "l/1992/12/28/37/con", "Tipos de IVA, operaciones intracomunitarias, inversión del sujeto pasivo, "
           "exenciones, deducciones y bienes de inversión.", ("iva", "facturacion"), fecha="28/12/1992"),
    Source("reglamento-iva", "Real Decreto 1624/1992, Reglamento del IVA", "BOE · Ministerio de Economía y Hacienda",
           BOE + "rd/1992/12/29/1624/con", "Plazos de autoliquidación (art. 71), libros registro de IVA (art. 62 y ss.).",
           ("iva",), fecha="29/12/1992"),
    Source("reglamento-facturacion", "Real Decreto 1619/2012, Reglamento de facturación", "BOE · Ministerio de Hacienda",
           BOE + "rd/2012/11/30/1619/con", "Contenido obligatorio de las facturas, facturas simplificadas, "
           "rectificativas, numeración por series y plazo de expedición.", ("facturacion",), fecha="30/11/2012"),
    Source("rd-sif", "Real Decreto 1007/2023, requisitos de los sistemas informáticos de facturación (Verifactu)",
           "BOE · Ministerio de Hacienda", BOE + "rd/2023/12/05/1007/con",
           "Registros de facturación encadenados con huella, QR en la factura, declaración responsable del "
           "productor del software y modalidad VERI*FACTU.", ("verifactu", "facturacion"), fecha="05/12/2023"),
    Source("orden-verifactu", "Orden HAC/1177/2024, especificaciones técnicas de Verifactu", "BOE · Ministerio de Hacienda",
           BOE + "o/2024/10/17/hac1177/con", "Formato XML de los registros de alta y anulación, cálculo de la huella "
           "(SHA-256), contenido del QR y servicios web de remisión.", ("verifactu",), tipo="Especificación técnica",
           fecha="17/10/2024"),
    Source("rdl-43-2026", "Real Decreto-ley 43/2026: aplazamiento de Verifactu y medidas para autónomos",
           "BOE · Jefatura del Estado", BOE + "rdl/2026/11/24/43",
           "Nueva fecha de uso obligatorio de sistemas Verifactu: 6 de octubre de 2028 (modifica la DF 4.ª del "
           "RD 1007/2023). Medidas tributarias para autónomos desde 2027 (pago fraccionado del 130).",
           ("verifactu", "irpf"), fecha="24/11/2026 (BOE 25/11/2026)", consultada="16/12/2026"),
    Source("aeat-verifactu", "Sede AEAT · Sistemas Informáticos de Facturación y VERI*FACTU", "Agencia Tributaria",
           AEAT + "Sede/iva/sistemas-informaticos-facturacion-verifactu.html",
           "Servicios de envío, entorno de pruebas, validaciones y preguntas frecuentes.", ("verifactu",),
           tipo="Portal oficial", consultada="16/12/2026"),
    Source("aeat-verifactu-validaciones", "VERI*FACTU: validaciones y errores (v1.2.2)",
           AEAT_DEV,
           AEAT_DEV_VF + "Validaciones_y_errores/Validaciones_y_errores.html",
           "Reglas que comprueba la AEAT y que la app aplica antes de emitir: claves de régimen por impuesto, "
           "calificación y exenciones, identificación del destinatario, fechas, recargo de equivalencia, "
           "subsanación y anulación (anexo 6) y códigos de error de la respuesta.", ("verifactu",),
           tipo="Especificación técnica", consultada="20/12/2026"),
    Source("aeat-verifactu-esquemas", "VERI*FACTU: esquemas XSD y diseño de registro",
           AEAT_DEV,
           AEAT_DEV_VF + "Esquemas_de_los_servicios_web/Esquemas_de_los_servicios_web.html",
           "SuministroLR, SuministroInformacion y RespuestaSuministro: estructura del envío y de la respuesta. Los "
           "tests validan contra ellos todos los registros que genera la app.", ("verifactu",),
           tipo="Especificación técnica", consultada="20/12/2026"),
    Source("aeat-verifactu-servicio-web", "VERI*FACTU: descripción del servicio web",
           AEAT_DEV,
           AEAT_DEV_VF_FILES + "Veri-Factu_Descripcion_SWeb.pdf",
           "Endpoints, control de flujo (TiempoEsperaEnvio, 1.000 registros), errores SOAP, duplicados y remisión por "
           "incidencia.", ("verifactu",), tipo="Especificación técnica", consultada="20/12/2026"),
    Source("aeat-verifactu-huella", "VERI*FACTU: especificaciones de la huella de los registros",
           AEAT_DEV,
           AEAT_DEV_VF_FILES + "Veri-Factu_especificaciones_huella_hash_registros.pdf",
           "Cadena y cálculo SHA-256 de la huella de altas y anulaciones, con los ejemplos oficiales que usan los "
           "tests.", ("verifactu",), tipo="Especificación técnica", consultada="20/12/2026"),
    Source("aeat-verifactu-qr", "VERI*FACTU: especificaciones técnicas del código QR de la factura",
           AEAT_DEV,
           AEAT_DEV_VF_FILES + "DetalleEspecificacTecnCodigoQRfactura.pdf",
           "URL de cotejo, nivel de corrección M, tamaño (30-40 mm), margen y textos «QR tributario:» y "
           "«VERI*FACTU» en la factura.", ("verifactu",), tipo="Especificación técnica", consultada="20/12/2026"),
    Source("aeat-verifactu-faq-dev", "VERI*FACTU: preguntas frecuentes para desarrolladores",
           AEAT_DEV,
           AEAT_DEV_VF_FILES + "FAQs-Desarrolladores.pdf",
           "Criterios de la AEAT sobre claves de régimen en operaciones con otros territorios (FAQ 22-24), REPEP, "
           "número de instalación y otros casos prácticos.", ("verifactu",), tipo="Especificación técnica",
           consultada="20/12/2026"),
    Source("ley-crea-crece", "Ley 18/2022, de creación y crecimiento de empresas (factura electrónica B2B)",
           "BOE · Jefatura del Estado", BOE + "l/2022/09/28/18/con",
           "Obligación futura de factura electrónica entre empresarios (art. 12).", ("efactura",), fecha="28/09/2022"),
    Source("rd-238-2026", "Real Decreto 238/2026, sistema de facturación electrónica obligatoria entre empresarios",
           "BOE · Ministerio de Hacienda", BOE_ACT + "BOE-A-2026-7295",
           "Calendario diferido de la factura electrónica B2B, contado desde la orden de la solución pública.",
           ("efactura",), fecha="25/03/2026 (BOE 31/03/2026)", consultada="16/12/2026"),

    # ------------------------------------------------------------------ IRPF y retenciones
    Source("ley-irpf", "Ley 35/2006, del Impuesto sobre la Renta de las Personas Físicas", "BOE · Jefatura del Estado",
           BOE + "l/2006/11/28/35/con", "Rendimientos de actividades (art. 27-32), del trabajo (art. 17-20, "
           "reducción del art. 20), mínimos personales y familiares (art. 56-61), escala, rentas exentas "
           "(indemnizaciones por despido, art. 7.e) y rendimientos del capital inmobiliario (art. 22-23).",
           ("irpf", "retenciones", "nominas", "alquileres"), fecha="28/11/2006"),
    Source("reglamento-irpf", "Real Decreto 439/2007, Reglamento del IRPF", "BOE · Ministerio de Economía y Hacienda",
           BOE + "rd/2007/03/30/439/con", "Pagos fraccionados (art. 109-112: 20 % del 130, 2 % de minoración), "
           "procedimiento general de retención sobre rendimientos del trabajo (art. 80-89: límites excluyentes "
           "del art. 81, límite del 43 % y tipo mínimo del 2 % del art. 86, regularización del art. 87), tipos "
           "de retención de profesionales (15 % / 7 %) y arrendamientos (19 %), y certificado de retenciones (art. 108).",
           ("irpf", "retenciones", "nominas"), fecha="30/03/2007"),
    Source("algoritmo-retenciones-2026", "Algoritmo de cálculo del tipo de retención del IRPF 2026 (versión 10/09/2026)",
           "Agencia Tributaria", AEAT + "static_files/Sede/Programas_ayuda/Retenciones/2026/"
           "Algoritmo%20Retenciones-2026_10sept.pdf",
           "Paso a paso oficial que la app reproduce: gastos deducibles (2.000 €), reducción por rendimientos "
           "del trabajo (7.302 € hasta 14.852 €), mínimos (5.550 €, descendientes 2.400/2.700/4.000/4.500 €, "
           "menores de 3 años 2.800 €), escala de retenciones, límites excluyentes, límite del 43 %, "
           "truncado del tipo a dos decimales.", ("nominas", "retenciones"), tipo="Especificación técnica",
           fecha="10/09/2026", consultada="16/12/2026"),
    Source("algoritmo-retenciones-2027", "Algoritmo de cálculo del tipo de retención del IRPF 2027", "Agencia Tributaria",
           AEAT + "static_files/Sede/Programas_ayuda/Retenciones/2027/ALGORITMO_2027.pdf",
           "Para las nóminas desde enero de 2027: reducción de la cuota por perceptores del SMI (REDUSMI: "
           "1.033,58 € hasta 18.004 € de retribución, que baja 0,20 € por euro hasta 23.171,89 €), restada antes "
           "del límite del 43 %.", ("nominas", "retenciones"), tipo="Especificación técnica", fecha="18/11/2026",
           consultada="16/12/2026", relacionadas=("rdl-38-2026",)),
    Source("rdl-38-2026", "Real Decreto-ley 38/2026: medidas para que el SMI de 2027 no tribute", "BOE · Jefatura del Estado",
           BOE + "rdl/2026/11/17/38", "Nueva reducción en la retención de los perceptores del SMI (art. 85.3 RIRPF).",
           ("nominas", "retenciones"), fecha="17/11/2026", consultada="16/12/2026"),
    Source("cuadro-retenciones-2026", "Cuadro de tipos de retención del IRPF 2026", "Agencia Tributaria",
           AEAT + "static_files/Sede/Programas_ayuda/Retenciones/2026/CUADRO_TIPOS_RETENCION_IRPF_2026.pdf",
           "Tipos por clase de renta y claves del modelo 190 (A trabajo, G profesionales).", ("retenciones",),
           tipo="Manual oficial", fecha="2026", consultada="16/12/2026"),
    Source("modelo-145", "Modelo 145: comunicación de datos del perceptor al pagador", "Agencia Tributaria",
           AEAT + "Sede/procedimientoini/G603.shtml",
           "Datos personales y familiares que el trabajador entrega a la empresa para calcular su retención.",
           ("nominas", "retenciones"), tipo="Portal oficial"),
    Source("calculadora-retenciones", "Servicio de cálculo de retenciones (AEAT)", "Agencia Tributaria",
           AEAT + "Sede/irpf/retenciones-ingresos-cuenta-pagos-fraccionados.html",
           "Contraste de los tipos de retención que calcula la app.", ("nominas", "retenciones"), tipo="Portal oficial"),

    # ------------------------------------------------------------------ sociedades, contabilidad y mercantil
    Source("ley-is", "Ley 27/2014, del Impuesto sobre Sociedades", "BOE · Jefatura del Estado", BOE + "l/2014/11/27/27/con",
           "Tipos (general, microempresas y entidades de nueva creación), amortizaciones (tabla del art. 12), "
           "gastos no deducibles (art. 15), pagos fraccionados (art. 40), retenciones del capital mobiliario.",
           ("sociedades",), fecha="27/11/2014"),
    Source("pgc-pymes", "Real Decreto 1515/2007, Plan General de Contabilidad de Pymes", "BOE · Ministerio de Economía y Hacienda",
           BOE + "rd/2007/11/16/1515/con", "Cuadro de cuentas, definiciones y relaciones contables, modelos de balance "
           "y de pérdidas y ganancias.", ("contabilidad",), fecha="16/11/2007"),
    Source("codigo-comercio", "Código de Comercio (art. 25 a 49: contabilidad de los empresarios)", "BOE",
           BOE_ACT + "BOE-A-1885-6627", "Libro diario y de inventarios y cuentas anuales, legalización y "
           "conservación durante 6 años (art. 30).", ("contabilidad", "mercantil"), fecha="22/08/1885"),
    Source("ley-sociedades-capital", "Real Decreto Legislativo 1/2010, Ley de Sociedades de Capital", "BOE",
           BOE + "rdlg/2010/07/02/1/con", "Formulación (3 meses), aprobación (6 meses) y depósito de las cuentas "
           "anuales (1 mes desde la aprobación).", ("mercantil",), fecha="02/07/2010"),
    Source("registradores", "Colegio de Registradores · depósito de cuentas y legalización de libros (D2 / Legalia 2)",
           "Colegio de Registradores de España", "https://www.registradores.org/",
           "Programas oficiales para depositar las cuentas anuales y legalizar los libros.", ("mercantil", "tramites"),
           tipo="Portal oficial"),
    Source("lgt", "Ley 58/2003, General Tributaria", "BOE · Jefatura del Estado", BOE + "l/2003/12/17/58/con",
           "Prescripción (4 años, art. 66), obligación de conservar justificantes, recargos por presentación "
           "fuera de plazo (art. 27) e infracciones del art. 201 bis (software de facturación).",
           ("facturacion", "verifactu", "irpf", "iva"), fecha="17/12/2003"),

    # ------------------------------------------------------------------ Seguridad Social y laboral
    Source("lgss", "Real Decreto Legislativo 8/2015, Ley General de la Seguridad Social", "BOE",
           BOE + "rdlg/2015/10/30/8/con", "Bases y tipos de cotización del Régimen General (art. 19 y 147), "
           "mecanismo de equidad intergeneracional (DT 43.ª), cotización adicional de solidaridad (DT 42.ª), "
           "tarifa de accidentes de trabajo (DA 61.ª), RETA y cotización por ingresos reales; incapacidad "
           "temporal (art. 169-176: prestación del 60 % desde el 4.º día y del 75 % desde el 21.º en contingencias "
           "comunes, 75 % desde el día siguiente a la baja en las profesionales, y pago a cargo de la empresa de los "
           "días 4 a 15; art. 102 sobre el pago delegado) y exención de cotización de las indemnizaciones (art. 147.2).",
           ("seguridad_social", "nominas"), fecha="30/10/2015"),
    Source("orden-cotizacion-2026", "Orden PJC/297/2026, de cotización a la Seguridad Social para 2026", "BOE",
           BOE_ACT + "BOE-A-2026-7296", "Base máxima 5.101,20 €/mes; bases mínimas por grupo (grupo 1: 1.989,30 €, "
           "grupo 2: 1.649,70 €, grupo 3: 1.435,20 €, grupos 4-7: 1.424,40 €, grupos 8-11: 47,48 €/día); "
           "contingencias comunes 23,60 % + 4,70 %; desempleo 5,50 % + 1,55 % (indefinidos) o 6,70 % + 1,60 % "
           "(temporales); FOGASA 0,20 %; formación profesional 0,60 % + 0,10 %; MEI 0,75 % + 0,15 %; horas "
           "extra por fuerza mayor 12 % + 2 %; solidaridad 1,15 %/1,25 %/1,46 %; cotización adicional de 33,62 € "
           "en contratos de 30 días o menos; bases mínimas por hora a tiempo parcial.",
           ("nominas", "seguridad_social"), fecha="30/03/2026 (BOE 31/03/2026)", consultada="16/12/2026"),
    Source("rdl-3-2026", "Real Decreto-ley 3/2026: referencias de cotización para 2026", "BOE · Jefatura del Estado",
           BOE_ACT + "BOE-A-2026-2548", "Bases mínimas ligadas al SMI + 1/6, tope máximo, MEI y solidaridad "
           "hasta la Ley de Presupuestos.", ("nominas", "seguridad_social"), fecha="03/02/2026", consultada="16/12/2026"),
    Source("smi-2026", "Real Decreto 126/2026, salario mínimo interprofesional 2026", "BOE · Ministerio de Trabajo",
           BOE_ACT + "BOE-A-2026-3815", "SMI 2026: 40,70 €/día o 1.221 €/mes (17.094 €/año).", ("nominas", "laboral"),
           fecha="18/02/2026", consultada="16/12/2026"),
    Source("smi-2027", "Real Decreto 1013/2026, salario mínimo interprofesional 2027", "BOE · Ministerio de Trabajo",
           BOE_ACT + "BOE-A-2026-24189", "SMI 2027: 42,87 €/día o 1.286 €/mes (18.004 €/año), desde el 1/1/2027.",
           ("nominas", "laboral"), fecha="18/11/2026", consultada="16/12/2026"),
    Source("reglamento-cotizacion", "Real Decreto 2064/1995, Reglamento de cotización y liquidación", "BOE",
           BOE + "rd/1995/12/22/2064/con", "Cómputo de la base (prorrata de pagas extra, art. 23), conceptos que "
           "no cotizan y plazo de ingreso de las cuotas (mes siguiente).", ("nominas",), fecha="22/12/1995"),
    Source("estatuto-trabajadores", "Real Decreto Legislativo 2/2015, Estatuto de los Trabajadores", "BOE",
           BOE + "rdlg/2015/10/23/2/con", "Forma y contenido del contrato (art. 8), período de prueba (art. 14), "
           "contratos de duración determinada (art. 15) y formativos (art. 11), salario y pagas extra (art. 26-31), "
           "recibo de salarios (art. 29), jornada y registro de jornada (art. 34), vacaciones mínimas de 30 días "
           "(art. 38), extinción e indemnizaciones (art. 49, 53 y 56).", ("laboral", "nominas"), fecha="23/10/2015"),
    Source("reforma-laboral-2021", "Real Decreto-ley 32/2021, reforma laboral", "BOE · Jefatura del Estado",
           BOE + "rdl/2021/12/28/32/con", "Modalidades vigentes: indefinido, fijo discontinuo, circunstancias de la "
           "producción, sustitución y contratos formativos; cotización adicional de contratos cortos.",
           ("laboral",), fecha="28/12/2021"),
    Source("recibo-salarios", "Orden ESS/2098/2014, modelo de recibo individual de salarios", "BOE",
           BOE + "o/2014/11/06/ess2098/con", "Estructura de la nómina que genera la app: devengos, deducciones, "
           "bases de cotización y aportación de la empresa.", ("nominas",), fecha="06/11/2014"),
    Source("registro-jornada", "Real Decreto-ley 8/2019 (registro diario de jornada, art. 34.9 ET)", "BOE",
           BOE + "rdl/2019/03/08/8/con", "Registro diario con hora de inicio y fin, conservado 4 años y a "
           "disposición del trabajador y de la Inspección.", ("laboral",), fecha="08/03/2019"),
    Source("prevencion-riesgos", "Ley 31/1995, de Prevención de Riesgos Laborales", "BOE", BOE + "l/1995/11/08/31/con",
           "Evaluación de riesgos y organización de la prevención antes de contratar.", ("laboral",), fecha="08/11/1995"),
    Source("afiliacion", "Real Decreto 84/1996, Reglamento de inscripción de empresas, afiliación, altas y bajas", "BOE",
           BOE + "rd/1996/01/26/84/con", "Inscripción de la empresa (código de cuenta de cotización), alta del "
           "trabajador antes de empezar y baja en 3 días.", ("laboral",), fecha="26/01/1996"),
    Source("tarifa-atep", "Tarifa de primas por accidentes de trabajo y enfermedades profesionales (DA 61.ª LGSS)",
           "Seguridad Social", BOE + "rdlg/2015/10/30/8/con",
           "Tipo de AT/EP según actividad (CNAE) u ocupación; personal exclusivo de oficina: 1,50 % (0,80 % IT + "
           "0,70 % IMS).", ("nominas",), tipo="Portal oficial", consultada="16/12/2026", relacionadas=("lgss",)),
    Source("sistema-red", "Sistema RED de la Seguridad Social", "Tesorería General de la Seguridad Social",
           "https://sede.seg-social.gob.es/wps/portal/sede/sede/EmpresasyProfesionales/red", "Altas, bajas y liquidación "
           "mensual de cuotas (RLC/RNT) de la empresa.", ("nominas", "laboral", "tramites"), tipo="Portal oficial"),
    Source("importass", "Import@ss: portal de la Tesorería General de la Seguridad Social", "TGSS",
           "https://portal.seg-social.gob.es/wps/portal/importass/importass", "Alta de autónomos y de empleados del "
           "hogar, cuotas y certificados.", ("seguridad_social", "tramites"), tipo="Portal oficial"),
    Source("contrata", "Contrat@: comunicación de contratos al SEPE", "Servicio Público de Empleo Estatal",
           "https://www.sepe.es/HomeSepe/empresas/comunica-contratacion.html",
           "Comunicar el contenido del contrato en los 10 días siguientes a firmarlo.", ("laboral", "tramites"),
           tipo="Portal oficial"),
    Source("sepe-modelos-contrato", "Contratos de trabajo: modalidades, claves y modelos (SEPE, sección Empresas)", "Servicio Público de Empleo Estatal",
           "https://www.sepe.es/HomeSepe/empresas.html",
           "Modelos oficiales y claves de contrato (100, 200, 300, 402, 410, 420, 421…).", ("laboral",),
           tipo="Portal oficial"),
    Source("certifica2", "Certific@2: certificado de empresa para el SEPE (sección Empresas)", "Servicio Público de Empleo Estatal",
           "https://www.sepe.es/HomeSepe/empresas.html",
           "Envío del certificado de empresa al terminar un contrato.", ("laboral", "tramites"), tipo="Portal oficial"),
    Source("leta", "Ley 20/2007, del Estatuto del Trabajo Autónomo", "BOE", BOE + "l/2007/07/11/20/con",
           "Encuadramiento en el RETA, tarifa plana y protección del autónomo.", ("seguridad_social",), fecha="11/07/2007"),
    Source("rdl-13-2022", "Real Decreto-ley 13/2022, cotización de autónomos por ingresos reales", "BOE",
           BOE + "rdl/2022/07/26/13/con", "Tramos de rendimientos, bases mínimas y máximas y regularización anual "
           "del RETA.", ("seguridad_social",), fecha="26/07/2022"),

    # ------------------------------------------------------------------ alquileres y privacidad
    Source("lau", "Ley 29/1994, de Arrendamientos Urbanos", "BOE", BOE + "l/1994/11/24/29/con",
           "Distinción entre alquiler de vivienda y de uso distinto.", ("alquileres",), fecha="24/11/1994"),
    Source("rgpd", "Reglamento (UE) 2016/679 (RGPD)", "Diario Oficial de la UE", "https://eur-lex.europa.eu/eli/reg/2016/679/oj",
           "Derecho de acceso y portabilidad (exportar todos tus datos), seguridad del tratamiento.", ("privacidad",),
           fecha="27/04/2016"),
    Source("lopdgdd", "Ley Orgánica 3/2018, de Protección de Datos Personales", "BOE", BOE + "lo/2018/12/05/3/con",
           "Información a los trabajadores y deber de confidencialidad en los contratos.", ("privacidad", "laboral"),
           fecha="05/12/2018"),

    # ------------------------------------------------------------------ País Vasco: TicketBAI y Batuz
    Source("ticketbai-programa", "Programa TicketBAI (Gobierno Vasco y Diputaciones Forales)", "Gobierno Vasco",
           "https://www.euskadi.eus/ticketbai", "Qué es TicketBAI, a quién obliga y acceso a los registros de "
           "software de las tres Haciendas Forales.", ("ticketbai",), ambito="País Vasco", tipo="Portal oficial",
           consultada="16/12/2026"),
    Source("ticketbai-especificaciones", "TicketBAI: especificaciones técnicas y funcionales (v1.1)", "Gobierno Vasco",
           "https://www.euskadi.eus/contenidos/informacion/ticketbai/es_14815/adjuntos/2020.851_TicketBAI_Especificaciones_v_1_1.pdf",
           "Estructura del fichero TicketBAI (cabecera, sujetos, factura, huella), encadenamiento con la firma "
           "de la factura anterior y datos del software.", ("ticketbai",), ambito="País Vasco",
           tipo="Especificación técnica", consultada="16/12/2026"),
    Source("ticketbai-codigo-qr", "Anexo V: código TicketBAI y código QR", "Diputación Foral de Álava",
           "https://web.araba.eus/documents/d/araba/anexo-v-1-pdf", "Identificador TBAI de 39 caracteres "
           "(NIF, fecha, 13 primeros caracteres de la firma y CRC-8 de polinomio 0x07), QR con id, s, nf, i y cr, "
           "tamaño de 30 a 40 mm y nivel de corrección M.", ("ticketbai",), ambito="Álava",
           tipo="Especificación técnica", consultada="16/12/2026"),
    Source("ticketbai-firma-araba", "Política de firma TicketBAI de Álava", "Diputación Foral de Álava",
           "https://ticketbai.araba.eus/tbai/sinadura/", "Firma XAdES-EPES de los ficheros y política aplicable.",
           ("ticketbai",), ambito="Álava", tipo="Especificación técnica"),
    Source("ticketbai-firma-gipuzkoa", "Política de firma TicketBAI de Gipuzkoa", "Diputación Foral de Gipuzkoa",
           "https://www.gipuzkoa.eus/ticketbai/sinadura", "Firma XAdES (ETSI EN 319 132-1) con la política de "
           "Gipuzkoa.", ("ticketbai",), ambito="Gipuzkoa", tipo="Especificación técnica", consultada="16/12/2026"),
    Source("ticketbai-envio-gipuzkoa", "Anexo IV: envío de los ficheros TicketBAI (Gipuzkoa)", "Diputación Foral de Gipuzkoa",
           "https://www.gipuzkoa.eus/documents/2456431/13761128/Anexo+IV.pdf/79d4cafc-eeaf-0b73-d4a9-3eb70c68034a",
           "Servicio REST de alta y anulación y su respuesta.", ("ticketbai",), ambito="Gipuzkoa",
           tipo="Especificación técnica", consultada="16/12/2026"),
    Source("batuz", "Batuz: TicketBAI y Libro Registro de Operaciones Económicas (Bizkaia)", "Diputación Foral de Bizkaia",
           "https://www.batuz.eus/", "En Bizkaia las facturas TicketBAI se envían dentro del LROE: modelo 140 "
           "(personas físicas) y modelo 240 (entidades).", ("ticketbai",), ambito="Bizkaia", tipo="Portal oficial",
           consultada="16/12/2026"),
    Source("bizkaia-modelos", "Hacienda de Bizkaia · presentación de declaraciones y modelos", "Diputación Foral de Bizkaia",
           "https://www.bizkaia.eus/es/tramites-tributarios-profesional/presentacion-declaraciones-y-modelos-tributarios",
           "Modelos 140/240 (LROE), 110 y 115 (retenciones), 303 (IVA), 130 (pago fraccionado).", ("ticketbai",),
           ambito="Bizkaia", tipo="Portal oficial", consultada="16/12/2026"),
    Source("bizkaia-calendario-2026", "Calendario fiscal 2026 de Bizkaia", "Diputación Foral de Bizkaia",
           "https://www.bizkaia.eus/documents/d/guest/calendario-fiscal-2026", "Plazos 1-25 del mes siguiente "
           "(IVA, retenciones, pago fraccionado) y LROE trimestral.", ("ticketbai",), ambito="Bizkaia",
           tipo="Calendario oficial", consultada="16/12/2026"),
    Source("araba-cuestiones-2026", "Hacienda Foral de Álava · cuestiones generales 2026", "Diputación Foral de Álava",
           "https://web.araba.eus/documents/d/araba/a_cuestiones-generales_2026_es-pdf",
           "Modelos que se presentan por internet en Álava (110, 115A, 130, 303…).", ("ticketbai",), ambito="Álava",
           tipo="Manual oficial", consultada="16/12/2026"),
    Source("gipuzkoa-303-2027", "Orden Foral 418/2026 de Gipuzkoa: nuevo modelo 303 de IVA", "Diputación Foral de Gipuzkoa",
           "https://www.gipuzkoa.eus/es/web/ogasuna", "Desde enero de 2027 Gipuzkoa usa el modelo 303 (sustituye a "
           "los modelos 300, 310, 370, 320 y 330).", ("ticketbai", "iva"), ambito="Gipuzkoa", fecha="24/11/2026",
           consultada="16/12/2026"),
    Source("euskadi-retenciones-2026", "Circular 1/2026 de la Dirección de Administración Tributaria: pagos a cuenta "
           "del IRPF en las tres Diputaciones Forales", "Gobierno Vasco",
           "https://www.euskadi.eus/contenidos/informacion/documentos_dat/es_14815/adjuntos/CIRCULAR-1-2026-cas.pdf",
           "Tablas de retención de los rendimientos del trabajo de Álava, Bizkaia y Gipuzkoa para 2026 (distintas "
           "de las estatales).", ("ticketbai", "nominas", "retenciones"), ambito="País Vasco", tipo="Manual oficial",
           fecha="07/01/2026", consultada="16/12/2026"),

    # ------------------------------------------------------------------ Navarra
    Source("hacienda-navarra", "Hacienda Foral de Navarra", "Gobierno de Navarra", "https://hacienda.navarra.es/",
           "Sede para presentar F69 (IVA), 130, retenciones, Renta y Sociedades (S90) en Navarra.", ("navarra",),
           ambito="Navarra", tipo="Portal oficial"),
    Source("navarra-f69", "Orden Foral 280/2006: modelo F-69 de IVA trimestral", "Gobierno de Navarra",
           "https://noticias.juridicas.com/base_datos/CCAA/na-o280-2006-eha.html",
           "En Navarra el IVA trimestral se declara en el modelo F69 en los 20 primeros días naturales del mes "
           "siguiente.", ("navarra", "iva"), ambito="Navarra", fecha="15/09/2006", consultada="16/12/2026"),
    Source("navarra-130", "Orden Foral 40/2009 (modificada por la OF 23/2026): modelo 130 de Navarra", "Gobierno de Navarra",
           "https://bon.navarra.es/", "Pago fraccionado del IRPF de Navarra, solo por vía electrónica.", ("navarra",),
           ambito="Navarra", fecha="18/03/2009 · 11/03/2026", consultada="16/12/2026"),
    Source("naticket", "NaTicket: futuro sistema de control de la facturación de Navarra", "Hacienda Foral de Navarra",
           "https://hacienda.navarra.es/", "Anunciado en el Plan de Lucha contra el Fraude 2025-2027. A 16/12/2026 no "
           "hay decreto foral, especificación técnica ni fecha de obligatoriedad publicados: la app conserva un "
           "registro encadenado interno de cada factura y se adaptará cuando se publique.", ("navarra",),
           ambito="Navarra", tipo="Portal oficial", consultada="16/12/2026"),
    Source("navarra-sociedades", "Impuesto sobre Sociedades en Navarra (modelo S90)", "Agencia Tributaria · información foral",
           AEAT + "Sede/impuesto-sobre-sociedades/campana-sociedades/informacion-sobre-haciendas-forales/navarra.html",
           "Modelo S90 y plazo del día 1 del quinto mes al 25 del séptimo mes tras el cierre.", ("navarra", "sociedades"),
           ambito="Navarra", tipo="Portal oficial", consultada="16/12/2026"),

    # ------------------------------------------------------------------ trámites
    Source("sede-aeat", "Sede electrónica de la Agencia Tributaria", "Agencia Tributaria", AEAT,
           "Presentación de todos los modelos estatales, censo (036), certificados y notificaciones.",
           ("tramites",), tipo="Portal oficial"),
    Source("fnmt", "FNMT-RCM: certificados de persona física y de representante", "Fábrica Nacional de Moneda y Timbre",
           "https://www.sede.fnmt.gob.es/certificados", "Certificado electrónico para firmar y presentar.",
           ("tramites",), tipo="Portal oficial"),
    Source("dehu", "Dirección Electrónica Habilitada única (DEHú)", "Administración General del Estado",
           "https://dehu.redsara.es/", "Notificaciones electrónicas obligatorias para sociedades.", ("tramites",),
           tipo="Portal oficial"),
    # ------------------------------------------------------------------ IGIC (Canarias)
    Source("ley-igic", "Ley 20/1991, de modificación de los aspectos fiscales del Régimen Económico Fiscal de Canarias",
           "BOE · Jefatura del Estado", BOE + "l/1991/06/07/20/con",
           "Hecho imponible, sujetos pasivos, deducciones del IGIC y exención de las exportaciones (art. 11).",
           ("igic",), fecha="07/06/1991", consultada="17/12/2026"),
    Source("igic-texto-refundido", "Decreto Legislativo 1/2025, texto refundido del IGIC y del AIEM",
           "BOC · Gobierno de Canarias", BOE_ACT + "BOC-j-2025-90249",
           "Tipos del IGIC: general 7 % (art. 32.1), cero (art. 33), 1 % (art. 33 bis), superreducido 3 % (art. 34), "
           "reducido 5 % (art. 35), incrementados 15 % (art. 36) y 9,5 % (arts. 39-41) y especial 20 % (art. 37); "
           "régimen especial del pequeño empresario o profesional (arts. 89-91).", ("igic",), ambito="Canarias",
           fecha="13/10/2025 (BOC n.º 207, de 20/10/2025)", consultada="17/12/2026"),
    Source("atc-modelo-420", "Modelo 420. IGIC, régimen general, autoliquidación trimestral",
           "Agencia Tributaria Canaria", "https://www3.gobiernodecanarias.org/tributos/atc/w/modelo-420",
           "Quién lo presenta, plazos (1-20 de abril, julio y octubre; enero completo; domiciliación los 15 primeros "
           "días, 20 en enero) y presentación telemática obligatoria con el programa de ayuda.", ("igic",),
           ambito="Canarias", tipo="Portal oficial", consultada="17/12/2026",
           notas="Normativa citada por la ATC: Decreto 268/2011 (Reglamento de gestión de los tributos derivados del "
                 "REF), Orden de 28 de mayo de 2015 (domiciliación y plazos) y Resoluciones de 15/01/2020 y "
                 "22/03/2024."),
    Source("atc-modelo-425", "Modelo 425. IGIC, declaración-resumen anual", "Agencia Tributaria Canaria",
           "https://www3.gobiernodecanarias.org/tributos/atc/w/modelo-425",
           "Obligados (régimen general y pequeño empresario) y plazo: enero, junto con el último 420.", ("igic",),
           ambito="Canarias", tipo="Portal oficial", consultada="17/12/2026"),
    Source("atc-repep", "Régimen especial del pequeño empresario o profesional (REPEP) del IGIC",
           "Agencia Tributaria Canaria",
           "https://www3.gobiernodecanarias.org/tributos/atc/w/regimen-especial-peque%C3%B1o-empresario-o-profesional-"
           "repep?ida=116355332&prnt=",
           "Límite de 50.000 € de volumen de operaciones del año anterior (desde 2026), facturas sin IGIC con la "
           "mención «Exención franquicia fiscal», sin 420 y con el 425 en enero; inclusión y renuncia con el 400.",
           ("igic",), ambito="Canarias", tipo="Portal oficial", consultada="17/12/2026"),
    # ------------------------------------------------------------------ IPSI (Ceuta y Melilla)
    Source("ley-ipsi", "Ley 8/1991, del Impuesto sobre la Producción, los Servicios y la Importación en Ceuta y Melilla",
           "BOE · Jefatura del Estado", BOE + "l/1991/03/25/8/con",
           "Hecho imponible, tipos entre el 0,5 % y el 10 % que fija cada ordenanza (art. 18), cuotas soportadas en "
           "servicios no deducibles (art. 20.3) y exención de las exportaciones (art. 8).", ("ipsi",),
           fecha="25/03/1991", consultada="17/12/2026"),
    Source("ipsi-ceuta-ordenanza", "Ordenanza fiscal del IPSI de Ceuta: modificación del art. 33 (tipos)",
           "BOCCE · Ciudad Autónoma de Ceuta",
           "https://www.ceuta.es/ceuta/component/jdownloads/finish/1619-marzo/20188-bocce-5973-13-03-2020?Itemid=165",
           "Las prestaciones de servicios tributan al tipo general del 4 % (art. 33.Dos), con sus particularidades.",
           ("ipsi",), ambito="Ceuta", fecha="13/03/2020 (BOCCE n.º 5.973)", consultada="17/12/2026"),
    Source("ipsi-ceuta-tramite", "Servicios Tributarios de Ceuta: autoliquidación del IPSI",
           "Organismo Autónomo Servicios Tributarios de Ceuta",
           "https://oac.tributosceuta.org/3webc/fichaAsunto.do?simular=1&op=26&asunto_ide=1043",
           "Modelo 001 de autoliquidación, plazos (20 primeros días de abril, julio y octubre; 30 primeros de enero) "
           "y lugar de presentación.", ("ipsi", "tramites"), ambito="Ceuta", tipo="Portal oficial",
           consultada="17/12/2026"),
    Source("ipsi-melilla-ordenanza", "Ordenanza fiscal del IPSI (operaciones interiores) de Melilla: plazos",
           "BOME · Ciudad Autónoma de Melilla", "https://bomemelilla.es/bome/descargar/BOME-P-2019-246.pdf",
           "Autoliquidación trimestral: 20 primeros días naturales de abril, julio y octubre y 31 primeros de enero "
           "(art. 28).", ("ipsi",), ambito="Melilla", fecha="12/02/2019 (BOME n.º 5.625)", consultada="17/12/2026",
           notas="Modificada por el Decreto n.º 584 de 30/04/2021. Las cuotas soportadas en servicios, inmuebles y "
                 "electricidad no se deducen (art. 18 de la ordenanza)."),
    Source("ipsi-melilla-tipos", "Ordenanza fiscal del IPSI de Melilla: anexo I (tipos de las prestaciones de servicios)",
           "BOME · Ciudad Autónoma de Melilla", "https://bomemelilla.es/bome/descargar/BOME-P-2019-250.pdf",
           "Las prestaciones de servicios tributan al tipo general del 4 %, con excepciones al 0,5 % y al 1 %.",
           ("ipsi",), ambito="Melilla", fecha="12/02/2019 (BOME n.º 5.625)", consultada="17/12/2026"),
    # ------------------------------------------------------------------ ventanilla única
    Source("modelo-369-orden", "Orden HAC/610/2021, modelo 369 (ventanilla única)", "BOE · Ministerio de Hacienda",
           BOE_ACT + "BOE-A-2021-10161",
           "Autoliquidación trimestral por Estado miembro de consumo y tipo; plazo hasta el final del mes siguiente.",
           ("oss", "iva"), fecha="16/06/2021", consultada="17/12/2026"),
    Source("formulario-035", "Orden HAC/611/2021, formulario 035 (alta en la ventanilla única)",
           "BOE · Ministerio de Hacienda", BOE_ACT + "BOE-A-2021-10162",
           "Declaración de inicio, modificación o cese en los regímenes especiales de ventanilla única.",
           ("oss", "tramites"), fecha="16/06/2021", consultada="17/12/2026",
           notas="Trámite en la Sede: procedimiento G333."),
    Source("aeat-369", "Sede de la AEAT: presentación del modelo 369", "Agencia Tributaria",
           AEAT + "Sede/iva/iva-comercio-electronico/presentacion-autoliquidaciones-periodicas-modelo-369.html",
           "Quién lo presenta, plazo (mes siguiente al trimestre), que no se deduce IVA soportado y que se declaran "
           "todas las operaciones del régimen.", ("oss",), tipo="Portal oficial", consultada="17/12/2026"),
    Source("tedb-tipos-iva-ue", "Taxes in Europe Database (TEDB): tipos de IVA de los Estados miembros",
           "Comisión Europea", "https://ec.europa.eu/taxation_customs/tedb/",
           "Tipos generales de IVA de cada país de la UE en 2026 que la app propone en la ventanilla única (los "
           "reducidos dependen del producto).", ("oss",), ambito="Unión Europea", tipo="Portal oficial",
           consultada="17/12/2026"),
    # ------------------------------------------------------------------ bienes en el extranjero
    Source("rgat", "Real Decreto 1065/2007, Reglamento de gestión e inspección tributaria (RGAT)",
           "BOE · Ministerio de Economía y Hacienda", BOE + "rd/2007/07/27/1065/con",
           "Obligaciones de información de cuentas (art. 42 bis), valores, seguros y rentas (art. 42 ter), monedas "
           "virtuales (art. 42 quater) e inmuebles (art. 54 bis) en el extranjero: umbral de 50.000 € y aumento de "
           "20.000 €.", ("extranjero",), fecha="27/07/2007", consultada="17/12/2026"),
    Source("orden-720", "Orden HAP/72/2013, modelo 720", "BOE · Ministerio de Hacienda", BOE_ACT + "BOE-A-2013-954",
           "Claves y subclaves de cada bien, condición del declarante, origen (A, M, C) y valoraciones.",
           ("extranjero",), tipo="Especificación técnica", fecha="30/01/2013", consultada="17/12/2026"),
    Source("orden-721", "Orden HFP/886/2023, modelo 721 (monedas virtuales en el extranjero)",
           "BOE · Ministerio de Hacienda", BOE_ACT + "BOE-A-2023-17429",
           "Contenido de la declaración: custodio, moneda, unidades, valor unitario, fuente de la cotización y origen; "
           "plazo del 1 de enero al 31 de marzo.", ("extranjero",), tipo="Especificación técnica", fecha="26/07/2023",
           consultada="17/12/2026"),
    Source("aeat-faq-720", "Preguntas frecuentes del modelo 720 (sanciones y valoración)", "Agencia Tributaria",
           AEAT + "Sede/todas-gestiones/impuestos-tasas/declaraciones-informativas/modelo-720-decla_____sobre-bienes-"
                  "derechos-extranjero_/preguntas-frecuentes/sanciones-efectos.html",
           "Régimen sancionador general de los arts. 198 y 199 LGT tras la STJUE C-788/19 y la Ley 5/2022.",
           ("extranjero",), tipo="Manual oficial", consultada="17/12/2026"),
]


def _model_sources() -> list[Source]:
    """Una fuente por cada modelo de la AEAT que calcula la app (página oficial del procedimiento)."""
    from ..fiscal.catalog import MODELS

    out = []
    areas = {"IVA": ("iva",), "IRPF": ("irpf", "retenciones"), "IS": ("sociedades",), "Informativa": ("retenciones",),
             "Censal": ("tramites",), "IGIC": ("igic",), "IPSI": ("ipsi",)}
    special = {"369": ("oss", "iva"), "720": ("extranjero",), "721": ("extranjero",)}
    orgs = {"AEAT": "Agencia Tributaria", "ATC": "Agencia Tributaria Canaria",
            "CIUDAD": "Ciudades Autónomas de Ceuta y Melilla"}
    for code, m in MODELS.items():
        out.append(Source(f"modelo-{code.lower()}", m.name, orgs[m.org], m.url,
                          f"Plazos, instrucciones y presentación del modelo {code}. {m.when}",
                          special.get(code) or areas.get(m.tax, ("tramites",)), tipo="Portal oficial",
                          ambito={"ATC": "Canarias", "CIUDAD": "Ceuta y Melilla"}.get(m.org, "Estatal")))
    return out


def all_sources() -> list[Source]:
    return _S + _model_sources()


def by_id() -> dict[str, Source]:
    return {s.id: s for s in all_sources()}


def get(source_id: str) -> Source:
    return by_id()[source_id]


def for_area(area: str) -> list[Source]:
    return [s for s in all_sources() if area in s.areas]


def search(q: str = "", area: str = "", ambito: str = "") -> list[Source]:
    q = (q or "").lower().strip()
    out = []
    for s in all_sources():
        if area and area not in s.areas:
            continue
        if ambito and ambito.lower() not in s.ambito.lower():
            continue
        hay = " ".join([s.id, s.titulo, s.organismo, s.usos, s.notas]).lower()
        if q and not all(w in hay for w in q.split()):
            continue
        out.append(s)
    return out


def as_dict(s: Source) -> dict:
    return {"id": s.id, "titulo": s.titulo, "organismo": s.organismo, "ambito": s.ambito, "tipo": s.tipo,
            "fecha": s.fecha, "url": s.url, "que_usa_la_app": s.usos, "areas": list(s.areas),
            "consultada": s.consultada, "relacionadas": list(s.relacionadas)}


def markdown() -> str:
    """Documento docs/FUENTES_OFICIALES.md (se regenera con ``flask fuentes-md``)."""
    lines = ["# Fuentes oficiales", "",
             "Todas las reglas, importes, tipos y formatos que usa la aplicación salen de estas publicaciones "
             "oficiales. La misma lista está en la app (menú **Fuentes oficiales**) y en el asistente de IA "
             "(herramienta `fuentes_oficiales`).", "",
             "Las normas del BOE enlazan a su texto consolidado. «Consultada» indica la fecha en que se leyó la "
             "fuente para programar o actualizar la regla.", ""]
    for key, (label, _icon) in AREAS.items():
        items = for_area(key)
        if not items:
            continue
        lines += [f"## {label}", "", "| Fuente | Ámbito | Qué usa la app | Consultada |", "|---|---|---|---|"]
        for s in items:
            titulo = s.titulo.replace("|", "/")
            usos = s.usos.replace("|", "/")
            lines.append(f"| [{titulo}]({s.url}) · {s.organismo}{' · ' + s.fecha if s.fecha else ''} | {s.ambito} "
                         f"| {usos} | {s.consultada or '—'} |")
        lines.append("")
    return "\n".join(lines) + "\n"
